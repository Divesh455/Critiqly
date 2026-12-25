"""Create .env from .env.example with fresh random secrets. Never overwrites."""

import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = root / ".env"
if target.exists():
    raise SystemExit(".env already exists; not overwriting it")
text = (root / ".env.example").read_text(encoding="utf-8")
text = text.replace("change-me", secrets.token_urlsafe(18))
text = text.replace("replace-with-a-long-random-local-secret", secrets.token_urlsafe(48))
target.write_text(text, encoding="utf-8")
print("Created .env")
