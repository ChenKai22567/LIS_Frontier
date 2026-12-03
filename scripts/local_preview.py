"""Serve the local static build and API under the same origin."""

from pathlib import Path

from app.config import get_settings
from app.main import app
from starlette.staticfiles import StaticFiles

root = Path(__file__).resolve().parents[1]
settings = get_settings()
local_mail = settings.smtp_host == "127.0.0.1"
if local_mail:
    # Windows PowerShell drops empty environment values. Ignore any real SMTP login in .env.
    settings.smtp_user = ""
    settings.smtp_password = ""


@app.get("/preview-status", include_in_schema=False)
def preview_status():
    return {"project": str(root), "mail": "mailpit" if local_mail else "smtp"}


app.mount("/", StaticFiles(directory=root / "frontend/out", html=True))
