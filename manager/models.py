import re
from uuid import UUID
from pydantic import BaseModel, Field, field_validator, model_validator
from .rules import parse_entries

ENGINES = {'VANILLA', 'FORGE', 'NEOFORGE', 'FABRIC', 'QUILT', 'PAPER', 'SPONGEVANILLA'}
SSH_KEY_RE = re.compile(r'(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) [A-Za-z0-9+/=]+(?: [^\r\n]+)?')
MOD_ID_RE = re.compile(r'^[a-f0-9]{12}$')


def _dedupe_mod_ids(values: list[str]) -> list[str]:
    out = []
    seen = set()
    for v in values:
        s = str(v).strip().lower()
        if not MOD_ID_RE.fullmatch(s):
            raise ValueError(f'Invalid library mod ID: {v}')
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


class Player(BaseModel):
    name: str = Field(pattern=r'^[A-Za-z0-9_]{3,16}$')
    uuid: str = Field(default='', max_length=36)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)
    offline: bool = False

    @field_validator('uuid')
    @classmethod
    def valid_uuid(cls, v):
        v = v.strip()
        if not v:
            return ''
        return str(UUID(v))

    @field_validator('email')
    @classmethod
    def valid_email(cls, v):
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', v):
            raise ValueError('Invalid email')
        return v.strip().lower()


class PlayerUpdate(BaseModel):
    name: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_]{3,16}$')
    uuid: str | None = Field(default=None, max_length=36)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str | None = Field(default=None, min_length=12, max_length=256)

    @field_validator('uuid')
    @classmethod
    def valid_uuid(cls, v):
        if v is None:
            return None
        v = v.strip()
        if not v:
            return ''
        return str(UUID(v))

    @field_validator('email')
    @classmethod
    def valid_email(cls, v):
        if v is None:
            return None
        if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', v):
            raise ValueError('Invalid email')
        return v.strip().lower()


class Port(BaseModel):
    host: int = Field(ge=1024, le=65535)
    target: int = Field(ge=1, le=65535)
    protocol: str = Field(pattern='^(tcp|udp)$')


class Rules(BaseModel):
    allow: list[str] = Field(default_factory=list, max_length=1024)
    deny: list[str] = Field(default_factory=list, max_length=1024)

    @field_validator('allow', 'deny')
    @classmethod
    def cidrs(cls, values):
        return parse_entries(values)


class BackupConfig(BaseModel):
    interval_hours: int = Field(default=0, ge=0, le=720)
    keep: int = Field(default=10, ge=1, le=100)


class ServerSpec(BaseModel):
    name: str = Field(min_length=1, max_length=64, pattern=r'^[\w .-]+$')
    engine: str = 'VANILLA'
    version: str = Field(default='1.21.1', pattern=r'^\d+\.\d+(?:\.\d+)?$')
    engine_version: str = Field(default='', max_length=64, pattern=r'^[\w.+-]*$')
    java: int = 21
    memory_mb: int = Field(default=4096, ge=1024, le=262144)
    cpus: float = Field(default=2, ge=0.5, le=128)
    storage: str = Field(default='dynamic', pattern='^(dynamic|fixed)$')
    storage_gb: int = Field(default=20, ge=2, le=10000)
    fixed_slot: str = Field(default='', pattern=r'^[a-z0-9-]*$', max_length=64)
    fixed_auto: bool = False
    ports: list[Port] = Field(default_factory=lambda: [Port(host=25565, target=25565, protocol='tcp')], min_length=1, max_length=16)
    rules: Rules = Field(default_factory=Rules)
    players: list[Player] = Field(default_factory=list, max_length=1000)
    require_mod: bool = False
    online_mode: bool = True
    library_mods: list[str] = Field(default_factory=list, max_length=256)
    tags: list[str] = Field(default_factory=list, max_length=12)
    card_color: str = Field(default='', max_length=16)
    tag_color: str = Field(default='', max_length=16)
    eula: bool = False

    @field_validator('library_mods')
    @classmethod
    def valid_lib_mods(cls, v):
        return _dedupe_mod_ids(v)
    sftp_user: str = Field(default='minecraft', pattern=r'^[a-z][a-z0-9_-]{2,31}$')
    sftp_key: str = Field(default='', max_length=4096)
    sftp_password: str = Field(default='', max_length=256)
    sftp_port: int | None = Field(default=None, ge=1024, le=65535)
    backup: BackupConfig = Field(default_factory=BackupConfig)

    @model_validator(mode='after')
    def check(self):
        if self.engine not in ENGINES:
            raise ValueError('Unsupported engine')
        if self.engine == 'SPONGEVANILLA' and not self.engine_version:
            raise ValueError('Enter an explicit Sponge distribution version matching the Minecraft version')
        if self.java not in (8, 11, 17, 21, 25):
            raise ValueError('Java must be 8, 11, 17, 21, or 25')
        if not self.eula:
            raise ValueError('Accept the Minecraft EULA before provisioning')
        if not any(p.target == 25565 and p.protocol == 'tcp' for p in self.ports):
            raise ValueError('Publish a TCP mapping to game port 25565')
        pairs = [(p.host, p.protocol) for p in self.ports]
        if len(set(pairs)) != len(pairs):
            raise ValueError('Duplicate host port')
        if self.sftp_key and not SSH_KEY_RE.fullmatch(self.sftp_key):
            raise ValueError('Provide one OpenSSH public key')
        if self.sftp_password and len(self.sftp_password) < 8:
            raise ValueError('SFTP password must be at least 8 characters')
        if self.sftp_port is not None and (self.sftp_key or self.sftp_password) and (self.sftp_port, 'tcp') in pairs:
            raise ValueError('SFTP port conflicts with game ports')
        non_empty_uuids = [p.uuid for p in self.players if p.uuid]
        if len(set(non_empty_uuids)) != len(non_empty_uuids) or len({p.email for p in self.players}) != len(self.players):
            raise ValueError('Players must have unique UUIDs and emails')
        return self


class ServerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64, pattern=r'^[\w .-]+$')
    memory_mb: int | None = Field(default=None, ge=1024, le=262144)
    cpus: float | None = Field(default=None, ge=0.5, le=128)
    java: int | None = None
    version: str | None = Field(default=None, pattern=r'^\d+\.\d+(?:\.\d+)?$')
    engine_version: str | None = Field(default=None, max_length=64, pattern=r'^[\w.+-]*$')
    ports: list[Port] | None = Field(default=None, min_length=1, max_length=16)
    sftp_user: str | None = Field(default=None, pattern=r'^[a-z][a-z0-9_-]{2,31}$')
    sftp_key: str | None = Field(default=None, max_length=4096)
    sftp_password: str | None = Field(default=None, max_length=256)
    clear_sftp_password: bool = False
    sftp_port: int | None = Field(default=None, ge=1024, le=65535)
    backup: BackupConfig | None = None
    online_mode: bool | None = None
    library_mods: list[str] | None = Field(default=None, max_length=256)
    tags: list[str] | None = Field(default=None, max_length=12)
    card_color: str | None = Field(default=None, max_length=16)
    tag_color: str | None = Field(default=None, max_length=16)

    @field_validator('library_mods')
    @classmethod
    def valid_lib_mods(cls, v):
        if v is None:
            return None
        return _dedupe_mod_ids(v)


class LibraryModUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    engines: list[str] | None = Field(default=None, min_length=1, max_length=16)
    mc_versions: list[str] | None = Field(default=None, max_length=64)
    side: str | None = Field(default=None, pattern='^(both|server|client)$')


class ServerModsUpdate(BaseModel):
    library_mods: list[str] = Field(default_factory=list, max_length=256)
    tags: list[str] = Field(default_factory=list, max_length=12)
    card_color: str = Field(default='', max_length=16)
    tag_color: str = Field(default='', max_length=16)

    @field_validator('library_mods')
    @classmethod
    def valid_lib_mods(cls, v):
        return _dedupe_mod_ids(v)


class StorageWatchdogConfig(BaseModel):
    warn_free_gb: float = Field(default=6.0, ge=1.0, le=500.0)
    crit_free_gb: float = Field(default=3.0, ge=0.5, le=250.0)
    auto_prune_docker: bool = False

    @model_validator(mode='after')
    def check_thresholds(self):
        if self.crit_free_gb >= self.warn_free_gb:
            raise ValueError('Critical free-space threshold must be lower than Warning threshold')
        return self

