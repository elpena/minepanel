"""Reusable Mod & Plugin Library with automatic JAR metadata detection."""
from __future__ import annotations

import io
import json
import re
import secrets
import time
import zipfile
from pathlib import Path

VALID_ENGINES = {'FABRIC', 'QUILT', 'FORGE', 'NEOFORGE', 'PAPER', 'SPONGEVANILLA'}
VALID_SIDES = {'both', 'server', 'client'}
SAFE_JAR_RE = re.compile(r'^[A-Za-z0-9._+-]+\.jar$')


def sanitize_jar_filename(filename: str) -> str:
    base = Path(filename).name.strip()
    base = re.sub(r'[^A-Za-z0-9._+-]', '_', base)
    if not base.lower().endswith('.jar'):
        raise ValueError('Only .jar files can be added to the mod library')
    if not base.endswith('.jar'):
        base = base[:-4] + '.jar'
    if not SAFE_JAR_RE.fullmatch(base) or base.startswith('.'):
        raise ValueError('Invalid JAR filename')
    return base


def _extract_mc_hint(raw: str) -> list[str]:
    if not raw:
        return ['*']
    found = re.findall(r'\b(?:1\.2\d(?:\.\d+)?|26\.\d+(?:\.\d+)?)\b', raw)
    seen = []
    for v in found:
        if v not in seen:
            seen.append(v)
    return seen if seen else ['*']


def inspect_jar_bytes(raw: bytes, filename: str) -> dict:
    clean_file = sanitize_jar_filename(filename)
    stem = clean_file[:-4]
    detected = {
        'name': stem,
        'filename': clean_file,
        'engines': [],
        'mc_versions': ['*'],
        'side': 'both',
    }
    try:
        with zipfile.ZipFile(io.BytesIO(raw), 'r') as zf:
            names = set(zf.namelist())
            if 'fabric.mod.json' in names:
                meta = json.loads(zf.read('fabric.mod.json').decode('utf-8', errors='replace'))
                detected['name'] = str(meta.get('name') or meta.get('id') or stem)[:80]
                detected['engines'] = ['FABRIC', 'QUILT']
                env = str(meta.get('environment') or '*').lower()
                if env == 'server':
                    detected['side'] = 'server'
                elif env == 'client':
                    detected['side'] = 'client'
                else:
                    detected['side'] = 'both'
                mc_dep = (meta.get('depends') or {}).get('minecraft')
                if isinstance(mc_dep, str):
                    detected['mc_versions'] = _extract_mc_hint(mc_dep)
                elif isinstance(mc_dep, list):
                    detected['mc_versions'] = _extract_mc_hint(' '.join(str(x) for x in mc_dep))
            elif 'quilt.mod.json' in names:
                detected['engines'] = ['QUILT']
            elif 'META-INF/neoforge.mods.toml' in names:
                toml_txt = zf.read('META-INF/neoforge.mods.toml').decode('utf-8', errors='replace')
                detected['engines'] = ['NEOFORGE']
                m_name = re.search(r'displayName\s*=\s*"([^"]+)"', toml_txt)
                if m_name:
                    detected['name'] = m_name.group(1)[:80]
                m_mc = re.search(r'modId\s*=\s*"minecraft"[\s\S]{0,200}?versionRange\s*=\s*"([^"]+)"', toml_txt)
                if m_mc:
                    detected['mc_versions'] = _extract_mc_hint(m_mc.group(1))
            elif 'META-INF/mods.toml' in names:
                toml_txt = zf.read('META-INF/mods.toml').decode('utf-8', errors='replace')
                if 'modId="neoforge"' in toml_txt.replace(' ', ''):
                    detected['engines'] = ['NEOFORGE']
                else:
                    detected['engines'] = ['FORGE']
                m_name = re.search(r'displayName\s*=\s*"([^"]+)"', toml_txt)
                if m_name:
                    detected['name'] = m_name.group(1)[:80]
                m_mc = re.search(r'modId\s*=\s*"minecraft"[\s\S]{0,200}?versionRange\s*=\s*"([^"]+)"', toml_txt)
                if m_mc:
                    detected['mc_versions'] = _extract_mc_hint(m_mc.group(1))
            elif 'paper-plugin.yml' in names or 'plugin.yml' in names:
                yml_name = 'paper-plugin.yml' if 'paper-plugin.yml' in names else 'plugin.yml'
                yml_txt = zf.read(yml_name).decode('utf-8', errors='replace')
                detected['engines'] = ['PAPER']
                detected['side'] = 'server'
                m_name = re.search(r'^name:\s*["\']?([^"\'\r\n]+)', yml_txt, re.MULTILINE)
                if m_name:
                    detected['name'] = m_name.group(1).strip()[:80]
            elif 'META-INF/sponge_plugins.json' in names:
                sp = json.loads(zf.read('META-INF/sponge_plugins.json').decode('utf-8', errors='replace'))
                plugins = sp.get('plugins') or []
                if plugins:
                    detected['name'] = str(plugins[0].get('name') or plugins[0].get('id') or stem)[:80]
                detected['engines'] = ['SPONGEVANILLA']
                detected['side'] = 'server'
    except zipfile.BadZipFile:
        raise ValueError('Uploaded file is not a valid JAR/ZIP archive')
    except Exception:
        pass
    if not detected['engines']:
        detected['engines'] = ['FABRIC', 'FORGE']
    return detected


def mc_pattern_matches(patterns: list[str], mc: str) -> bool:
    if not patterns:
        return True
    for raw in patterns:
        pat = raw.strip()
        if not pat or pat == '*':
            return True
        if pat.endswith('.*') or pat.endswith('.x'):
            prefix = pat[:-2]
            if mc == prefix or mc.startswith(prefix + '.'):
                return True
        elif pat == mc:
            return True
    return False


def mod_is_compatible(mod: dict, engine: str, mc: str) -> bool:
    if engine not in (mod.get('engines') or []):
        return False
    return mc_pattern_matches(mod.get('mc_versions') or ['*'], mc)


class ModLibrary:
    def __init__(self, root: Path, store):
        self.root = Path(root) / 'library'
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = store
        with self.store.db() as db:
            db.execute('''
                CREATE TABLE IF NOT EXISTS library_mods(
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    engines TEXT NOT NULL,
                    mc_versions TEXT NOT NULL,
                    side TEXT NOT NULL,
                    bytes INTEGER NOT NULL,
                    created REAL NOT NULL
                )
            ''')

    def _row_to_dict(self, row) -> dict:
        return {
            'id': row['id'],
            'name': row['name'],
            'filename': row['filename'],
            'engines': json.loads(row['engines']),
            'mc_versions': json.loads(row['mc_versions']),
            'side': row['side'],
            'bytes': row['bytes'],
            'created': row['created'],
        }

    def _write_meta(self, mod: dict) -> None:
        mod_dir = self.root / mod['id']
        mod_dir.mkdir(parents=True, exist_ok=True)
        (mod_dir / 'meta.json').write_text(json.dumps(mod))

    def list(self, engine: str | None = None, mc: str | None = None) -> list[dict]:
        with self.store.db() as db:
            rows = db.execute('SELECT * FROM library_mods ORDER BY created DESC').fetchall()
        items = [self._row_to_dict(r) for r in rows]
        if engine:
            items = [m for m in items if engine in m['engines']]
        if mc:
            items = [m for m in items if mc_pattern_matches(m['mc_versions'], mc)]
        return items

    def get(self, mid: str) -> dict:
        with self.store.db() as db:
            row = db.execute('SELECT * FROM library_mods WHERE id=?', (mid,)).fetchone()
        if not row:
            raise KeyError(mid)
        return self._row_to_dict(row)

    def jar_path(self, mod: dict) -> Path:
        return self.root / mod['id'] / mod['filename']

    def add(self, raw_path: Path, filename: str, name: str, engines: list[str], mc_versions: list[str], side: str) -> dict:
        clean_file = sanitize_jar_filename(filename)
        if not zipfile.is_zipfile(raw_path):
            raise ValueError('Uploaded file is not a valid JAR archive')
        norm_engines = [e.strip().upper() for e in engines if e.strip().upper() in VALID_ENGINES]
        if not norm_engines:
            raise ValueError('Select at least one compatible engine')
        norm_versions = [v.strip() for v in mc_versions if v.strip()] or ['*']
        if side not in VALID_SIDES:
            raise ValueError('Side must be both, server, or client')
        clean_name = (name or clean_file[:-4]).strip()[:80]
        if not clean_name:
            raise ValueError('Mod name is required')

        mid = secrets.token_hex(6)
        mod_dir = self.root / mid
        mod_dir.mkdir(parents=True, exist_ok=True)
        dst = mod_dir / clean_file
        raw_path.replace(dst)
        size = dst.stat().st_size
        created = time.time()
        with self.store.db() as db:
            db.execute(
                'INSERT INTO library_mods VALUES(?,?,?,?,?,?,?,?)',
                (mid, clean_name, clean_file, json.dumps(norm_engines), json.dumps(norm_versions), side, size, created),
            )
        mod = self.get(mid)
        self._write_meta(mod)
        return mod

    def update(self, mid: str, name: str | None = None, engines: list[str] | None = None, mc_versions: list[str] | None = None, side: str | None = None) -> dict:
        cur = self.get(mid)
        new_name = (name.strip()[:80] if name is not None else cur['name']) or cur['name']
        new_engines = cur['engines']
        if engines is not None:
            new_engines = [e.strip().upper() for e in engines if e.strip().upper() in VALID_ENGINES]
            if not new_engines:
                raise ValueError('Select at least one compatible engine')
        new_mc = cur['mc_versions']
        if mc_versions is not None:
            new_mc = [v.strip() for v in mc_versions if v.strip()] or ['*']
        new_side = side if side is not None else cur['side']
        if new_side not in VALID_SIDES:
            raise ValueError('Side must be both, server, or client')
        with self.store.db() as db:
            db.execute(
                'UPDATE library_mods SET name=?, engines=?, mc_versions=?, side=? WHERE id=?',
                (new_name, json.dumps(new_engines), json.dumps(new_mc), new_side, mid),
            )
        mod = self.get(mid)
        self._write_meta(mod)
        return mod

    def remove(self, mid: str) -> None:
        mod = self.get(mid)
        mod_dir = self.root / mod['id']
        if mod_dir.is_dir():
            for child in mod_dir.iterdir():
                child.unlink(missing_ok=True)
            try:
                mod_dir.rmdir()
            except OSError:
                pass
        with self.store.db() as db:
            db.execute('DELETE FROM library_mods WHERE id=?', (mid,))
