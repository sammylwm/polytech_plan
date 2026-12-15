import secrets
from html import escape
from pathlib import Path
from string import Template

from fastapi.responses import HTMLResponse

from .crud import config, login_id

PAGE = Template(Path(__file__).with_name("authorize.html").read_text(encoding="utf-8"))
NO_STORE = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "Referrer-Policy": "same-origin",
}


def page(proof: str, message: str = "", *, expired: bool = False) -> HTMLResponse:
    nonce = secrets.token_urlsafe(24)
    link = f"https://t.me/{config.bot_username}?start=oauth_{login_id(proof)}"
    return HTMLResponse(
        PAGE.substitute(
            nonce=nonce,
            link=escape(link),
            proof=escape(proof),
            message=escape(message),
            active="hidden" if expired else "",
            expired="" if expired else "hidden",
        ),
        status_code=400 if expired else 200,
        headers={
            **NO_STORE,
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": f"default-src 'none'; style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'self' https://chatgpt.com",
        },
    )
