import re
from pathlib import Path

from fastapi import HTTPException
from yaml import safe_load

CATALOG = Path(__file__).resolve().parents[2] / "locales" / "he.yml"
MESSAGES = safe_load(CATALOG.read_text(encoding="utf-8"))


def t(key, **params):
    section, name = key.split(".")
    template = MESSAGES[section][name]
    return re.sub(r"\{(\w+)\}", lambda match: str(params.get(match[1], match[0])), template)


class LocalizedHTTPError(HTTPException):
    def __init__(self, status, key, **params):
        super().__init__(status, t(key, **params))
        self.code = key


def http_error(status, key, **params):
    return LocalizedHTTPError(status, key, **params)
