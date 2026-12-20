import json
from pathlib import Path

ENGINE_LOADER = {
    'FABRIC': 'fabric',
    'QUILT': 'fabric',
    'FORGE': 'forge',
    'NEOFORGE': 'neoforge',
    'PAPER': 'paper',
    'SPONGEVANILLA': 'sponge',
}


def _ver_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for seg in version.strip().split('.'):
        if not seg.isdigit():
            raise ValueError(f'Invalid version format: {version}')
        parts.append(int(seg))
    return tuple(parts)


class Catalog:
    def __init__(self, artifacts_dir: Path):
        self.artifacts_dir = Path(artifacts_dir)
        self.jars_dir = self.artifacts_dir / 'jars'
        self.path = self.artifacts_dir / 'catalog.json'

    def load(self) -> dict:
        if not self.path.is_file():
            return {'entries': [], 'unsupported': []}
        data = json.loads(self.path.read_text())
        return {
            'entries': list(data.get('entries') or []),
            'unsupported': list(data.get('unsupported') or []),
        }

    def resolve(self, engine: str, mc: str) -> dict:
        if engine == 'VANILLA':
            raise ValueError('Vanilla cannot load mods; choose Paper or Fabric')
        loader = ENGINE_LOADER.get(engine)
        if not loader:
            raise ValueError(f'No authentication adapter available for {engine}')
        mc_tuple = _ver_tuple(mc)
        data = self.load()
        matches = []
        for entry in data['entries']:
            if entry.get('loader') != loader:
                continue
            mc_list = entry.get('mc')
            mc_min = entry.get('mc_min')
            if mc_list is not None:
                if mc in mc_list:
                    matches.append(entry)
            elif mc_min is not None:
                if mc_tuple >= _ver_tuple(mc_min):
                    matches.append(entry)
        if not matches:
            for item in data['unsupported']:
                if item.get('loader') == loader and item.get('mc') == mc:
                    raise ValueError(f"{loader} {mc}: {item.get('reason', 'unsupported')}")
            raise ValueError(f'No authentication adapter available for {engine} {mc}')
        return matches[-1]

    def client_jars(self, engine: str, mc: str) -> list[str]:
        entry = self.resolve(engine, mc)
        if entry['loader'] in {'fabric', 'forge', 'neoforge'}:
            return list(entry.get('jars') or [])
        fabric_entry = self.resolve('FABRIC', mc)
        return list(fabric_entry.get('jars') or [])
