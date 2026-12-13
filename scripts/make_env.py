"""Create the local .env file with a random PostgreSQL password (local lab only)."""

import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
target = ROOT / ".env"

if target.exists():
    print(".env already exists, nothing changed")
else:
    content = (ROOT / ".env.example").read_text(encoding="utf-8")
    content = content.replace("change-me", secrets.token_urlsafe(18))
    target.write_text(content, encoding="utf-8")
    print(".env created")
