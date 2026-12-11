"""Settings. Everything optional: with no env vars the system runs fully offline."""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path=None):
    p = Path(path) if path else ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and not os.environ.get(k, "").strip():
            os.environ[k] = v


@dataclass
class Settings:
    out_dir: Path = ROOT / "out"
    sample_dir: Path = ROOT / "data" / "sample_emails"
    anthropic_key: str = ""
    model: str = "claude-sonnet-5-5"
    timezone: str = "Asia/Kolkata"
    approval_threshold: float = 0.75
    approval_mode: str = "risky"  # risky | always | never
    tg_token: str = ""
    tg_chat: str = ""
    sheet_id: str = ""
    sa_file: str = ""
    calendar_id: str = ""
    imap_host: str = "imap.gmail.com"
    imap_user: str = ""
    imap_password: str = ""
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = ""
    google_calendar_oauth_redirect_uri: str = ""
    google_public_base_url: str = "http://127.0.0.1:8000"

    @property
    def gmail_oauth_redirect_uri(self) -> str:
        if self.google_oauth_redirect_uri:
            return self.google_oauth_redirect_uri.rstrip("/")
        return self.google_public_base_url.rstrip("/") + "/oauth/google/gmail/callback"

    @property
    def gmail_authorized_origin(self) -> str:
        from urllib.parse import urlsplit
        p = urlsplit(self.google_oauth_redirect_uri or self.google_public_base_url)
        return f"{p.scheme}://{p.netloc}"

    @property
    def calendar_oauth_redirect_uri(self) -> str:
        if self.google_calendar_oauth_redirect_uri:
            return self.google_calendar_oauth_redirect_uri.rstrip("/")
        return self.google_public_base_url.rstrip("/") + "/oauth/google/calendar/callback"

    @property
    def calendar_authorized_origin(self) -> str:
        from urllib.parse import urlsplit
        p = urlsplit(self.google_calendar_oauth_redirect_uri or self.google_public_base_url)
        return f"{p.scheme}://{p.netloc}"

    @property
    def gmail_oauth_credentials_status(self) -> dict:
        return {
            "client_id": bool(self.google_oauth_client_id),
            "client_secret": bool(self.google_oauth_client_secret),
            "redirect_uri": bool(self.google_oauth_redirect_uri or self.google_public_base_url),
        }

    @property
    def use_llm(self) -> bool:
        return bool(self.anthropic_key)

    @classmethod
    def from_env(cls, dotenv_path=None, **overrides):
        load_dotenv(dotenv_path)
        e = os.environ.get
        s = cls(
            out_dir=Path(e("AUTOPILOT_OUT", str(ROOT / "out"))),
            anthropic_key=e("ANTHROPIC_API_KEY", ""),
            model=e("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
            timezone=e("TIMEZONE", "Asia/Kolkata"),
            approval_threshold=float(e("APPROVAL_THRESHOLD", "0.75")),
            approval_mode=e("APPROVAL_MODE", "risky"),
            tg_token=e("TELEGRAM_BOT_TOKEN", ""),
            tg_chat=e("TELEGRAM_CHAT_ID", ""),
            sheet_id=e("GOOGLE_SHEET_ID", ""),
            sa_file=e("GOOGLE_SERVICE_ACCOUNT_FILE", ""),
            calendar_id=e("GOOGLE_CALENDAR_ID", ""),
            imap_host=e("IMAP_HOST", "imap.gmail.com"),
            imap_user=e("IMAP_USER", ""),
            imap_password=e("IMAP_PASSWORD", ""),
            google_oauth_client_id=e("GOOGLE_OAUTH_CLIENT_ID", ""),
            google_oauth_client_secret=e("GOOGLE_OAUTH_CLIENT_SECRET", ""),
            google_oauth_redirect_uri=e("GOOGLE_OAUTH_REDIRECT_URI", ""),
            google_calendar_oauth_redirect_uri=e("GOOGLE_CALENDAR_OAUTH_REDIRECT_URI", ""),
            google_public_base_url=e("GOOGLE_PUBLIC_BASE_URL", "http://127.0.0.1:8000"),
        )
        for k, v in overrides.items():
            setattr(s, k, v)
        return s
