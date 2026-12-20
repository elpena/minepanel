import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1)
    return salt + ':' + digest.hex()


def verify_password(password, value):
    salt, digest = value.split(':')
    actual = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    return hmac.compare_digest(actual, digest)


def safe_path(root: Path, name: str):
    if root.is_symlink(): raise ValueError('Data root cannot be a symlink')
    if '\x00' in name or not name or Path(name).is_absolute(): raise ValueError('Invalid path')
    # Resolve symlinks before containment check; never follow links for writes or archives.
    target = root / name
    if any(part == '..' for part in Path(name).parts): raise ValueError('Invalid path')
    current = root
    for part in Path(name).parts:
        current = current / part
        if current.is_symlink(): raise ValueError('Symlinks are not accessible')
    target.resolve().relative_to(root.resolve())
    return target


class RateLimiter:
    def __init__(self): self.entries = defaultdict(deque); self.lock = Lock()
    def check(self, key, limit=10, seconds=60):
        with self.lock:
            now = time.monotonic()
            # Bound cardinality against arbitrary login identifiers.
            if len(self.entries) > 10000:
                for k in list(self.entries):
                    if not self.entries[k] or self.entries[k][-1] < now - seconds: del self.entries[k]
                if len(self.entries) > 10000: return False
            values = self.entries[key]
            while values and values[0] < now - seconds: values.popleft()
            if len(values) >= limit: return False
            values.append(now)
            return True


def open_regular(root: Path, name: str):
    """Open a download by directory descriptors so a live server cannot swap in symlinks."""
    import stat
    safe_path(root, name)
    parts = Path(name).parts
    if not parts: raise ValueError('A file is required')
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            next_descriptor = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
        file_descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
        if not stat.S_ISREG(os.fstat(file_descriptor).st_mode):
            os.close(file_descriptor)
            raise ValueError('Only regular files can be downloaded')
        return os.fdopen(file_descriptor, 'rb')
    finally:
        os.close(descriptor)


def open_directory(root: Path, name: str):
    safe_path(root, name)
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in Path(name).parts:
            next_descriptor = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise
