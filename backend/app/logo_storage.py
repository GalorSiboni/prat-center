import hashlib
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

DEFAULT_FOLDER = Path(__file__).resolve().parents[2] / ".local" / "branding"


def logo_path(key):
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid logo storage key")
    return Path(os.getenv("BRANDING_DIR", DEFAULT_FOLDER)) / key


def logo_digest(data):
    return hashlib.sha256(data).hexdigest()


def save_logo(data):
    key = logo_digest(data)
    path = logo_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        return key
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary_path = Path(temp.name)
        try:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)
    return key


def load_logo(key):
    return logo_path(key).read_bytes()
