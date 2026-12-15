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

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pypdf import PdfReader
from sqlalchemy import URL, create_engine, text

from matching import documents, reconcile

app = FastAPI(title='MatchLedger')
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
SECRET = os.getenv('SESSION_SECRET') or 'local-development-only-change-this-before-deploying'
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
signer = URLSafeTimedSerializer(SECRET, salt='matchledger-session-v1')


@app.on_event('startup')
def validate_security_settings():
    if os.getenv('ENVIRONMENT', 'development').lower() == 'production':
        if len(SECRET) < 32 or SECRET == 'local-development-only-change-this-before-deploying':
            raise RuntimeError('Set SESSION_SECRET to a unique random value of at least 32 characters')
        if not COOKIE_SECURE:
            raise RuntimeError('Set COOKIE_SECURE=true when running in production over HTTPS')


@contextmanager
def connection(write=False):
    with engine.begin() as conn:
        yield conn


def init_db():
    with connection() as db:
        identity = 'INTEGER PRIMARY KEY AUTOINCREMENT' if DATABASE_URL.startswith('sqlite') else 'BIGSERIAL PRIMARY KEY'
        db.execute(text(f'''CREATE TABLE IF NOT EXISTS users (
            id {identity}, email VARCHAR(254) UNIQUE NOT NULL,
            password_hash VARCHAR(256) NOT NULL,
            role VARCHAR(24) NOT NULL CHECK(role IN ('admin','reviewer')),
            created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)'''))
        batch_id = 'INTEGER PRIMARY KEY AUTOINCREMENT' if DATABASE_URL.startswith('sqlite') else 'BIGSERIAL PRIMARY KEY'
        db.execute(text(f'''CREATE TABLE IF NOT EXISTS batches (
            id {batch_id}, created TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            created_by INTEGER REFERENCES users(id), data TEXT NOT NULL)'''))
        db.execute(text('''CREATE TABLE IF NOT EXISTS matching_settings (
            id INTEGER PRIMARY KEY CHECK(id=1),
            price_tolerance_bps INTEGER NOT NULL DEFAULT 0,
            quantity_tolerance_bps INTEGER NOT NULL DEFAULT 0)'''))
        db.execute(text('''INSERT INTO matching_settings(id) VALUES(1)
            ON CONFLICT(id) DO NOTHING'''))
        if DATABASE_URL.startswith('sqlite'):
            columns = {row[1] for row in db.execute(text('PRAGMA table_info(batches)'))}
        else:
            columns = {row[0] for row in db.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='batches'"))}
        if 'created_by' not in columns:
            db.execute(text('ALTER TABLE batches ADD COLUMN created_by INTEGER REFERENCES users(id)'))


@app.on_event('startup')
def startup():
    init_db()


@app.get('/health')
def health():
    with connection() as db:
        db.execute(text('SELECT 1'))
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


def get_matching_settings_bps():
    with connection() as db:
        row = db.execute(text('''SELECT price_tolerance_bps,quantity_tolerance_bps
            FROM matching_settings WHERE id=1''')).mappings().one()
    return dict(row)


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


@app.get('/')
def home():
    return FileResponse(ROOT / 'index.html')


@app.get('/sample.csv')
def sample():
    return FileResponse(ROOT / 'sample.csv', filename='sample.csv')


@app.get('/api/auth/status')
def auth_status():
    with connection() as db:
        count = db.execute(text('SELECT COUNT(*) FROM users')).scalar_one()
    return {'setup_required': count == 0}


@app.post('/api/auth/register', status_code=201)
async def register(request: Request, response: Response):
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
    except Exception:
        raise HTTPException(400, 'Send email and password')
    if len(email) > 254 or '@' not in email or len(password) < 10 or len(password) > 256:
        raise HTTPException(422, 'Enter a valid email and a password of 10–256 characters')
    with connection() as db:
        count = db.execute(text('SELECT COUNT(*) FROM users')).scalar_one()
        if count:
            raise HTTPException(403, 'Initial setup is complete. Ask an administrator to create your account.')
        role = 'admin' if count == 0 else 'reviewer'
        try:
            result = db.execute(text('INSERT INTO users(email,password_hash,role) VALUES(:email,:hash,:role) RETURNING id'),
                                {'email': email, 'hash': password_hash(password), 'role': role})
            user_id = result.scalar_one()
        except Exception as error:
            if 'unique' in str(error).lower() or 'duplicate' in str(error).lower():
                raise HTTPException(409, 'An account with this email already exists')
            raise
    response.set_cookie('matchledger_session', signer.dumps(user_id), httponly=True,
                        secure=COOKIE_SECURE, samesite='strict', max_age=43200, path='/')
    return {'email': email, 'role': role}


@app.post('/api/users', status_code=201)
async def create_user(request: Request):
    require_admin(request)
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
        role = data.get('role', 'reviewer')
    except Exception:
        raise HTTPException(400, 'Send email, password and role')
    if len(email) > 254 or '@' not in email or len(password) < 10 or len(password) > 256 or role not in ('admin','reviewer'):
        raise HTTPException(422, 'Enter a valid email, a password of 10–256 characters and a supported role')
    with connection() as db:
        try:
            db.execute(text('INSERT INTO users(email,password_hash,role) VALUES(:email,:hash,:role)'),
                       {'email': email, 'hash': password_hash(password), 'role': role})
        except Exception as error:
            if 'unique' in str(error).lower() or 'duplicate' in str(error).lower():
                raise HTTPException(409, 'An account with this email already exists')
            raise
    return {'email': email, 'role': role}


@app.post('/api/auth/login')
async def login(request: Request, response: Response):
    try:
        data = await request.json()
        email, password = data.get('email', '').strip().lower(), data.get('password', '')
    except Exception:
        raise HTTPException(400, 'Send email and password')
    with connection() as db:
        user = db.execute(text('SELECT id,email,password_hash,role FROM users WHERE email=:email'), {'email': email}).mappings().first()
    if not user or not password_ok(password, user['password_hash']):
        raise HTTPException(401, 'Email or password is incorrect')
    response.set_cookie('matchledger_session', signer.dumps(user['id']), httponly=True,
                        secure=COOKIE_SECURE, samesite='strict', max_age=43200, path='/')
    return {'email': user['email'], 'role': user['role']}


@app.post('/api/auth/logout', status_code=204)
def logout(response: Response):
    response.delete_cookie('matchledger_session', path='/')


@app.get('/api/auth/me')
def whoami(request: Request):
    return current_user(request)


@app.get('/api/batches')
def history(request: Request):
    current_user(request)
    with connection() as db:
        result = db.execute(text('SELECT id,created FROM batches ORDER BY id DESC')).mappings()
        return [dict(row) for row in result]


@app.get('/api/analytics')
def analytics(request: Request):
    current_user(request)
    with connection() as db:
        batches = db.execute(text('SELECT id,created,data FROM batches ORDER BY id DESC')).mappings().all()
    lines = [line for item in batches for line in json.loads(item['data'])]
    flagged = [line for line in lines if line['issues']]
    totals = {}
    for item in batches:
        month = str(item['created'])[:7]
        group = totals.setdefault(month, {'month': month, 'batches': 0, 'lines': 0, 'exceptions': 0, 'variance': 0})
        group['batches'] += 1
        data = json.loads(item['data'])
        group['lines'] += len(data)
        group['exceptions'] += sum(bool(line['issues']) for line in data)
        group['variance'] += sum(max(0, line['variance']) for line in data)
    return {'batches': len(batches), 'lines': len(lines), 'exceptions': len(flagged),
            'excess_billed_paise': sum(max(0, line['variance']) for line in lines),
            'by_month': list(reversed(list(totals.values())))}


@app.get('/api/settings/matching')
def read_matching_settings(request: Request):
    require_admin(request)
    return public_matching_settings(get_matching_settings_bps())


@app.put('/api/settings/matching')
async def update_matching_settings(request: Request):
    require_admin(request)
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
    return public_matching_settings({'price_tolerance_bps': price,
                                     'quantity_tolerance_bps': quantity})


@app.post('/api/documents/extract')
async def extract_pdf(request: Request):
    current_user(request)
    if 'application/pdf' not in request.headers.get('content-type', ''):
        raise HTTPException(415, 'Upload a PDF document')
    data = await request.body()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, 'PDF must be under 8 MB')
    if not data.startswith(b'%PDF-'):
        raise HTTPException(422, 'File is not a valid PDF')
    try:
        reader = PdfReader(__import__('io').BytesIO(data), strict=True)
        if len(reader.pages) > 5:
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
            render = subprocess.run(['pdftoppm','-f','1','-l','5','-r','160','-png',str(pdf),str(Path(folder)/'page')],
                                    capture_output=True, timeout=30)
            if render.returncode:
                raise HTTPException(422, 'Could not render scanned PDF pages')
            for image in sorted(Path(folder).glob('page-*.png')):
                result = subprocess.run(['tesseract',str(image),'stdout'],capture_output=True,text=True,timeout=25)
                if result.returncode == 0:
                    extracted += '\n' + result.stdout
    return {'text': extracted[:40000], 'review_required': True,
            'message': 'Check the extracted text against the original invoice before using it.'}


@app.get('/api/batches/{number}')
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


@app.post('/api/batches', status_code=201)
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
    except (ValueError, csv.Error) as error:
        raise HTTPException(422, str(error)) from error
    with connection() as db:
        result = db.execute(text('INSERT INTO batches(created_by,data) VALUES(:user,:data) RETURNING id'),
                            {'user': user['id'], 'data': json.dumps(rows)})
        number = result.scalar_one()
    return {'id': number}
