import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'panel.sqlite'
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS servers(id TEXT PRIMARY KEY, spec TEXT NOT NULL, secret TEXT NOT NULL, state TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS players(server TEXT, uuid TEXT, name TEXT, email TEXT, password TEXT, PRIMARY KEY(server,uuid), UNIQUE(server,email));
            CREATE TABLE IF NOT EXISTS challenges(id TEXT PRIMARY KEY, server TEXT, uuid TEXT, expires REAL, ticket TEXT);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')
        self.path.chmod(0o600)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, sid):
        with self.db() as db:
            row = db.execute('SELECT * FROM servers WHERE id=?', (sid,)).fetchone()
        if not row:
            raise KeyError(sid)
        return dict(row) | {'spec': json.loads(row['spec'])}

    def list(self):
        with self.db() as db:
            ids = [r[0] for r in db.execute('SELECT id FROM servers ORDER BY rowid DESC')]
        return [self.get(sid) for sid in ids]

    def get_setting(self, key, default=None):
        with self.db() as db:
            row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        if not row:
            return default
        return json.loads(row['value'])

    def set_setting(self, key, value):
        with self.db() as db:
            db.execute('INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)', (key, json.dumps(value)))
