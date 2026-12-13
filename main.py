import csv
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from matching import documents, reconcile

app = FastAPI(title='MatchLedger')
ROOT = Path(__file__).parent
DB = os.getenv('LEDGER_DB', str(ROOT / 'ledger.sqlite3'))


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS batches (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP, data TEXT
    )''')
    return db


@app.get('/')
def home():
    return FileResponse(ROOT / 'index.html')


@app.get('/sample.csv')
def sample():
    return FileResponse(ROOT / 'sample.csv', filename='sample.csv')


@app.get('/api/batches')
def history():
    with closing(connect()) as db:
        return [dict(row) for row in db.execute('SELECT id,created FROM batches ORDER BY id DESC')]


@app.get('/api/batches/{number}')
def batch(number: int):
    if number == 0:
        return reconcile((ROOT / 'sample.csv').read_text())
    with closing(connect()) as db:
        row = db.execute('SELECT data FROM batches WHERE id=?', (number,)).fetchone()
        if not row:
            raise HTTPException(404, 'Unknown batch')
        return json.loads(row['data'])


@app.post('/api/batches', status_code=201)
async def upload(request: Request):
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
        if kind == 'application/json':
            data = json.loads(source)
            if (not isinstance(data, dict) or set(data) != {'orders','receipts','invoices'}
                    or not all(isinstance(v, str) for v in data.values())):
                raise ValueError('Expected orders, receipts and invoices as CSV strings')
            rows = documents(**data)
        else:
            rows = reconcile(source)
    except (ValueError, csv.Error) as error:
        raise HTTPException(422, str(error)) from error
    with closing(connect()) as db, db:
        number = db.execute('INSERT INTO batches(data) VALUES (?)', (json.dumps(rows),)).lastrowid
    return {'id': number}
