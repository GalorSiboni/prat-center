import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def migration_url():
    return os.environ["MIGRATION_DATABASE_URL"]


def enabled(name):
    return os.getenv(name, "false").lower() == "true"
