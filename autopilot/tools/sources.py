"""Where notices come from: sample folder (offline demo) or Gmail via IMAP."""
import email
import imaplib
import time
import json
from email.header import decode_header, make_header
import base64, html, re
from email.utils import parsedate_to_datetime
from pathlib import Path

from ..models import Notice


def parse_email_file(path: Path) -> Notice:
    text = path.read_text(encoding="utf-8")
    head, _, body = text.partition("\n\n")
    hdr = {}
    for line in head.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            hdr[k.strip().lower()] = v.strip()
    return Notice(msg_id=path.name, sender=hdr.get("from", ""), subject=hdr.get("subject", ""),
                  body=body.strip(), received=hdr.get("date", ""))


class SampleSource:
    def __init__(self, folder):
        self.folder = Path(folder)

    def fetch(self):
        return [parse_email_file(p) for p in sorted(self.folder.glob("*.txt"))]


class ImapSource:
    def __init__(self, host, user, password):
        self.host, self.user, self.password = host, user, password

    def fetch(self, limit=25):
        M = imaplib.IMAP4_SSL(self.host)
        M.login(self.user, self.password)
        M.select("INBOX")
        _, data = M.search(None, "UNSEEN")
        out = []
        for num in data[0].split()[-limit:]:
            _, md = M.fetch(num, "(BODY.PEEK[])")  # PEEK: do not mark as read
            msg = email.message_from_bytes(md[0][1])
            subject = str(make_header(decode_header(msg.get("Subject", ""))))
            body = self._body(msg)
            out.append(Notice(msg_id=msg.get("Message-ID", f"imap-{num.decode()}"),
                              sender=msg.get("From", ""), subject=subject, body=body,
                              received=msg.get("Date", "")))
        M.logout()
        return out

    @staticmethod
    def _body(msg):
        parts = list(msg.walk()) if msg.is_multipart() else [msg]
        for want in ("text/plain", "text/html"):
            for p in parts:
                if p.get_content_type() == want:
                    payload = p.get_payload(decode=True) or b""
                    return payload.decode(p.get_content_charset() or "utf-8", errors="replace")
        return ""


class GmailApiSource:
    """Official Gmail API source using a per-user OAuth refresh token."""

    def __init__(self, credentials, limit=10, page_size=10):
        self.credentials = credentials
        self.limit = limit
        self.page_size = page_size
        self._service = None

    def _gmail(self):
        if self._service is None:
            from googleapiclient.discovery import build
            self._service = build("gmail", "v1", credentials=self.credentials, cache_discovery=False)
        return self._service

    def email_address(self):
        profile = self._gmail().users().getProfile(userId="me").execute()
        return profile.get("emailAddress", "")

    @staticmethod
    def _decode_payload(payload):
        data = payload.get("body", {}).get("data")
        if data:
            return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
                "utf-8", errors="replace")
        for part in payload.get("parts", []) or []:
            mime = part.get("mimeType", "")
            if mime in ("text/plain", "text/html"):
                text = GmailApiSource._decode_payload(part)
                if text:
                    return text
            nested = part.get("parts")
            if nested:
                text = GmailApiSource._decode_payload(part)
                if text:
                    return text
        return ""

    @staticmethod
    def _plain_text(text, mime_hint="text/plain"):
        if "<" in text and ">" in text:
            text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
            text = re.sub(r"</(?:p|div|li|tr)>", "\n", text, flags=re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = html.unescape(text)
        return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()

    @staticmethod
    def _attachments(payload):
        attachments = []

        def walk(part):
            filename = part.get("filename")
            body = part.get("body", {})
            if filename:
                attachments.append({
                    "filename": filename,
                    "mime_type": part.get("mimeType", ""),
                    "size": body.get("size"),
                    "attachment_id": body.get("attachmentId"),
                })
            for child in part.get("parts", []) or []:
                walk(child)

        walk(payload)
        return attachments

    @staticmethod
    def _http_error_details(error):
        status = getattr(error, "status_code", None)
        if status is None:
            status = getattr(error, "resp", None).status if getattr(error, "resp", None) else None
        if status is None:
            match = re.search(r"<HttpError\s+([0-9]{3})\b", str(error))
            if match:
                status = int(match.group(1))
        content = getattr(error, "content", b"")
        if isinstance(content, bytes):
            content = content.decode("utf-8", errors="replace")
        try:
            payload = json.loads(content)
            reason = payload.get("error", {}).get("details", [{}])[0].get("reason", "")
        except Exception:
            reason = ""
        return status, reason

    def _execute(self, request):
        for attempt in range(3):
            try:
                return request.execute()
            except Exception as error:
                status, reason = self._http_error_details(error)
                if status in (429, 500, 502, 503, 504):
                    if attempt == 2:
                        raise
                    time.sleep((2 ** attempt) * 1)
                    continue
                if status == 403:
                    raise RuntimeError(
                        "Gmail API quota exceeded; synchronization paused. "
                        "Wait at least 60 seconds before retrying."
                    ) from error
                raise
        return None

    def fetch(self, limit=None, existing_gmail_ids=None, existing_message_ids=None):
        service = self._gmail()
        max_messages = min(limit or self.limit, 10)
        existing = set(existing_gmail_ids or ())
        existing_message_ids = set(existing_message_ids or ())
        out = []
        page_token = None
        remaining = max_messages

        while remaining > 0:
            request = service.users().messages().list(
                userId="me",
                maxResults=min(self.page_size, remaining),
                pageToken=page_token,
                q="in:inbox",
            )
            result = self._execute(request)
            summaries = result.get("messages", []) or []
            for summary in summaries:
                gmail_id = summary["id"]
                if gmail_id in existing:
                    continue

                # Metadata first avoids a full body fetch for messages already
                # known to be duplicates; full content is fetched only for new IDs.
                metadata = self._execute(service.users().messages().get(
                    userId="me",
                    id=gmail_id,
                    format="metadata",
                    metadataHeaders=["From", "Subject", "Date", "Message-ID"],
                ))
                if metadata.get("id") in existing:
                    continue
                metadata_headers = {
                    h["name"].lower(): h["value"]
                    for h in metadata.get("payload", {}).get("headers", []) or []
                }
                if metadata_headers.get("message-id") in existing_message_ids:
                    continue
                message = self._execute(service.users().messages().get(
                    userId="me", id=gmail_id, format="full"))
                headers = {
                    h["name"].lower(): h["value"]
                    for h in message.get("payload", {}).get("headers", []) or []
                }
                payload = message.get("payload", {}) or {}
                raw_body = self._decode_payload(payload)
                body = self._plain_text(raw_body)
                received = headers.get("date", "")
                if received:
                    try:
                        received = parsedate_to_datetime(received).isoformat()
                    except (TypeError, ValueError, OverflowError):
                        received = ""
                if not received:
                    internal = message.get("internalDate")
                    if internal:
                        from datetime import datetime
                        received = datetime.utcfromtimestamp(int(internal) / 1000).isoformat()
                msg_id = headers.get("message-id") or "gmail-" + message["id"]
                out.append(Notice(
                    msg_id=msg_id,
                    sender=headers.get("from", ""),
                    subject=headers.get("subject", "(No subject)"),
                    body=body[:20000],
                    received=received,
                    attachments=self._attachments(payload),
                    gmail_message_id=message["id"],
                ))
                existing.add(gmail_id)
                remaining -= 1
                if remaining <= 0:
                    break
            page_token = result.get("nextPageToken")
            if not page_token:
                break
        return out
