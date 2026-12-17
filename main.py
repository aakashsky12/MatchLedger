import csv
import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path

from endpoints import routes
from guard import install, password_policy
from starlette.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pypdf import PdfReader
from sqlalchemy.exc import IntegrityError
from sqlalchemy import URL, create_engine, text

import schemas as schema
import intelligence
from operations import audit, notify, index_batch, live_lines, invoice_queue as project_queue
from resolution import corrected_lines, effective_receipt, line_key, lock_ledger
from matching import documents, reconcile

app = FastAPI(title='MatchLedger',version='1.0')
api=APIRouter()
install(app)

@app.exception_handler(RequestValidationError)
async def invalid(request,exc):
    return JSONResponse({'detail':'Invalid request fields or pagination parameters.'},status_code=422)

ROOT = Path(__file__).parent
DATABASE_URL = os.getenv('DATABASE_URL')
if DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql+psycopg://', 1)
    DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg://', 1) if DATABASE_URL.startswith('postgresql://') else DATABASE_URL
elif os.getenv('POSTGRES_HOST'):
    DATABASE_URL = URL.create(
        'postgresql+psycopg',
        username=os.getenv('POSTGRES_USER', 'matchledger'),
        password=os.getenv('POSTGRES_PASSWORD', ''),
        host=os.getenv('POSTGRES_HOST'),
        port=int(os.getenv('POSTGRES_PORT', '5432')),
        database=os.getenv('POSTGRES_DB', 'matchledger'),
    ).render_as_string(hide_password=False)
else:
    DATABASE_URL = 'sqlite:///' + os.getenv('LEDGER_DB', str(ROOT / 'ledger.sqlite3'))
engine = create_engine(DATABASE_URL, pool_pre_ping=True,
                       connect_args={'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {})
SECRET = os.getenv('SESSION_SECRET') or secrets.token_urlsafe(48)
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
signer = URLSafeTimedSerializer(SECRET, salt='matchledger-session-v1')


def production_mode():
    return os.getenv('ENVIRONMENT', 'development').lower() == 'production'


@app.on_event('startup')
def validate_security_settings():
    if production_mode():
        if not os.getenv('SESSION_SECRET') or len(SECRET) < 32 or SECRET.startswith(('replace-with-', 'local-development-')):
            raise RuntimeError('Set SESSION_SECRET to a unique random value of at least 32 characters')
        if not COOKIE_SECURE:
            raise RuntimeError('Set COOKIE_SECURE=true when running in production over HTTPS')


@contextmanager
def connection(write=False):
    with engine.begin() as conn:
        yield conn


def init_db():
    from alembic import command
    from alembic.config import Config
    config = Config(str(ROOT/'alembic.ini'))
    with engine.begin() as db:
        config.attributes['connection'] = db
        command.upgrade(config, 'head')


@app.on_event('startup')
def startup():
    init_db()


@app.get('/health')
def health():
    with connection() as db:
        db.execute(text('SELECT 1'))
        db.execute(text('SELECT rules FROM policy WHERE id=1')).scalar_one()
    return {'status': 'ok'}


def password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return salt.hex() + '$' + digest.hex()


def password_ok(password, encoded):
    try:
        salt_hex, digest_hex = encoded.split('$', 1)
        candidate = password_hash(password, bytes.fromhex(salt_hex)).split('$', 1)[1]
        return hmac.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def current_user(request: Request):
    token = request.cookies.get('matchledger_session')
    if not token:
        raise HTTPException(401, 'Sign in to continue')
    try:
        user_id = signer.loads(token, max_age=60 * 60 * 12)
    except (BadSignature, SignatureExpired):
        raise HTTPException(401, 'Your session expired. Sign in again.')
    with connection() as db:
        user = db.execute(text('SELECT id,email,role FROM users WHERE id=:id'), {'id': user_id}).mappings().first()
    if not user:
        raise HTTPException(401, 'Sign in to continue')
    return dict(user)


def require_admin(request: Request):
    user = current_user(request)
    if user['role'] != 'admin':
        raise HTTPException(403, 'Administrator access is required to import batches')
    return user


def matching_settings(db):
    return dict(db.execute(text('''SELECT price_tolerance_bps,quantity_tolerance_bps
        FROM matching_settings WHERE id=1''')).mappings().one())


def get_matching_settings_bps():
    with connection() as db:
        return matching_settings(db)


def public_matching_settings(settings):
    return {
        'price_tolerance_percent': settings['price_tolerance_bps'] / 100,
        'quantity_tolerance_percent': settings['quantity_tolerance_bps'] / 100,
    }


def percent_to_basis_points(value, label):
    if isinstance(value, bool):
        raise ValueError(f'{label} must be a number from 0 to 100 with at most two decimals')
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label} must be a number from 0 to 100 with at most two decimals')
    if not amount.is_finite() or amount < 0 or amount > 100 or amount * 100 != (amount * 100).to_integral_value():
        raise ValueError(f'{label} must be a number from 0 to 100 with at most two decimals')
    return int(amount * 100)


UI = ROOT / 'frontend' / 'dist'
if (UI / 'assets').is_dir():
    app.mount('/assets', StaticFiles(directory=UI / 'assets'), name='assets')


@api.get('/users', response_model=list[schema.User])
def list_users(request: Request):
    require_admin(request)
    with connection() as db:
        return [dict(row) for row in db.execute(text(
            'SELECT id,email,role FROM users ORDER BY email')).mappings()]


@app.get('/')
def home():
    page = UI / 'index.html'
    return FileResponse(page if page.is_file() else ROOT / 'index.html',
                        headers={'Cache-Control': 'no-cache'})


@app.get('/sample.csv')
def sample():
    return FileResponse(ROOT / 'sample.csv', filename='sample.csv')


@api.get('/auth/status', response_model=schema.Setup)
def auth_status():
    if production_mode():
        return {'setup_required': False}
    with connection() as db:
        count = db.execute(text('SELECT COUNT(*) FROM users')).scalar_one()
    return {'setup_required': count == 0}


@api.post('/auth/register', status_code=201, response_model=schema.Account)
async def register(request: Request, response: Response):
    if production_mode():
        raise HTTPException(403, 'An operator provisions the first account in production.')
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
    except Exception:
        raise HTTPException(400, 'Send email and password')
    with connection() as db:
        db.execute(text('UPDATE policy SET id=id WHERE id=1'))
        count = db.execute(text('SELECT COUNT(*) FROM users')).scalar_one()
        if count:
            raise HTTPException(403, 'Initial setup is complete. Ask an administrator to create your account.')
        password_policy(email,password)
        role = 'admin'
        try:
            result = db.execute(text('INSERT INTO users(email,password_hash,role) VALUES(:email,:hash,:role) RETURNING id'),
                                {'email': email, 'hash': password_hash(password), 'role': role})
            user_id = result.scalar_one()
            audit(db,user_id,'admin.registered',user_id)
        except Exception as error:
            if 'unique' in str(error).lower() or 'duplicate' in str(error).lower():
                raise HTTPException(409, 'An account with this email already exists')
            raise
    response.set_cookie('matchledger_session', signer.dumps(user_id), httponly=True,
                        secure=COOKIE_SECURE, samesite='strict', max_age=43200, path='/')
    return {'email': email, 'role': role}


@api.post('/users', status_code=201, response_model=schema.Account)
async def create_user(request: Request):
    actor=require_admin(request)['id']
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
        role = data.get('role', 'reviewer')
    except Exception:
        raise HTTPException(400, 'Send email, password and role')
    password_policy(email,password)
    if role not in ('admin','reviewer'):
        raise HTTPException(422, 'Enter a valid email, a password of 10–256 characters and a supported role')
    with connection() as db:
        try:
            new_id=db.execute(text('INSERT INTO users(email,password_hash,role) VALUES(:email,:hash,:role) RETURNING id'),
                       {'email': email, 'hash': password_hash(password), 'role': role}).scalar_one()
            audit(db,actor,'user.created',new_id,role=role)
        except Exception as error:
            if 'unique' in str(error).lower() or 'duplicate' in str(error).lower():
                raise HTTPException(409, 'An account with this email already exists')
            raise
    return {'email': email, 'role': role}


@api.post('/auth/login', response_model=schema.Account)
async def login(request: Request, response: Response):
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
    except Exception:
        raise HTTPException(400, 'Send email and password')
    if not isinstance(password,str) or len(password)>256 or len(email)>254:
        raise HTTPException(401,'Email or password is incorrect')
    with connection() as db:
        user = db.execute(text('SELECT id,email,password_hash,role FROM users WHERE email=:email'), {'email': email}).mappings().first()
    if not user or not await run_in_threadpool(password_ok,password,user['password_hash']):
        raise HTTPException(401, 'Email or password is incorrect')
    with connection() as db:
        audit(db,user['id'],'session.login',user['id'])
    response.set_cookie('matchledger_session', signer.dumps(user['id']), httponly=True,
                        secure=COOKIE_SECURE, samesite='strict', max_age=43200, path='/')
    return {'email': user['email'], 'role': user['role']}


@api.post('/auth/logout', status_code=204)
def logout(response: Response,request: Request):
    try:
        actor=current_user(request)['id']
    except HTTPException:
        actor=None
    if actor:
        with connection() as db:
            audit(db,actor,'session.logout',actor)
    response.delete_cookie('matchledger_session', path='/')


@api.get('/auth/me', response_model=schema.User)
def whoami(request: Request):
    return current_user(request)


@api.get('/batches', response_model=list[schema.Batch])
def history(request: Request):
    current_user(request)
    with connection() as db:
        result = db.execute(text('SELECT id,created FROM batches ORDER BY id DESC')).mappings()
        return [dict(row) for row in result]


@api.get('/analytics', response_model=schema.Analytics)
def analytics(request: Request):
    current_user(request)
    with connection() as db:
        snapshots = db.execute(text('SELECT id,created,data FROM batches ORDER BY id DESC')).mappings().all()
        batches = []
        for snapshot in snapshots:
            rows = json.loads(snapshot['data'])
            queue = project_queue(db, snapshot['id'], rows)
            current = live_lines(db, snapshot['id'], rows, queue)
            active = [current[i] for item in queue.values() if item['status'] != 'Superseded'
                      for i in item['lines']]
            if active:
                batches.append((snapshot['created'], active))
    lines = [line for _, data in batches for line in data]
    flagged = [line for line in lines if line['issues']]
    totals = {}
    for created, data in batches:
        month = str(created)[:7]
        group = totals.setdefault(month, {'month': month, 'batches': 0, 'lines': 0, 'exceptions': 0, 'variance': 0})
        group['batches'] += 1
        group['lines'] += len(data)
        group['exceptions'] += sum(bool(line['issues']) for line in data)
        group['variance'] += sum(max(0, line['variance']) for line in data)
    return {'batches': len(batches), 'lines': len(lines), 'exceptions': len(flagged),
            'excess_billed_paise': sum(max(0, line['variance']) for line in lines),
            'by_month': list(reversed(list(totals.values())))}


@api.get('/settings/matching', response_model=schema.Rules)
def read_matching_settings(request: Request):
    require_admin(request)
    return public_matching_settings(get_matching_settings_bps())


@api.put('/settings/matching', response_model=schema.Rules)
async def update_matching_settings(request: Request):
    actor=require_admin(request)['id']
    try:
        data = await request.json()
        if not isinstance(data, dict) or set(data) != {'price_tolerance_percent', 'quantity_tolerance_percent'}:
            raise ValueError('Send price_tolerance_percent and quantity_tolerance_percent')
        price = percent_to_basis_points(data['price_tolerance_percent'], 'Price tolerance')
        quantity = percent_to_basis_points(data['quantity_tolerance_percent'], 'Quantity tolerance')
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except Exception as error:
        raise HTTPException(400, 'Send valid JSON matching settings') from error
    with connection() as db:
        db.execute(text('''UPDATE matching_settings
            SET price_tolerance_bps=:price,quantity_tolerance_bps=:quantity WHERE id=1'''),
                   {'price': price, 'quantity': quantity})
        audit(db,actor,'matching.changed',1,price_bps=price,quantity_bps=quantity)
    return public_matching_settings({'price_tolerance_bps': price,
                                     'quantity_tolerance_bps': quantity})


@api.post('/documents/extract', response_model=schema.Extraction)
async def extract_pdf(request: Request):
    current_user(request)
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/pdf':
        raise HTTPException(415, 'Upload a PDF document')
    data = await request.body()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, 'PDF must be under 8 MB')
    try:
        return await run_in_threadpool(parse_pdf,data)
    except subprocess.TimeoutExpired:
        raise HTTPException(422,'PDF conversion timed out. Try a smaller document.')


def parse_pdf(data):
    if not data.startswith(b'%PDF-'):
        raise HTTPException(422, 'File is not a valid PDF')
    try:
        reader = PdfReader(__import__('io').BytesIO(data), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 5:
            raise HTTPException(422, 'PDF must have five pages or fewer')
        extracted = '\n'.join(page.extract_text() or '' for page in reader.pages).strip()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, 'Could not read this PDF. Try exporting it again.')
    if len(extracted) < 30:
        if not shutil.which('pdftoppm') or not shutil.which('tesseract'):
            raise HTTPException(422, 'No readable text found. Install Poppler and Tesseract OCR for scanned PDFs.')
        with tempfile.TemporaryDirectory(prefix='matchledger-') as folder:
            pdf = Path(folder) / 'source.pdf'
            pdf.write_bytes(data)
            render = subprocess.run(['pdftoppm','-f','1','-l','5','-scale-to','2000','-png',str(pdf),str(Path(folder)/'page')],
                                    capture_output=True, timeout=30)
            if render.returncode:
                raise HTTPException(422, 'Could not render scanned PDF pages')
            for image in sorted(Path(folder).glob('page-*.png')):
                result = subprocess.run(['tesseract',str(image),'stdout'],capture_output=True,text=True,timeout=25)
                if result.returncode == 0:
                    extracted += '\n' + result.stdout
    return {'text': extracted[:40000], 'review_required': True,
            'message': 'Check the extracted text against the original invoice before using it.'}


@api.get('/batches/{number}', response_model=list[schema.Line])
def batch(number: int, request: Request):
    current_user(request)
    if number == 0:
        settings = get_matching_settings_bps()
        return reconcile((ROOT / 'sample.csv').read_text(), **settings)
    with connection() as db:
        row = db.execute(text('SELECT data FROM batches WHERE id=:id'), {'id': number}).mappings().first()
    if not row:
        raise HTTPException(404, 'Unknown batch')
    return json.loads(row['data'])


@api.post('/batches', status_code=201, response_model=schema.BatchID)
async def upload(request: Request):
    user = require_admin(request)
    kind = request.headers.get('content-type', '').split(';')[0]
    if kind not in ('text/csv', 'application/json'):
        raise HTTPException(415, 'Send CSV or a JSON object with three CSV strings')
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 512000:
            raise HTTPException(413, 'File exceeds 500 KB')
    try:
        source = content.decode('utf8')
        settings = get_matching_settings_bps()
        if kind == 'application/json':
            data = json.loads(source)
            if (not isinstance(data, dict) or set(data) != {'orders','receipts','invoices'}
                    or not all(isinstance(v, str) for v in data.values())):
                raise ValueError('Expected orders, receipts and invoices as CSV strings')
            rows = documents(**data, **settings)
        else:
            rows = reconcile(source, **settings)
    except (ValueError, csv.Error, RecursionError) as error:
        raise HTTPException(422, str(error)) from error
    with connection() as db:
        lock_ledger(db)
        number = save_batch(db, rows, user['id'])
    return {'id': number}


def save_batch(db, rows, actor):
    number = db.execute(text('INSERT INTO batches(created_by,data) VALUES(:user,:data) RETURNING id'),
                        {'user': actor, 'data': json.dumps(rows)}).scalar_one()
    index_batch(db, number, rows, actor)
    return number


def load_batch(db, number):
    source = db.execute(text('SELECT data FROM batches WHERE id=:id'), {'id': number}).scalar()
    if source is None:
        raise HTTPException(404, 'Select a saved batch')
    return json.loads(source)


def invoice_queue(db, number):
    return project_queue(db, number, load_batch(db, number))


@api.get('/batches/{number}/reviews', response_model=list[schema.Review])
def reviews(number: int, request: Request):
    current_user(request)
    with connection() as db:
        return list(invoice_queue(db, number).values())


@api.post('/batches/{number}/reviews/{line}', status_code=201, response_model=schema.Decision)
def decide(number: int, line: int, request: Request, decision: dict):
    user = current_user(request)
    status = decision.get('status')
    note = decision.get('comment', '')
    version = decision.get('revision')
    if status not in ('Approved', 'Rejected') or type(version) is not int:
        raise HTTPException(422, 'Choose a decision and supply the current revision')
    if not isinstance(note, str) or len(note) > 500 or '\x00' in note:
        raise HTTPException(422, 'Use a comment of up to 500 characters')
    if status == 'Rejected' and not note.strip():
        raise HTTPException(422, 'Enter a reason for rejection')
    try:
        with connection() as db:
            lock_ledger(db)
            lines = load_batch(db, number)
            queue = project_queue(db, number, lines)
            item = queue.get(line)
            if item is None:
                raise HTTPException(404, 'Unknown invoice')
            if item['status'] == 'Superseded':
                raise HTTPException(409, 'This bill has been replaced. Review the corrected bill.')
            if status == 'Approved':
                current = live_lines(db, number, lines, queue)
                if any('Combined billing exceeds supply' in current[i]['issues'] for i in item['lines']):
                    raise HTTPException(409, 'The bills together exceed ordered or received quantity. Record a delivery, correct a bill, or reject the conflicting bill before approval.')
            if status == 'Approved' and item['duplicates'] and not note.strip():
                raise HTTPException(422, 'Possible duplicate. Explain why approval is appropriate.')
            if version != len(item['history']) or status == item['status']:
                raise HTTPException(409, 'Decision changed. Reload before reviewing again.')
            chain=item['chain']
            if chain and item['next_user']!=user['id']:
                raise HTTPException(403,'Only the assigned reviewer can decide this step.')
            next_step=item['completed_steps']+1
            partial=status=='Approved' and next_step<len(chain)
            outcome='Pending' if partial else status
            db.execute(text('''INSERT INTO invoice_reviews
                (batch_id,first_line,revision,reviewer,status,comment)
                VALUES (:batch,:line,:revision,:reviewer,:status,:comment)'''),
                dict(batch=number, line=line, revision=version+1, reviewer=user['id'],
                     status=status, comment=note.strip()))
            db.execute(text('UPDATE invoice_index SET status=:s WHERE batch_id=:b AND first_line=:l'),dict(s=outcome,b=number,l=line))
            audit(db,user['id'],'invoice.reviewed',f'{number}-{line}',decision=status,outcome=outcome,revision=version+1)
            recipient=chain[next_step] if partial else db.execute(text('SELECT created_by FROM batches WHERE id=:b'),dict(b=number)).scalar()
            notify(db,recipient,number,line,('Review requested' if partial else status)+' · '+item['invoice'])

    except IntegrityError as error:
        raise HTTPException(409, 'Another reviewer saved first. Reload the batch.') from error
    return {'status': outcome, 'revision': version+1}


@app.post('/api/v1/invoices/{number}/{line}/correction', status_code=201)
def correct_invoice(number: int, line: int, request: Request, data: schema.Correction):
    actor = require_admin(request)['id']
    if not data.invoice.isprintable() or '\x00' in data.reason:
        raise HTTPException(422, 'Use a valid invoice number and correction note.')
    with connection() as db:
        lock_ledger(db)
        lines = load_batch(db, number)
        queue = project_queue(db, number, lines)
        item = queue.get(line)
        if item is None:
            raise HTTPException(404, 'Unknown invoice')
        if item['status'] not in ('Pending', 'Rejected'):
            raise HTTPException(409, 'Only pending or rejected bills can be corrected.')
        if data.revision != len(item['history']):
            raise HTTPException(409, 'The review changed. Reload the bill before replacing it.')
        if len(data.lines) != len(item['lines']):
            raise HTTPException(422, 'Supply one quantity and price for each original line.')
        if db.execute(text('''
            SELECT 1 FROM invoice_index i JOIN vendors v ON i.vendor_id=v.id
            WHERE v.normalized=:name AND i.invoice_key=:invoice
            AND NOT (i.batch_id=:batch AND i.first_line=:line)
            AND NOT EXISTS (SELECT 1 FROM invoice_corrections c
                WHERE c.original_batch=i.batch_id AND c.original_line=i.first_line)
            '''), dict(name=item['vendor'].casefold(), invoice=data.invoice.casefold(),
                       batch=number, line=line)).first():
            raise HTTPException(409, 'That supplier invoice number is already in use.')
        current = live_lines(db, number, lines, queue)
        try:
            replacement = corrected_lines([current[i] for i in item['lines']], data.invoice,
                                          data.lines, matching_settings(db))
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        batch = save_batch(db, replacement, actor)
        db.execute(text('''INSERT INTO invoice_corrections
            (original_batch,original_line,new_batch,new_line,reason)
            VALUES(:original,:first,:new,0,:reason)'''),
            dict(original=number,first=line,new=batch,reason=data.reason))
        audit(db, actor, 'invoice.corrected', f'{number}-{line}',
              replacement=f'{batch}-0', reason=data.reason)
    return {'batch': batch, 'id': 0}


@app.post('/api/v1/invoices/{number}/{line}/receipt', status_code=201)
def record_receipt(number: int, line: int, request: Request, data: schema.ReceiptUpdate):
    actor = require_admin(request)['id']
    if not data.reference.isprintable():
        raise HTTPException(422, 'Use a valid receipt reference.')
    with connection() as db:
        lock_ledger(db)
        lines = load_batch(db, number)
        item = project_queue(db, number, lines).get(line)
        if item is None:
            raise HTTPException(404, 'Unknown invoice')
        if item['status'] == 'Superseded':
            raise HTTPException(409, 'Record your receipt on the current bill.')
        if data.line >= len(item['lines']):
            raise HTTPException(422, 'Select an item from this bill.')
        key = line_key(lines[item['lines'][data.line]])
        args = dict(zip(('supplier', 'po', 'sku'), key))
        args.update(reference=data.reference.casefold(), received=data.received)
        old = db.execute(text('''SELECT received FROM receipt_updates WHERE supplier=:supplier
            AND po=:po AND sku=:sku AND reference=:reference'''), args).scalar()
        if old is not None:
            if old == data.received:
                return {'received': effective_receipt(db, key)}
            raise HTTPException(409, 'This receipt reference was already recorded with a different quantity.')
        previous = effective_receipt(db, key)
        if data.received <= previous:
            raise HTTPException(409, f'Enter a total above the {previous} units already recorded.')
        db.execute(text('''INSERT INTO receipt_updates(supplier,po,sku,reference,received)
            VALUES(:supplier,:po,:sku,:reference,:received)'''), args)
        audit(db, actor, 'receipt.recorded', f'{number}-{line}',
              po=key[1], sku=key[2], reference=data.reference,
              previous=previous, received=data.received)
    return {'received': data.received}


@app.post('/api/v1/documents/analyze', response_model=intelligence.Draft)
async def analyze_document(request: Request, document: intelligence.Source):
    current_user(request)
    if not document.text.strip() or '\x00' in document.text:
        raise HTTPException(422, 'Readable text required.')
    return await intelligence.analyze(document.text)

app.include_router(api,prefix='/api/v1')
app.include_router(api,prefix='/api',include_in_schema=False)
app.include_router(routes(connection,require_admin,current_user))
