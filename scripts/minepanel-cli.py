#!/usr/bin/env python3
"""MinePanel CLI administration tool.

Commands:
  minepanel admin passwd reset [--password <pw>]
  minepanel user passwd change <username> [--password <pw>]
  minepanel server list
  minepanel server start <id|name>
  minepanel server stop <id|name>
  minepanel server restart <id|name>
"""
from __future__ import annotations

import getpass
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ENV_PATH = Path(os.getenv('MINEPANEL_ENV', '/opt/minepanel/.env'))


def load_env() -> dict[str, str]:
    env = {}
    if ENV_PATH.is_file():
        for line in ENV_PATH.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip()
    return env


def data_root() -> Path:
    return Path(os.getenv('PANEL_DATA') or load_env().get('PANEL_DATA') or '/srv/minepanel')


def hash_pw_in_container(password: str) -> str:
    code = (
        "import sys; sys.path.insert(0, '/app'); "
        "from manager.security import hash_password; "
        "print(hash_password(sys.stdin.read()))"
    )
    out = subprocess.check_output(
        ['docker', 'exec', '-i', 'minepanel', 'python3', '-c', code],
        input=password.encode('utf-8'),
    )
    return out.decode('utf-8').strip()


def db_connect() -> sqlite3.Connection:
    db_path = data_root() / 'panel.sqlite'
    if not db_path.is_file():
        sys.exit(f'Database not found: {db_path}')
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def get_pw(args: list[str], min_len: int, label: str) -> str:
    if '--password' in args:
        idx = args.index('--password')
        if idx + 1 >= len(args):
            sys.exit('Missing value after --password')
        pw = args[idx + 1]
    else:
        pw = getpass.getpass(f'New {label} password ({min_len}+ chars): ')
        confirm = getpass.getpass('Confirm password: ')
        if pw != confirm:
            sys.exit('Passwords do not match.')
    if len(pw) < min_len:
        sys.exit(f'Password must be at least {min_len} characters.')
    return pw


def resolve_server(conn: sqlite3.Connection, ref: str) -> tuple[str, str]:
    rows = conn.execute('SELECT id, spec FROM servers').fetchall()
    for r in rows:
        sp = json.loads(r['spec'])
        if r['id'] == ref or sp.get('name', '').lower() == ref.lower():
            return r['id'], sp.get('name', r['id'])
    sys.exit(f'Server not found: {ref}')


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] in ('-h', '--help', 'help'):
        print(__doc__.strip())
        return

    group = argv[1].lower()
    if group == 'admin' and len(argv) >= 4 and argv[2] == 'passwd' and argv[3] == 'reset':
        pw = get_pw(argv[4:], 16, 'admin')
        pw_hash = hash_pw_in_container(pw)
        with db_connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('admin_hash', json.dumps(pw_hash)))
            row = db.execute('SELECT value FROM settings WHERE key=?', ('session_epoch',)).fetchone()
            epoch = int(json.loads(row['value'])) + 1 if row else 1
            db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('session_epoch', json.dumps(epoch)))
        print('Admin password updated and all previous sessions revoked.')
        return

    if group == 'user' and len(argv) >= 5 and argv[2] == 'passwd' and argv[3] == 'change':
        username = argv[4].strip().lower()
        pw = get_pw(argv[5:], 8, f'user "{username}"')
        pw_hash = hash_pw_in_container(pw)
        with db_connect() as db:
            db.execute(
                'CREATE TABLE IF NOT EXISTS panel_users ('
                'username TEXT PRIMARY KEY, password_hash TEXT, '
                'permissions TEXT, server_ids TEXT, created_at REAL)'
            )
            cur = db.execute('UPDATE panel_users SET password_hash=? WHERE username=?', (pw_hash, username))
            if cur.rowcount == 0:
                sys.exit(f'Panel user not found: {username}')
        print(f'Password updated for panel user "{username}".')
        return

    if group == 'server' and len(argv) >= 3:
        action = argv[2].lower()
        if action == 'list':
            with db_connect() as db:
                rows = db.execute('SELECT id, spec, state FROM servers ORDER BY id').fetchall()
            for r in rows:
                sp = json.loads(r['spec'])
                st = subprocess.run(
                    ['docker', 'inspect', '-f', '{{.State.Status}}', f"mp-{r['id']}-game"],
                    capture_output=True, text=True,
                ).stdout.strip() or 'not-created'
                print(f"{r['id']}  {sp.get('name', ''):<24}  {sp.get('engine', ''):<12}  {st}")
            return
        if action in ('start', 'stop', 'restart'):
            if len(argv) < 4:
                sys.exit(f'Usage: minepanel server {action} <id|name>')
            with db_connect() as db:
                sid, name = resolve_server(db, ' '.join(argv[3:]))
            if action == 'start':
                for role in ('game', 'sftp', 'edge'):
                    subprocess.run(['docker', 'start', f'mp-{sid}-{role}'], capture_output=True)
                print(f'Started server {name} ({sid}).')
            elif action == 'stop':
                subprocess.run(['docker', 'stop', '-t', '60', f'mp-{sid}-game'], check=False)
                print(f'Stopped game container for {name} ({sid}).')
            else:
                subprocess.run(['docker', 'restart', '-t', '60', f'mp-{sid}-game'], check=False)
                print(f'Restarted server {name} ({sid}).')
            return

    print(__doc__.strip(), file=sys.stderr)
    sys.exit(2)


if __name__ == '__main__':
    main(sys.argv)
