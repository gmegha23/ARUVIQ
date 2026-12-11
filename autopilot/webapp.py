"""Multi-user web app: SQLite storage, Gmail (IMAP app password), approvals, background sync."""
import hashlib, json, os, re, secrets, sqlite3, threading, time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import shield
from .extract import extract, make_key
from .intelligence import (
    answer_from_records, career_readiness, daily_priority, deadline_intelligence, build_timeline,
)
from .tools.sources import GmailApiSource, ImapSource, SampleSource

SCHEMA = """
create table if not exists users(id integer primary key, name text unique, salt blob, pw blob, gmail text, secret blob, synced text);
create table if not exists sessions(token text primary key, uid int, expires real);
create table if not exists emails(id integer primary key, uid int, msg_id text, sender text, subject text, body text, status text, category text, gmail_message_id text, unique(uid,msg_id));
create table if not exists items(id integer primary key, uid int, email_id int, key text, category text, title text, company text, deadline text, eligibility text, package text, link text, summary text, confidence real, state text, progress text default 'Pending', unique(uid,key));
create table if not exists approvals(id integer primary key, uid int, item_id int, email_id int, data text, reason text, decision text default 'pending', previous_deadline text);
create table if not exists tasks(id integer primary key, uid int, title text not null, description text default '', category text default 'Other', status text default 'Not Started', priority text default 'Medium', deadline text, reminder text);
create table if not exists events(id integer primary key, uid int, title text not null, description text default '', category text default 'Personal', start_at text, end_at text, reminder text);
create table if not exists examinations(id integer primary key, uid int, subject text not null, exam_type text default 'Examination', exam_date text, venue text, instructions text, status text default 'Upcoming');
create table if not exists study_plans(id integer primary key, uid int, subject text not null, topic text, target text, date text, completed integer default 0);
create table if not exists notifications(id integer primary key, uid int, title text not null, body text default '', category text default 'System', read integer default 0, created text);
create table if not exists integrations(id integer primary key, uid int, provider text not null, status text default 'Disconnected', detail text default '', updated text, unique(uid,provider));
create table if not exists audit_logs(id integer primary key, uid int, action text, status text, details text, related_type text, related_id text, created text);
create table if not exists user_profiles(uid integer primary key, name text, email text, college text, department text, semester text, graduation_year text, cgpa text, theme text default 'light', telegram text);
create table if not exists interview_prep(id integer primary key, uid int, company text, topic text, question text, answer text, completed integer default 0);
create table if not exists password_resets(token text primary key, uid int, expires real);
create table if not exists priority_actions(uid int, action_key text, dismissed integer default 0, priority text, updated text, primary key(uid, action_key));
create table if not exists gmail_oauth(uid integer primary key, refresh_token blob, email text, history_id text, last_sync text, sync_error text, updated text);
create table if not exists oauth_states(state text primary key, uid int, expires real, code_verifier text);
create table if not exists calendar_oauth(uid integer primary key, refresh_token blob, email text, calendar_id text default 'primary', last_sync text, sync_error text, updated text);
create table if not exists google_calendar_events(uid int, source_type text, source_id text, google_event_id text not null, fingerprint text, updated text, primary key(uid,source_type,source_id));
create table if not exists google_calendar_remote_events(uid int, google_event_id text not null, summary text, updated text, primary key(uid,google_event_id));
"""
LOCK = threading.RLock()
SYNC_LOCK = threading.RLock()
ACTIVE_SYNCS = set()
SYNC_RETRY_AT = {}
CALENDAR_SYNC_LOCK = threading.RLock()
ACTIVE_CALENDAR_SYNCS = set()


class AppConnection(sqlite3.Connection):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()


def db(s):
    s.out_dir.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(s.out_dir / "app.db", timeout=20, factory=AppConnection)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    for table, column, ddl in (
        ("emails", "received_at", "text"),
        ("emails", "ai_summary", "text"),
        ("emails", "extracted", "text"),
        ("emails", "important", "integer default 0"),
        ("emails", "archived", "integer default 0"),
        ("items", "reminder", "text"),
        ("items", "notes", "text"),
        ("user_profiles", "skills", "text not null default ''"),
        ("user_profiles", "active_backlogs", "text not null default ''"),
        ("approvals", "previous_deadline", "text"),
        ("tasks", "source_email_id", "integer"),
        ("tasks", "extraction_confidence", "real"),
        ("events", "source_email_id", "integer"),
        ("events", "extraction_confidence", "real"),
        ("examinations", "source_email_id", "integer"),
        ("examinations", "extraction_confidence", "real"),
        ("emails", "attachments", "text"),
        ("emails", "gmail_message_id", "text"),
        ("oauth_states", "provider", "text"),
        ("oauth_states", "code_verifier", "text"),
    ):
        cols = {r["name"] for r in c.execute(f"pragma table_info({table})")}
        if column not in cols:
            c.execute(f"alter table {table} add column {column} {ddl}")
    c.commit()
    return c


def box(s):
    from cryptography.fernet import Fernet
    p = s.out_dir / "secret.key"
    if not p.exists():
        p.write_bytes(Fernet.generate_key())
        os.chmod(p, 0o600)
    return Fernet(p.read_bytes())


def _store_verified_timeline_record(c, uid, email_id, ex, previous_email_id=None):
    value = ex.get if isinstance(ex, dict) else lambda key: getattr(ex, key, None)
    if not value("deadline") or value("category") not in ("exam", "assignment", "club"):
        return
    title = str(value("title") or "").strip() or "Campus notice"
    description = value("summary") or ""
    confidence = value("confidence")
    source_ids = [email_id] + ([previous_email_id] if previous_email_id else [])
    slots = ",".join("?" for _ in source_ids)
    if value("category") == "assignment":
        existing = c.execute(f"select id from tasks where uid=? and source_email_id in ({slots})",
                             (uid, *source_ids)).fetchone()
        if existing:
            c.execute("update tasks set title=?,description=?,deadline=?,source_email_id=?,extraction_confidence=? where id=? and uid=?",
                      (title, description, value("deadline"), email_id, confidence, existing["id"], uid))
        elif not c.execute("select 1 from tasks where uid=? and title=? and deadline=?",
                           (uid, title, value("deadline"))).fetchone():
            c.execute("insert into tasks(uid,title,description,category,status,priority,deadline,source_email_id,extraction_confidence) "
                      "values(?,?,?,?,?,?,?,?,?)",
                      (uid, title, description, "Assignment", "Not Started", "High", value("deadline"), email_id, confidence))
    elif value("category") == "exam":
        existing = c.execute(f"select id from examinations where uid=? and source_email_id in ({slots})",
                             (uid, *source_ids)).fetchone()
        if existing:
            c.execute("update examinations set subject=?,exam_date=?,instructions=?,source_email_id=?,extraction_confidence=? where id=? and uid=?",
                      (title, value("deadline"), description, email_id, confidence, existing["id"], uid))
        elif not c.execute("select 1 from examinations where uid=? and subject=? and exam_date=?",
                           (uid, title, value("deadline"))).fetchone():
            c.execute("insert into examinations(uid,subject,exam_type,exam_date,instructions,status,source_email_id,extraction_confidence) "
                      "values(?,?,?,?,?,?,?,?)",
                      (uid, title, "Examination", value("deadline"), description, "Upcoming", email_id, confidence))
    else:
        existing = c.execute(f"select id from events where uid=? and source_email_id in ({slots})",
                             (uid, *source_ids)).fetchone()
        if existing:
            c.execute("update events set title=?,description=?,start_at=?,source_email_id=?,extraction_confidence=? where id=? and uid=?",
                      (title, description, value("deadline"), email_id, confidence, existing["id"], uid))
        elif not c.execute("select 1 from events where uid=? and title=? and start_at=?",
                           (uid, title, value("deadline"))).fetchone():
            c.execute("insert into events(uid,title,description,category,start_at,source_email_id,extraction_confidence) "
                      "values(?,?,?,?,?,?,?)",
                      (uid, title, description, "Workshop", value("deadline"), email_id, confidence))


def ingest(s, c, uid, n):
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    gmail_message_id = getattr(n, "gmail_message_id", "") or ""
    if gmail_message_id:
        existing = c.execute(
            "select id from emails where uid=? and gmail_message_id=?",
            (uid, gmail_message_id),
        ).fetchone()
        if existing:
            return
    cur = c.execute("insert or ignore into emails(uid,msg_id,sender,subject,body,received_at,attachments,gmail_message_id) values(?,?,?,?,?,?,?,?)",
                    (uid, n.msg_id, n.sender, n.subject, n.body[:20000],
                     getattr(n, "received", "") or now,
                     json.dumps(getattr(n, "attachments", []) or [], ensure_ascii=False),
                     gmail_message_id))
    if not cur.rowcount:
        return
    eid = cur.lastrowid
    scan = shield.scan(n.subject, n.body)
    if scan.verdict == "block":
        c.execute("update emails set status='quarantined' where id=?", (eid,))
        c.execute("insert into notifications(uid,title,body,category,read,created) "
                  "select ?,?,?,'System',0,? where not exists "
                  "(select 1 from notifications where uid=? and title=? and created>=date('now'))",
                  (uid, "Suspicious email quarantined", n.subject[:180], now, uid, "Suspicious email quarantined"))
        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                  (uid, "Email quarantined", "warning", "Shield blocked hidden or malicious instructions",
                   "email", eid, now))
        return
    ex = extract(s, n.subject, scan.clean_text)
    c.execute("update emails set ai_summary=?,extracted=? where id=?",
              (ex.summary, json.dumps(ex.to_dict(), ensure_ascii=False), eid))
    c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
              (uid, "AI extraction completed", "success", f"Category: {ex.category}; confidence: {ex.confidence}",
               "email", eid, now))
    status = "ignored"
    verified_notice = False
    if ex.category != "other":
        pkg = re.search(r"(?:₹|Rs\.?\s*)?\d+(?:\.\d+)?\s*(?:LPA|lakhs? per annum)", scan.clean_text, re.I)
        d = dict(category=ex.category, title=ex.title, company=ex.organisation, deadline=ex.deadline,
                 eligibility=ex.eligibility, package=pkg.group(0) if pkg else "", link=ex.link,
                 summary=ex.summary, confidence=ex.confidence)
        key = make_key(ex)
        old = c.execute("select * from items where uid=? and key=?", (uid, key)).fetchone()
        if old and old["deadline"] == ex.deadline:
            status = "duplicate"
        else:
            unsure = ex.confidence < s.approval_threshold or not ex.deadline
            reason = f"Deadline changed: {old['deadline']} -> {ex.deadline}" if old else "Low confidence or no date" if unsure else ""
            status = "needs_approval" if reason else "processed"
            if old:
                iid = old["id"]
            else:
                cols = ",".join(d)
                iid = c.execute(f"insert into items(uid,email_id,key,state,{cols}) values(?,?,?,?{',?' * len(d)})",
                                (uid, eid, key, "unverified" if reason else "verified", *d.values())).lastrowid
            if reason:
                pending = c.execute("select data from approvals where uid=? and item_id=? and decision='pending'",
                                    (uid, iid)).fetchall()
                duplicate_review = False
                for pending_row in pending:
                    try:
                        if json.loads(pending_row["data"] or "{}").get("deadline") == ex.deadline:
                            duplicate_review = True
                            break
                    except (TypeError, ValueError):
                        continue
                if not duplicate_review:
                    c.execute("insert into approvals(uid,item_id,email_id,data,reason,previous_deadline) values(?,?,?,?,?,?)",
                              (uid, iid, eid, json.dumps(d), reason, old["deadline"] if old else None))
            else:
                verified_notice = True
    if verified_notice:
        _store_verified_timeline_record(c, uid, eid, ex.to_dict())
    c.execute("update emails set status=?,category=? where id=?", (status, ex.category, eid))


def sync(s, uid, samples=False):
    if not samples:
        sync_key = (str(s.out_dir), uid)
        with SYNC_LOCK:
            if sync_key in ACTIVE_SYNCS:
                raise ValueError("Gmail synchronization is already in progress")
            retry_at = SYNC_RETRY_AT.get(sync_key, 0)
            if time.monotonic() < retry_at:
                wait = int(retry_at - time.monotonic())
                raise ValueError(f"Gmail synchronization is cooling down; retry in {wait} seconds")
            ACTIVE_SYNCS.add(sync_key)

    try:
        with db(s) as c:
            u = c.execute("select * from users where id=?", (uid,)).fetchone()
            existing_gmail_ids = {
                r["gmail_message_id"] for r in c.execute(
                    "select gmail_message_id from emails where uid=? and gmail_message_id is not null",
                    (uid,),
                ) if r["gmail_message_id"]
            }
            existing_message_ids = {
                r["msg_id"] for r in c.execute(
                    "select msg_id from emails where uid=?",
                    (uid,),
                ) if r["msg_id"]
            }
            if samples:
                src = SampleSource(s.sample_dir)
            else:
                oauth = c.execute("select * from gmail_oauth where uid=?", (uid,)).fetchone()
                if oauth and oauth["refresh_token"]:
                    try:
                        from google.auth.transport.requests import Request
                        from google.oauth2.credentials import Credentials
                        refresh_token = box(s).decrypt(oauth["refresh_token"]).decode()
                        credentials = Credentials(
                            token=None,
                            refresh_token=refresh_token,
                            token_uri="https://oauth2.googleapis.com/token",
                            client_id=s.google_oauth_client_id,
                            client_secret=s.google_oauth_client_secret,
                            scopes=["https://www.googleapis.com/auth/gmail.readonly"],
                        )
                        credentials.refresh(Request())
                        src = GmailApiSource(credentials, limit=10, page_size=10)
                    except Exception as e:
                        detail = "Reconnect required: Google revoked or expired the Gmail refresh token" if "invalid_grant" in str(e).lower() else f"Gmail OAuth refresh failed: {type(e).__name__}"
                        c.execute("update gmail_oauth set sync_error=?,updated=? where uid=?",
                                  (detail, time.strftime("%Y-%m-%dT%H:%M:%S"), uid))
                        c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                                  "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                                  (uid, "Gmail",
                                   "Disconnected" if "invalid_grant" in str(e).lower() else "Connected",
                                   detail,
                                   time.strftime("%Y-%m-%dT%H:%M:%S")))
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (uid, "Gmail synchronization", "error", detail, "integration", "", time.strftime("%Y-%m-%dT%H:%M:%S")))
                        raise ValueError(detail)
                elif u["gmail"] and u["secret"]:
                    src = ImapSource("imap.gmail.com", u["gmail"], box(s).decrypt(u["secret"]).decode())
                else:
                    raise ValueError("Connect your College Gmail first")

        if samples:
            notices = src.fetch()
        else:
            notices = src.fetch(
                limit=10,
                existing_gmail_ids=existing_gmail_ids,
                existing_message_ids=existing_message_ids,
            )

        with db(s) as c:
            new_count = 0
            for notice in notices:
                before = c.execute(
                    "select count(*) from emails where uid=? and gmail_message_id=?",
                    (uid, getattr(notice, "gmail_message_id", "") or ""),
                ).fetchone()[0]
                ingest(s, c, uid, notice)
                after = c.execute(
                    "select count(*) from emails where uid=? and gmail_message_id=?",
                    (uid, getattr(notice, "gmail_message_id", "") or ""),
                ).fetchone()[0]
                if after > before:
                    new_count += 1

            synced = time.strftime("%Y-%m-%dT%H:%M:%S")
            c.execute("update users set synced=? where id=?", (time.strftime("%d %b %H:%M"), uid))
            oauth = c.execute("select * from gmail_oauth where uid=?", (uid,)).fetchone()
            if oauth:
                email_address = getattr(src, "email_address", lambda: oauth["email"])()
                c.execute("update gmail_oauth set email=?,last_sync=?,sync_error='',updated=? where uid=?",
                          (email_address or oauth["email"] or "", synced, synced, uid))
                c.execute("update users set gmail=? where id=?", (email_address or oauth["email"] or u["gmail"], uid))
                c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                          "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                          (uid, "Gmail", "Connected",
                           email_address or oauth["email"] or "Google Gmail account",
                           synced))
        if not samples:
            with SYNC_LOCK:
                SYNC_RETRY_AT.pop(sync_key, None)
        return {"ok": True, "new_messages": new_count}
    except Exception as e:
        if not samples:
            with SYNC_LOCK:
                error_text = str(e).lower()
                if "quota exceeded" in error_text or "total query cost" in error_text or "<httperror 403" in error_text:
                    SYNC_RETRY_AT[sync_key] = time.monotonic() + 300
                else:
                    SYNC_RETRY_AT[sync_key] = time.monotonic() + 60
            with db(s) as c:
                oauth = c.execute("select 1 from gmail_oauth where uid=?", (uid,)).fetchone()
                if oauth:
                    detail = str(e)[:200]
                    c.execute("update gmail_oauth set sync_error=?,updated=? where uid=?",
                              (detail, time.strftime("%Y-%m-%dT%H:%M:%S"), uid))
                    c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                              "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                              (uid, "Gmail", "Connected", detail,
                               time.strftime("%Y-%m-%dT%H:%M:%S")))
                    c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                              (uid, "Gmail synchronization", "error", detail, "integration", "", time.strftime("%Y-%m-%dT%H:%M:%S")))
        raise
    finally:
        if not samples:
            with SYNC_LOCK:
                ACTIVE_SYNCS.discard(sync_key)


def _calendar_credentials(s, oauth):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    refresh_token = box(s).decrypt(oauth["refresh_token"]).decode()
    credentials = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=s.google_oauth_client_id,
        client_secret=s.google_oauth_client_secret,
        scopes=["https://www.googleapis.com/auth/calendar.events"],
    )
    credentials.refresh(Request())
    return credentials


def _calendar_sources(c, uid):
    sources = []
    for row in c.execute("select id,title,summary,deadline from items where uid=? and state='verified' and deadline<>''", (uid,)):
        sources.append(("placement", str(row["id"]), row["title"], row["summary"] or row["title"],
                        row["deadline"], "Placement registration deadline"))
    for row in c.execute("select id,title,description,deadline from tasks where uid=? and deadline<>'' and status!='Completed'", (uid,)):
        sources.append(("task", str(row["id"]), row["title"], row["description"] or row["title"],
                        row["deadline"], "Assignment or academic task"))
    for row in c.execute("select id,subject,instructions,exam_date,status from examinations where uid=? and exam_date<>'' and status!='Completed'", (uid,)):
        sources.append(("exam", str(row["id"]), row["subject"], row["instructions"] or row["subject"],
                        row["exam_date"], "Examination"))
    for row in c.execute("select id,title,description,category,start_at,end_at from events where uid=? and start_at<>''", (uid,)):
        category = row["category"] or "Academic event"
        kind = "interview" if "interview" in category.lower() else "workshop" if "workshop" in category.lower() else "event"
        sources.append((kind, str(row["id"]), row["title"], row["description"] or row["title"],
                        row["start_at"], category, row["end_at"]))
    return sources


def _calendar_event_body(source, timezone_name):
    kind = source[0]
    title = source[2]
    description = source[3]
    start = source[4]
    category = source[5] if len(source) > 5 else "ARUVIQ"
    end = source[6] if len(source) > 6 else ""

    body = {
        "summary": title,
        "description": f"{description}\nSource: ARUVIQ {category}",
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]},
    }
    if re.match(r"^\d{4}-\d{2}-\d{2}$", start):
        try:
            end_date = (datetime.strptime(start, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        except Exception:
            end_date = start
        body["start"] = {"date": start}
        body["end"] = {"date": end_date}
    else:
        start_iso = start.strip()
        if "T" not in start_iso:
            start_iso += "T09:00"
        body["start"] = {"dateTime": start_iso, "timeZone": timezone_name}
        if end:
            end_iso = end.strip()
            if "T" not in end_iso:
                end_iso += "T09:30"
        else:
            try:
                end_dt = datetime.fromisoformat(start_iso) + timedelta(minutes=30)
                end_iso = end_dt.isoformat(timespec="minutes")
            except Exception:
                end_iso = start_iso
        body["end"] = {"dateTime": end_iso, "timeZone": timezone_name}
    return body


def sync_google_calendar(s, uid):
    sync_key = (str(s.out_dir), uid)
    with CALENDAR_SYNC_LOCK:
        if sync_key in ACTIVE_CALENDAR_SYNCS:
            raise ValueError("Google Calendar synchronization is already in progress")
        ACTIVE_CALENDAR_SYNCS.add(sync_key)
    try:
        with db(s) as c:
            oauth = c.execute("select * from calendar_oauth where uid=?", (uid,)).fetchone()
            if not oauth:
                raise ValueError("Connect Google Calendar first")
            now = time.strftime("%Y-%m-%dT%H:%M:%S")
            sources = _calendar_sources(c, uid)

        credentials = _calendar_credentials(s, oauth)
        from googleapiclient.discovery import build
        service = build("calendar", "v3", credentials=credentials, cache_discovery=False)
        calendar_id = oauth["calendar_id"] or "primary"

        # Read existing Google Calendar events with bounded pagination.
        remote = {}
        page_token = None
        while True:
            request = service.events().list(
                calendarId=calendar_id,
                maxResults=100,
                pageToken=page_token,
                singleEvents=True,
                showDeleted=False,
            )
            result = request.execute()
            for event in result.get("items", []) or []:
                remote[event["id"]] = event
            page_token = result.get("nextPageToken")
            if not page_token:
                break

        with db(s) as c:
            c.execute("delete from google_calendar_remote_events where uid=?", (uid,))
            c.executemany(
                "insert or replace into google_calendar_remote_events(uid,google_event_id,summary,updated) values(?,?,?,?)",
                [(uid, eid, ev.get("summary", ""), now) for eid, ev in remote.items()],
            )
            mappings = {
                (r["source_type"], r["source_id"]): dict(r)
                for r in c.execute(
                    "select source_type,source_id,google_event_id,fingerprint from google_calendar_events where uid=?",
                    (uid,),
                )
            }
            desired = {}
            for source in sources:
                source_type, source_id = source[0], source[1]
                body = _calendar_event_body(source, s.timezone)
                fingerprint = json.dumps(body, sort_keys=True, ensure_ascii=False)
                desired[(source_type, source_id)] = (body, fingerprint)

            created = updated = deleted = 0
            for key, (body, fingerprint) in desired.items():
                mapping = mappings.get(key)
                if mapping:
                    if mapping["fingerprint"] != fingerprint:
                        service.events().patch(
                            calendarId=calendar_id,
                            eventId=mapping["google_event_id"],
                            body=body,
                        ).execute()
                        c.execute(
                            "update google_calendar_events set fingerprint=?,updated=? where uid=? and source_type=? and source_id=?",
                            (fingerprint, now, uid, key[0], key[1]),
                        )
                        updated += 1
                else:
                    event = service.events().insert(calendarId=calendar_id, body=body).execute()
                    c.execute(
                        "insert into google_calendar_events(uid,source_type,source_id,google_event_id,fingerprint,updated) values(?,?,?,?,?,?)",
                        (uid, key[0], key[1], event["id"], fingerprint, now),
                    )
                    created += 1

            for key, mapping in mappings.items():
                if key not in desired:
                    try:
                        service.events().delete(
                            calendarId=calendar_id,
                            eventId=mapping["google_event_id"],
                        ).execute()
                    except Exception:
                        pass
                    c.execute(
                        "delete from google_calendar_events where uid=? and source_type=? and source_id=?",
                        (uid, key[0], key[1]),
                    )
                    deleted += 1

            c.execute(
                "update calendar_oauth set last_sync=?,sync_error='',updated=? where uid=?",
                (now, now, uid),
            )
            c.execute(
                "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                (uid, "Google Calendar", "Connected", oauth["email"] or "Google account", now),
            )
            c.execute(
                "insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                (uid, "Google Calendar synchronization", "success",
                 f"{created} created; {updated} updated; {deleted} deleted",
                 "integration", "", now),
            )
        return {"ok": True, "created": created, "updated": updated, "deleted": deleted,
                "remote_events": len(remote)}
    except Exception as e:
        detail = str(e)[:200]
        with db(s) as c:
            oauth = c.execute("select 1 from calendar_oauth where uid=?", (uid,)).fetchone()
            if oauth:
                c.execute("update calendar_oauth set sync_error=?,updated=? where uid=?",
                          (detail, time.strftime("%Y-%m-%dT%H:%M:%S"), uid))
                c.execute(
                    "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                    "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                    (uid, "Google Calendar", "Connected", detail,
                     time.strftime("%Y-%m-%dT%H:%M:%S")),
                )
        raise
    finally:
        with CALENDAR_SYNC_LOCK:
            ACTIVE_CALENDAR_SYNCS.discard(sync_key)


def worker(s, every=300):
    while True:
        with db(s) as c:
            ids = [r[0] for r in c.execute("select id from users where gmail is not null")]
            calendar_ids = [r[0] for r in c.execute(
                "select uid from calendar_oauth",
            )]
        for uid in ids:
            try:
                sync(s, uid)
            except Exception as e:  # keep running; next cycle retries
                print("sync failed for user", uid, type(e).__name__)
        for uid in calendar_ids:
            try:
                sync_google_calendar(s, uid)
            except Exception as e:
                print("calendar sync failed for user", uid, type(e).__name__)
        time.sleep(every)


def hashpw(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200000)


def api(s, path, b, uid):
    with LOCK, db(s) as c:
        rows = lambda q: [dict(r) for r in c.execute(q, (uid,))]
        now = time.strftime("%Y-%m-%dT%H:%M:%S")

        def audit(action, status="success", details="", related_type="", related_id=""):
            c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                      (uid, action, status, details, related_type, str(related_id), now))

        if path == "/api/data":
            u = c.execute("select name,gmail,synced from users where id=?", (uid,)).fetchone()
            profile = c.execute("select * from user_profiles where uid=?", (uid,)).fetchone()
            gmail_oauth = c.execute("select email,last_sync,sync_error,updated from gmail_oauth where uid=?", (uid,)).fetchone()
            calendar_oauth = c.execute("select email,calendar_id,last_sync,sync_error,updated from calendar_oauth where uid=?", (uid,)).fetchone()
            unread = c.execute("select count(*) n from notifications where uid=? and read=0", (uid,)).fetchone()["n"]
            providers = {
                "Google Calendar": (("Connected" if calendar_oauth else "Disconnected"),
                                    (calendar_oauth["email"] if calendar_oauth else "Google account not connected")),
                "Google Sheets": ("Connected" if s.sheet_id and s.sa_file else "Disconnected",
                                  "Configured" if s.sheet_id and s.sa_file else "Service account settings not configured"),
                "Telegram": ("Connected" if s.tg_token and s.tg_chat else "Disconnected",
                             "Bot credentials configured" if s.tg_token and s.tg_chat else "Bot credentials not configured"),
                "AI Provider": ("Connected" if s.anthropic_key else "Disconnected",
                                "API key configured" if s.anthropic_key else "ANTHROPIC_API_KEY not configured"),
            }
            for provider, (status, detail) in providers.items():
                c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                          "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                          (uid, provider, status, detail, now))
            if gmail_oauth:
                gmail_status = "Connected"
                gmail_detail = gmail_oauth["sync_error"] or gmail_oauth["email"] or "Google Gmail account"
                c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                          "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                          (uid, "Gmail", gmail_status, gmail_detail,
                           gmail_oauth["updated"] or now))
            elif u["gmail"]:
                c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                          "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                          (uid, "Gmail", "Disconnected", "Legacy App Password connection — reconnect with Google OAuth", now))
            emails = rows("select id,sender,subject,body,status,category,received_at,ai_summary,extracted,important,archived,attachments from emails where uid=? and archived=0 order by id desc")
            items = rows("select * from items where uid=? order by deadline is null, deadline")
            approvals = rows("select * from approvals where uid=? order by id desc")
            tasks = rows("select * from tasks where uid=? order by deadline is null, deadline")
            events = rows("select * from events where uid=? order by start_at is null, start_at")
            examinations = rows("select * from examinations where uid=? order by exam_date is null, exam_date")
            study_plans = rows("select * from study_plans where uid=? order by date is null, date")
            notifications = rows("select * from notifications where uid=? order by id desc")
            integrations = rows("select * from integrations where uid=? order by provider")
            audit_logs = rows("select * from audit_logs where uid=? order by id desc")
            interview_prep = rows("select * from interview_prep where uid=? order by id desc")
            priority_actions = rows("select action_key,dismissed,priority,updated from priority_actions where uid=?")
            profile_data = dict(profile) if profile else {"name": u["name"], "theme": "light"}
            profile_data.setdefault("skills", "")
            profile_data.setdefault("active_backlogs", "")
            readiness = career_readiness(profile_data, items, interview_prep)
            return dict(user=dict(u), emails=emails, items=items, approvals=approvals, tasks=tasks,
                        events=events, examinations=examinations, study_plans=study_plans,
                        notifications=notifications, integrations=integrations, audit_logs=audit_logs,
                        interview_prep=interview_prep, profile=profile_data, unread_notifications=unread,
                        gmail_oauth=dict(gmail_oauth) if gmail_oauth else None,
                        calendar_oauth=dict(calendar_oauth) if calendar_oauth else None,
                        timeline=build_timeline(emails, items, tasks, events, examinations),
                        deadline_intelligence=deadline_intelligence(approvals, items, emails),
                        opportunity_matches=readiness["matches"], career_readiness=readiness,
                        daily_priority=daily_priority(tasks, events, examinations, items, priority_actions))
        if path == "/api/logout":
            c.execute("delete from sessions where uid=?", (uid,))
        elif path == "/api/emails/action":
            eid = b.get("id")
            if not c.execute("select id from emails where id=? and uid=?", (eid, uid)).fetchone():
                raise ValueError("Email not found")
            if b.get("important") is not None:
                c.execute("update emails set important=? where id=? and uid=?", (1 if b["important"] else 0, eid, uid))
            if b.get("archived"):
                c.execute("update emails set archived=1 where id=? and uid=?", (eid, uid))
            audit("Email updated", details=("Archived" if b.get("archived") else "Importance changed"),
                  related_type="email", related_id=eid)
        elif path == "/api/gmail":
            raise ValueError("Use /api/gmail/oauth/start for Gmail OAuth 2.0")
        elif path == "/api/gmail/oauth/start":
            if not s.google_oauth_client_id or not s.google_oauth_client_secret:
                raise ValueError("GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are not configured")
            try:
                from google_auth_oauthlib.flow import Flow
            except ImportError:
                raise ValueError("Gmail OAuth dependencies are not installed")
            state = secrets.token_urlsafe(32)
            c.execute("delete from oauth_states where (uid=? and provider=?) or expires<=?", (uid, "gmail", time.time()))
            c.execute("insert into oauth_states(state,uid,expires,code_verifier,provider) values(?,?,?,?,?)",
                      (state, uid, time.time()+600, "", "gmail"))
            print("[oauth] state_created=true state_stored=true", flush=True)
            client_config = {
                "web": {
                    "client_id": s.google_oauth_client_id,
                    "client_secret": s.google_oauth_client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
            flow = Flow.from_client_config(
                client_config,
                scopes=["https://www.googleapis.com/auth/gmail.readonly"],
                state=state,
            )
            flow.redirect_uri = s.gmail_oauth_redirect_uri
            authorization_url, _ = flow.authorization_url(
                access_type="offline",
                include_granted_scopes="true",
                prompt="consent",
            )
            c.execute("update oauth_states set code_verifier=? where state=?",
                      (getattr(flow, "code_verifier", "") or "", state))
            audit("Gmail OAuth authorization started", details=s.gmail_oauth_redirect_uri,
                  related_type="integration")
            return {"ok": True, "authorization_url": authorization_url,
                    "redirect_uri": s.gmail_oauth_redirect_uri,
                    "authorized_origin": s.gmail_authorized_origin}
        elif path == "/api/gmail/disconnect":
            c.execute("delete from gmail_oauth where uid=?", (uid,))
            c.execute("update users set gmail=null,secret=null,synced=null where id=?", (uid,))
            c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                      "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                      (uid, "Gmail", "Disconnected", "Gmail OAuth disconnected", now))
            audit("Gmail OAuth disconnected", related_type="integration")
        elif path == "/api/progress":
            c.execute("update items set progress=? where id=? and uid=?", (b["progress"], b["id"], uid))
            audit("Placement progress updated", details=b["progress"], related_type="placement", related_id=b["id"])
        elif path == "/api/delete":
            c.execute("delete from items where id=? and uid=?", (b["id"], uid))
            audit("Record deleted", related_type="item", related_id=b["id"])
        elif path == "/api/placements/save":
            fields = {
                "title": b.get("title",""), "company": b.get("company",""), "deadline": b.get("deadline",""),
                "eligibility": b.get("eligibility",""), "package": b.get("package",""), "link": b.get("link",""),
                "summary": b.get("summary",""), "progress": b.get("progress","Pending"),
            }
            if b.get("id"):
                c.execute("update items set title=?,company=?,deadline=?,eligibility=?,package=?,link=?,summary=?,progress=? where id=? and uid=?",
                          (fields["title"],fields["company"],fields["deadline"],fields["eligibility"],fields["package"],fields["link"],
                           fields["summary"],fields["progress"],b["id"],uid))
                audit("Placement updated", related_type="placement", related_id=b["id"])
            else:
                key = "manual:" + re.sub(r"\W+", "-", (fields["company"]+"-"+fields["title"]).lower()).strip("-")
                cur = c.execute("insert or ignore into items(uid,key,category,title,company,deadline,eligibility,package,link,summary,confidence,state,progress) "
                                "values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (uid,key,"placement",fields["title"],fields["company"],fields["deadline"],fields["eligibility"],
                                 fields["package"],fields["link"],fields["summary"],1.0,"verified",fields["progress"]))
                audit("Placement created", related_type="placement", related_id=cur.lastrowid)
        elif path == "/api/tasks/save":
            if b.get("id"):
                c.execute("update tasks set title=?,description=?,category=?,status=?,priority=?,deadline=?,reminder=? where id=? and uid=?",
                          (b["title"], b.get("description",""), b.get("category","Other"), b.get("status","Not Started"),
                           b.get("priority","Medium"), b.get("deadline",""), b.get("reminder",""), b["id"], uid))
                audit("Task updated", related_type="task", related_id=b["id"])
            else:
                cur = c.execute("insert into tasks(uid,title,description,category,status,priority,deadline,reminder) values(?,?,?,?,?,?,?,?)",
                                (uid,b["title"],b.get("description",""),b.get("category","Other"),b.get("status","Not Started"),
                                 b.get("priority","Medium"),b.get("deadline",""),b.get("reminder","")))
                audit("Task created", related_type="task", related_id=cur.lastrowid)
        elif path == "/api/tasks/delete":
            c.execute("delete from tasks where id=? and uid=?", (b["id"], uid))
            audit("Task deleted", related_type="task", related_id=b["id"])
        elif path == "/api/events/save":
            if b.get("id"):
                c.execute("update events set title=?,description=?,category=?,start_at=?,end_at=?,reminder=? where id=? and uid=?",
                          (b["title"],b.get("description",""),b.get("category","Personal"),b.get("start_at",""),
                           b.get("end_at",""),b.get("reminder",""),b["id"],uid))
                audit("Event updated", related_type="event", related_id=b["id"])
            else:
                cur = c.execute("insert into events(uid,title,description,category,start_at,end_at,reminder) values(?,?,?,?,?,?,?)",
                                (uid,b["title"],b.get("description",""),b.get("category","Personal"),b.get("start_at",""),
                                 b.get("end_at",""),b.get("reminder","")))
                audit("Event created", related_type="event", related_id=cur.lastrowid)
        elif path == "/api/events/delete":
            c.execute("delete from events where id=? and uid=?", (b["id"], uid))
            audit("Event deleted", related_type="event", related_id=b["id"])
        elif path == "/api/examinations/save":
            if b.get("id"):
                c.execute("update examinations set subject=?,exam_type=?,exam_date=?,venue=?,instructions=?,status=? where id=? and uid=?",
                          (b["subject"],b.get("exam_type","Examination"),b.get("exam_date",""),b.get("venue",""),
                           b.get("instructions",""),b.get("status","Upcoming"),b["id"],uid))
            else:
                c.execute("insert into examinations(uid,subject,exam_type,exam_date,venue,instructions,status) values(?,?,?,?,?,?,?)",
                          (uid,b["subject"],b.get("exam_type","Examination"),b.get("exam_date",""),b.get("venue",""),
                           b.get("instructions",""),b.get("status","Upcoming")))
            audit("Examination saved", related_type="examination", related_id=b.get("id",""))
        elif path == "/api/examinations/delete":
            c.execute("delete from examinations where id=? and uid=?", (b["id"], uid))
        elif path == "/api/study/save":
            if b.get("id"):
                c.execute("update study_plans set subject=?,topic=?,target=?,date=?,completed=? where id=? and uid=?",
                          (b["subject"],b.get("topic",""),b.get("target",""),b.get("date",""),1 if b.get("completed") else 0,b["id"],uid))
            else:
                c.execute("insert into study_plans(uid,subject,topic,target,date,completed) values(?,?,?,?,?,?)",
                          (uid,b["subject"],b.get("topic",""),b.get("target",""),b.get("date",""),1 if b.get("completed") else 0))
            audit("Study plan saved", related_type="study_plan")
        elif path == "/api/study/delete":
            c.execute("delete from study_plans where id=? and uid=?", (b["id"], uid))
        elif path == "/api/profile/save":
            c.execute("insert into user_profiles(uid,name,email,college,department,semester,graduation_year,cgpa,theme,telegram,skills,active_backlogs) "
                      "values(?,?,?,?,?,?,?,?,?,?,?,?) on conflict(uid) do update set "
                      "name=excluded.name,email=excluded.email,college=excluded.college,department=excluded.department,"
                      "semester=excluded.semester,graduation_year=excluded.graduation_year,cgpa=excluded.cgpa,"
                      "theme=excluded.theme,telegram=excluded.telegram,skills=excluded.skills,active_backlogs=excluded.active_backlogs",
                      (uid,b.get("name",""),b.get("email",""),b.get("college",""),b.get("department",""),
                       b.get("semester",""),b.get("graduation_year",""),b.get("cgpa",""),b.get("theme","light"),
                       b.get("telegram",""),b.get("skills",""),b.get("active_backlogs","")))
            audit("Profile updated")
        elif path == "/api/password/change":
            u = c.execute("select salt,pw from users where id=?", (uid,)).fetchone()
            if not u or not secrets.compare_digest(u["pw"], hashpw(b.get("current",""), u["salt"])):
                raise ValueError("Current password is incorrect")
            if len(b.get("password","")) < 8:
                raise ValueError("New password must be 8+ characters")
            c.execute("update users set pw=? where id=?", (hashpw(b["password"], u["salt"]), uid))
            audit("Password changed")
        elif path == "/api/account/delete":
            for table in ("sessions","emails","items","approvals","tasks","events","examinations","study_plans",
                          "notifications","integrations","audit_logs","user_profiles","interview_prep","priority_actions",
                          "gmail_oauth","calendar_oauth","google_calendar_events","google_calendar_remote_events","oauth_states"):
                if table == "sessions":
                    c.execute("delete from sessions where uid=?", (uid,))
                else:
                    c.execute(f"delete from {table} where uid=?", (uid,))
            c.execute("delete from users where id=?", (uid,))
        elif path == "/api/notifications/read":
            if b.get("all"):
                c.execute("update notifications set read=1 where uid=?", (uid,))
            elif b.get("id"):
                c.execute("update notifications set read=1 where id=? and uid=?", (b["id"],uid))
        elif path == "/api/notifications/delete":
            c.execute("delete from notifications where id=? and uid=?", (b["id"],uid))
        elif path == "/api/priority/action":
            action_key = str(b.get("action_key") or "")
            match = re.fullmatch(r"(task|event|examination|opportunity):(\d+)", action_key)
            if not match:
                raise ValueError("Choose a valid priority suggestion")
            kind, record_id = match.group(1), int(match.group(2))
            table = {"task": "tasks", "event": "events", "examination": "examinations",
                     "opportunity": "items"}[kind]
            row = c.execute(f"select id from {table} where id=? and uid=?", (record_id, uid)).fetchone()
            if not row:
                raise ValueError("Priority record not found")
            priority = b.get("priority")
            if priority is not None and priority not in ("Low", "Medium", "High"):
                raise ValueError("Priority must be Low, Medium, or High")
            if "dismissed" not in b and priority is None:
                raise ValueError("Choose an edit or dismiss action")
            previous = c.execute("select dismissed,priority from priority_actions where uid=? and action_key=?",
                                 (uid, action_key)).fetchone()
            dismissed = (1 if b["dismissed"] else 0) if "dismissed" in b else (previous["dismissed"] if previous else 0)
            priority = priority if priority is not None else (previous["priority"] if previous else None)
            c.execute("insert into priority_actions(uid,action_key,dismissed,priority,updated) values(?,?,?,?,?) "
                      "on conflict(uid,action_key) do update set dismissed=excluded.dismissed,"
                      "priority=excluded.priority,updated=excluded.updated",
                      (uid, action_key, dismissed, priority, now))
            audit("Daily priority updated", details=f"{action_key}: dismissed={bool(dismissed)}, priority={priority or 'record default'}",
                  related_type=kind, related_id=record_id)
        elif path == "/api/notifications/test":
            c.execute("insert into notifications(uid,title,body,category,read,created) values(?,?,?,?,0,?)",
                      (uid,"Notifications are working","You will receive student reminders here.","System",now))
        elif path == "/api/integrations/test":
            provider = b.get("provider")
            if provider == "Telegram":
                if not (s.tg_token and s.tg_chat):
                    raise ValueError("Telegram is not configured on the server")
                from .tools.notify import TelegramNotifier
                TelegramNotifier(s.tg_token, s.tg_chat).send("ARUVIQ test notification")
                c.execute("update integrations set status='Connected',detail='Test notification sent',updated=? "
                          "where uid=? and provider='Telegram'", (now, uid))
            else:
                raise ValueError("Only the configured Telegram test is available")
        elif path == "/api/interview/save":
            if b.get("id"):
                c.execute("update interview_prep set company=?,topic=?,question=?,answer=?,completed=? where id=? and uid=?",
                          (b.get("company",""),b.get("topic",""),b.get("question",""),b.get("answer",""),
                           1 if b.get("completed") else 0,b["id"],uid))
            else:
                c.execute("insert into interview_prep(uid,company,topic,question,answer,completed) values(?,?,?,?,?,?)",
                          (uid,b.get("company",""),b.get("topic",""),b.get("question",""),b.get("answer",""),
                           1 if b.get("completed") else 0))
        elif path == "/api/interview/delete":
            c.execute("delete from interview_prep where id=? and uid=?", (b["id"],uid))
        elif path == "/api/assistant":
            profile = c.execute("select * from user_profiles where uid=?", (uid,)).fetchone()
            profile_data = dict(profile) if profile else {"name": "", "skills": "", "active_backlogs": ""}
            answer = answer_from_records(
                b.get("question", ""), profile_data,
                rows("select id,sender,subject,body,status,category,received_at,extracted from emails where uid=? and archived=0 order by id desc"),
                rows("select * from items where uid=? order by deadline"),
                rows("select * from tasks where uid=? order by deadline"),
                rows("select * from events where uid=? order by start_at"),
                rows("select * from examinations where uid=? order by exam_date"),
                rows("select * from interview_prep where uid=? order by id desc"),
            )
            audit("AI companion queried", details=str(b.get("question", ""))[:200])
            return answer
        elif path == "/api/approve":
            a = c.execute("select * from approvals where id=? and uid=? and decision='pending'", (b["id"], uid)).fetchone()
            if not a:
                raise ValueError("Approval not found")
            if b["ok"]:
                d = json.loads(a["data"])
                d["deadline"] = b.get("deadline") or d["deadline"]
                old_item = c.execute("select * from items where id=? and uid=?", (a["item_id"], uid)).fetchone()
                if old_item:
                    old = dict(old_item)
                    for key in ("eligibility", "package", "link", "summary"):
                        if not d.get(key) and old.get(key):
                            d[key] = old[key]
                    if d.get("title") and old.get("title"):
                        if re.search(r"^(update|reminder|extended|deadline|registration)", d["title"], re.I):
                            d["title"] = old["title"]
                _store_verified_timeline_record(c, uid, a["email_id"], d,
                                                old["email_id"] if old_item else None)
                c.execute(f"update items set {','.join(k + '=?' for k in d)},state='verified' where id=? and uid=?",
                          (*d.values(), a["item_id"], uid))
                c.execute("update items set email_id=? where id=? and uid=?", (a["email_id"], a["item_id"], uid))
            else:
                c.execute("delete from items where id=? and uid=? and state='unverified'", (a["item_id"], uid))
            c.execute("update approvals set decision=? where id=? and uid=?", ("approved" if b["ok"] else "rejected", a["id"], uid))
            c.execute("update emails set status=? where id=? and uid=?", ("processed" if b["ok"] else "ignored", a["email_id"], uid))
            audit("Approval " + ("granted" if b["ok"] else "rejected"), related_type="approval", related_id=a["id"])
        else:
            raise ValueError("Unknown endpoint")
    return {"ok": True}


def ics(s, uid):
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ARUVIQ//EN"]
    with db(s) as c:
        for r in c.execute("select * from items where uid=? and state='verified' and deadline is not null", (uid,)):
            t = r["deadline"].replace("-", "").replace(":", "")[:13] + "00"
            title = re.sub(r"[\r\n,;\\]+", " ", r["title"])
            out += ["BEGIN:VEVENT", f"UID:{r['id']}@campus", f"DTSTAMP:{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}",
                    f"DTSTART:{t}", f"SUMMARY:{title}", "BEGIN:VALARM", "TRIGGER:-P1D", "ACTION:DISPLAY",
                    "DESCRIPTION:Deadline tomorrow", "END:VALARM", "END:VEVENT"]
    return "\r\n".join(out + ["END:VCALENDAR"]) + "\r\n"


def make_server(s, port):
    page = (s.sample_dir.parent.parent / "autopilot" / "app.html").read_bytes()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json", cookie=None):
            if not isinstance(body, bytes):
                body = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if cookie:
                self.send_header("Set-Cookie", f"sid={cookie}; HttpOnly; SameSite=Lax; Path=/")
            self.end_headers()
            self.wfile.write(body)

        def redirect(self, location, cookie=None):
            self.send_response(302)
            self.send_header("Location", location)
            if cookie:
                self.send_header("Set-Cookie", f"sid={cookie}; HttpOnly; SameSite=Lax; Path=/")
            self.end_headers()

        def uid(self):
            m = re.search(r"sid=([\w-]+)", self.headers.get("Cookie", ""))
            with db(s) as c:
                r = m and c.execute("select uid from sessions where token=? and expires>?", (m[1], time.time())).fetchone()
            return r[0] if r else None

        def do_GET(self):
            request_path = urlsplit(self.path).path
            if request_path == "/":
                return self.send(200, page, "text/html")
            if request_path == "/app.js":
                js = s.sample_dir.parent.parent / "autopilot" / "static" / "app.js"
                return self.send(200, js.read_bytes(), "text/javascript")
            if request_path == "/health":
                return self.send(200, {"ok": True})
            if urlsplit(self.path).path == "/oauth/google/calendar/callback":
                query = parse_qs(urlsplit(self.path).query)
                state = (query.get("state") or [""])[0]
                oauth_error = (query.get("error") or [""])[0]
                cookie_uid = self.uid()
                now = time.strftime("%Y-%m-%dT%H:%M:%S")
                with LOCK, db(s) as c:
                    state_row = c.execute(
                        "select uid, code_verifier from oauth_states where state=? and provider=? and expires>?",
                        (state, "calendar", time.time()),
                    ).fetchone() if state else None
                if not state_row:
                    self.redirect("/?calendar_error=invalid_state#/settings/calendar")
                    return
                uid = state_row["uid"]
                code_verifier = state_row["code_verifier"] or None
                if cookie_uid is not None and cookie_uid != uid:
                    self.redirect("/?calendar_error=invalid_state#/settings/calendar")
                    return
                with LOCK, db(s) as c:
                    c.execute("delete from oauth_states where state=? and provider=?", (state, "calendar"))
                sid = None
                if cookie_uid is None:
                    sid = secrets.token_urlsafe(32)
                    with LOCK, db(s) as c:
                        c.execute("delete from sessions where uid=?", (uid,))
                        c.execute("insert into sessions(token,uid,expires) values(?,?,?)",
                                  (sid, uid, time.time()+7*86400))
                if oauth_error:
                    detail = "Google Calendar authorization was denied"
                    with LOCK, db(s) as c:
                        c.execute(
                            "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                            "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                            (uid, "Google Calendar", "Disconnected", detail, now),
                        )
                    self.redirect("/?calendar_error=" + oauth_error + "#/settings/calendar", sid)
                    return
                code = (query.get("code") or [""])[0]
                if not code:
                    self.redirect("/?calendar_error=missing_code#/settings/calendar", sid)
                    return
                if not s.google_oauth_client_id or not s.google_oauth_client_secret:
                    self.redirect("/?calendar_error=server_not_configured#/settings/calendar", sid)
                    return
                try:
                    from google_auth_oauthlib.flow import Flow
                    from googleapiclient.discovery import build
                    client_config = {
                        "web": {
                            "client_id": s.google_oauth_client_id,
                            "client_secret": s.google_oauth_client_secret,
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                            "token_uri": "https://oauth2.googleapis.com/token",
                        }
                    }
                    flow = Flow.from_client_config(
                        client_config,
                        scopes=["https://www.googleapis.com/auth/calendar.events"],
                        state=state,
                        code_verifier=code_verifier,
                    )
                    flow.redirect_uri = s.calendar_oauth_redirect_uri
                    flow.fetch_token(code=code)
                    credentials = flow.credentials
                    refresh_token = credentials.refresh_token
                    with LOCK, db(s) as c:
                        oauth = c.execute("select refresh_token,email from calendar_oauth where uid=?", (uid,)).fetchone()
                        if not refresh_token and oauth and oauth["refresh_token"]:
                            refresh_token = box(s).decrypt(oauth["refresh_token"]).decode()
                        if not refresh_token:
                            raise ValueError("Google did not return a refresh token; reconnect and grant offline access")
                        calendar = build("calendar", "v3", credentials=credentials, cache_discovery=False)
                        calendar.calendarList().get(calendarId="primary").execute()
                        oauth2 = build("oauth2", "v2", credentials=credentials, cache_discovery=False)
                        account = oauth2.userinfo().get().execute()
                        email_address = account.get("email", "")
                        encrypted_refresh = box(s).encrypt(refresh_token.encode())
                        c.execute(
                            "insert into calendar_oauth(uid,refresh_token,email,calendar_id,last_sync,sync_error,updated) "
                            "values(?,?,?,?,?,?,?) on conflict(uid) do update set "
                            "refresh_token=excluded.refresh_token,email=excluded.email,"
                            "calendar_id=excluded.calendar_id, sync_error='',updated=excluded.updated",
                            (uid, encrypted_refresh, email_address, "primary", "", "", now),
                        )
                        c.execute(
                            "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                            "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                            (uid, "Google Calendar", "Connected", email_address or "Google account", now),
                        )
                        c.execute(
                            "insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                            (uid, "Google Calendar OAuth connected", "success",
                             email_address or "Google account", "integration", "", now),
                        )
                    self.redirect("/?calendar=connected#/settings/calendar", sid)
                    return
                except Exception as e:
                    detail = f"Google Calendar OAuth callback failed: {type(e).__name__}"
                    safe_message = re.sub(
                        r"(?i)(authorization_code|code|access_token|refresh_token|client_secret|state)\s*[=:]\s*[^\s,&]+",
                        r"\1=<redacted>",
                        str(e),
                    )
                    print("[calendar-oauth] callback_exception "
                          f"type={type(e).__name__} message={safe_message[:200]}", flush=True)
                    with LOCK, db(s) as c:
                        c.execute(
                            "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                            "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                            (uid, "Google Calendar", "Disconnected", detail, now),
                        )
                        c.execute(
                            "insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                            (uid, "Google Calendar OAuth callback", "error", detail,
                             "integration", "", now),
                        )
                    self.redirect("/?calendar_error=callback_failed#/settings/calendar", sid)
                    return
            if urlsplit(self.path).path == "/oauth/google/gmail/callback":
                query = parse_qs(urlsplit(self.path).query)
                state = (query.get("state") or [""])[0]
                oauth_error = (query.get("error") or [""])[0]
                cookie_header = self.headers.get("Cookie") or ""
                cookie_present = bool(re.search(r"(?:^|;\s*)sid=[\w-]+", cookie_header))
                cookie_uid = self.uid()
                now = time.strftime("%Y-%m-%dT%H:%M:%S")
                state_row = None
                with LOCK, db(s) as c:
                    state_row = c.execute(
                        "select uid, code_verifier from oauth_states where state=? and provider=? and expires>?",
                        (state, "gmail", time.time()),
                    ).fetchone() if state else None
                if not state_row:
                    print("[oauth] callback_state_lookup=false cookie_present=" +
                          str(cookie_present).lower() +
                          " validation_failure=missing_or_expired_state", flush=True)
                    self.send_response(302)
                    self.send_header("Location", "/?gmail_error=invalid_state#/settings/gmail")
                    self.end_headers()
                    return
                uid = state_row["uid"]
                code_verifier = state_row["code_verifier"] or None
                cookie_uid_matches = cookie_present and cookie_uid == uid
                if cookie_present and cookie_uid is not None and not cookie_uid_matches:
                    print("[oauth] callback_state_lookup=true cookie_present=true "
                          "session_uid_matches=false validation_failure=session_uid_mismatch", flush=True)
                    self.send_response(302)
                    self.send_header("Location", "/?gmail_error=invalid_state#/settings/gmail")
                    self.end_headers()
                    return
                print("[oauth] callback_state_lookup=true cookie_present=" +
                      str(cookie_present).lower() +
                      " session_uid_matches=" + str(cookie_uid_matches).lower(), flush=True)
                with LOCK, db(s) as c:
                    c.execute("delete from oauth_states where state=? and provider=?", (state, "gmail"))
                if not cookie_uid_matches:
                    sid = secrets.token_urlsafe(32)
                    with LOCK, db(s) as c:
                        c.execute("delete from sessions where uid=?", (uid,))
                        c.execute("insert into sessions(token,uid,expires) values(?,?,?)",
                                  (sid, uid, time.time() + 7 * 86400))
                    print("[oauth] callback_session_restored=true", flush=True)
                else:
                    sid = None
                if oauth_error:
                    detail = {
                        "access_denied": "Google authorization was denied. Google Workspace policy or account access may also block this connection.",
                        "invalid_scope": "Google rejected the requested Gmail readonly scope.",
                    }.get(oauth_error, f"Google OAuth failed: {oauth_error}")
                    with LOCK, db(s) as c:
                        c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                                  "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                                  (uid, "Gmail", "Disconnected", detail, now))
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (uid, "Gmail OAuth callback", "error", detail, "integration", "", now))
                    self.redirect("/?gmail_error=" + oauth_error + "#/settings/gmail", sid)
                    return
                code = (query.get("code") or [""])[0]
                if not code:
                    self.redirect("/?gmail_error=missing_code#/settings/gmail", sid)
                    return
                if not s.google_oauth_client_id or not s.google_oauth_client_secret:
                    self.redirect("/?gmail_error=server_not_configured#/settings/gmail", sid)
                    return
                try:
                    from google_auth_oauthlib.flow import Flow
                    from googleapiclient.discovery import build
                    client_config = {
                        "web": {
                            "client_id": s.google_oauth_client_id,
                            "client_secret": s.google_oauth_client_secret,
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                            "token_uri": "https://oauth2.googleapis.com/token",
                        }
                    }
                    flow = Flow.from_client_config(
                        client_config,
                        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
                        state=state,
                        code_verifier=code_verifier,
                    )
                    flow.redirect_uri = s.gmail_oauth_redirect_uri
                    flow.fetch_token(code=code)
                    credentials = flow.credentials
                    refresh_token = credentials.refresh_token
                    with LOCK, db(s) as c:
                        oauth = c.execute("select refresh_token,email from gmail_oauth where uid=?", (uid,)).fetchone()
                        if not refresh_token and oauth and oauth["refresh_token"]:
                            refresh_token = box(s).decrypt(oauth["refresh_token"]).decode()
                        if not refresh_token:
                            raise ValueError("Google did not return a refresh token; reconnect and grant offline access")
                        gmail = build("gmail", "v1", credentials=credentials, cache_discovery=False)
                        email_address = gmail.users().getProfile(userId="me").execute().get("emailAddress", "")
                        encrypted_refresh = box(s).encrypt(refresh_token.encode())
                        c.execute("insert into gmail_oauth(uid,refresh_token,email,last_sync,sync_error,updated) "
                                  "values(?,?,?,?,?,?) on conflict(uid) do update set "
                                  "refresh_token=excluded.refresh_token,email=excluded.email,"
                                  "sync_error='',updated=excluded.updated",
                                  (uid, encrypted_refresh, email_address, "", "", now))
                        c.execute("update users set gmail=? where id=?", (email_address, uid))
                        c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                                  "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                                  (uid, "Gmail", "Connected", email_address, now))
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (uid, "Gmail OAuth connected", "success",
                                   email_address or "Google Gmail account", "integration", "", now))
                    self.redirect("/?gmail=connected#/settings/gmail", sid)
                    return
                except Exception as e:
                    detail = f"Gmail OAuth callback failed: {type(e).__name__}"
                    message = str(e)
                    safe_message = re.sub(
                        r"(?i)(authorization_code|code|access_token|refresh_token|client_secret|state)\s*[=:]\s*[^\s,&]+",
                        r"\1=<redacted>",
                        message,
                    )
                    print(
                        "[oauth] callback_exception "
                        f"type={type(e).__name__} "
                        f"message={safe_message[:200]}",
                        flush=True,
                    )
                    if "invalid_grant" in message.lower():
                        detail = "Google rejected the authorization code or refresh grant"
                    elif "domain" in message.lower() or "workspace" in message.lower():
                        detail = "Google Workspace policy blocked the Gmail authorization"
                    with LOCK, db(s) as c:
                        c.execute("insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                                  "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                                  (uid, "Gmail", "Disconnected", detail, now))
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (uid, "Gmail OAuth callback", "error", detail, "integration", "", now))
                    self.redirect("/?gmail_error=callback_failed#/settings/gmail", sid)
                    return
            uid = self.uid()
            if not uid:
                return self.send(401, {"error": "Login required"})
            if self.path == "/calendar.ics":
                return self.send(200, ics(s, uid), "text/calendar")
            if self.path == "/api/data":
                return self.send(200, api(s, self.path, {}, uid))
            self.send(404, {"error": "Not found"})

        def do_POST(self):
            try:
                if self.headers.get("Content-Type") != "application/json":
                    return self.send(415, {"error": "JSON only"})
                b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100000)))
                if self.path == "/api/password/reset/request":
                    with LOCK, db(s) as c:
                        u = c.execute("select id from users where name=?", (b.get("name",""),)).fetchone()
                        if u:
                            token = secrets.token_urlsafe(32)
                            c.execute("delete from password_resets where uid=?", (u["id"],))
                            c.execute("insert into password_resets(token,uid,expires) values(?,?,?)",
                                      (token, u["id"], time.time()+3600))
                            return self.send(200, {"ok": True, "reset_token": token})
                        return self.send(200, {"ok": True})
                if self.path == "/api/password/reset":
                    with LOCK, db(s) as c:
                        if len(b.get("password","")) < 8:
                            raise ValueError("Password must be 8+ characters")
                        r = c.execute("select * from password_resets where token=? and expires>?",
                                       (b.get("token",""), time.time())).fetchone()
                        if not r:
                            raise ValueError("Reset link is invalid or expired")
                        u = c.execute("select salt from users where id=?", (r["uid"],)).fetchone()
                        if not u:
                            raise ValueError("Account no longer exists")
                        c.execute("update users set pw=? where id=?", (hashpw(b["password"], u["salt"]), r["uid"]))
                        c.execute("delete from password_resets where uid=?", (r["uid"],))
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (r["uid"], "Password reset", "success", "Reset through recovery flow", "account", r["uid"],
                                   time.strftime("%Y-%m-%dT%H:%M:%S")))
                        return self.send(200, {"ok": True})
                if self.path in ("/api/register", "/api/login"):
                    with LOCK, db(s) as c:
                        if self.path == "/api/register":
                            if len(b["name"]) < 3 or len(b["password"]) < 8:
                                raise ValueError("Name 3+ and password 8+ characters")
                            salt = os.urandom(16)
                            c.execute("insert into users(name,salt,pw) values(?,?,?)", (b["name"], salt, hashpw(b["password"], salt)))
                        u = c.execute("select * from users where name=?", (b["name"],)).fetchone()
                        if not u or not secrets.compare_digest(u["pw"], hashpw(b["password"], u["salt"])):
                            time.sleep(1)
                            return self.send(401, {"error": "Wrong name or password"})
                        tok = secrets.token_urlsafe(32)
                        c.execute("insert into sessions values(?,?,?)", (tok, u["id"], time.time() + 7 * 86400))
                    return self.send(200, {"ok": True}, cookie=tok)
                uid = self.uid()
                if not uid:
                    return self.send(401, {"error": "Login required"})
                if self.path == "/api/calendar/oauth/start":
                    if not s.google_oauth_client_id or not s.google_oauth_client_secret:
                        raise ValueError("GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are not configured")
                    try:
                        from google_auth_oauthlib.flow import Flow
                    except ImportError:
                        raise ValueError("Google Calendar OAuth dependencies are not installed")
                    state = secrets.token_urlsafe(32)
                    with LOCK, db(s) as c:
                        c.execute("delete from oauth_states where (uid=? and provider=?) or expires<=?",
                                  (uid, "calendar", time.time()))
                        c.execute("insert into oauth_states(state,uid,expires,code_verifier,provider) values(?,?,?,?,?)",
                                  (state, uid, time.time()+600, "", "calendar"))
                    client_config = {
                        "web": {
                            "client_id": s.google_oauth_client_id,
                            "client_secret": s.google_oauth_client_secret,
                            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                            "token_uri": "https://oauth2.googleapis.com/token",
                        }
                    }
                    flow = Flow.from_client_config(
                        client_config,
                        scopes=["https://www.googleapis.com/auth/calendar.events"],
                        state=state,
                    )
                    flow.redirect_uri = s.calendar_oauth_redirect_uri
                    authorization_url, _ = flow.authorization_url(
                        access_type="offline",
                        include_granted_scopes="true",
                        prompt="consent",
                    )
                    with LOCK, db(s) as c:
                        c.execute("update oauth_states set code_verifier=? where state=? and provider=?",
                                  (getattr(flow, "code_verifier", "") or "", state, "calendar"))
                        c.execute(
                            "insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                            (uid, "Google Calendar OAuth authorization started", "success",
                             s.calendar_oauth_redirect_uri, "integration", "", time.strftime("%Y-%m-%dT%H:%M:%S")),
                        )
                    return self.send(200, {
                        "ok": True,
                        "authorization_url": authorization_url,
                        "redirect_uri": s.calendar_oauth_redirect_uri,
                        "authorized_origin": s.calendar_authorized_origin,
                    })
                if self.path == "/api/calendar/disconnect":
                    with LOCK, db(s) as c:
                        c.execute("delete from calendar_oauth where uid=?", (uid,))
                        c.execute("delete from google_calendar_events where uid=?", (uid,))
                        c.execute("delete from google_calendar_remote_events where uid=?", (uid,))
                        c.execute(
                            "insert into integrations(uid,provider,status,detail,updated) values(?,?,?,?,?) "
                            "on conflict(uid,provider) do update set status=excluded.status,detail=excluded.detail,updated=excluded.updated",
                            (uid, "Google Calendar", "Disconnected", "Google Calendar disconnected",
                             time.strftime("%Y-%m-%dT%H:%M:%S")),
                        )
                        c.execute(
                            "insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                            (uid, "Google Calendar disconnected", "success", "OAuth token removed",
                             "integration", "", time.strftime("%Y-%m-%dT%H:%M:%S")),
                        )
                    return self.send(200, {"ok": True})
                if self.path == "/api/calendar/sync":
                    try:
                        result = sync_google_calendar(s, uid)
                        return self.send(200, result)
                    except Exception as e:
                        detail = str(e)[:200]
                        print("[calendar-sync] "
                              f"type={type(e).__name__} message={detail}", flush=True)
                        raise ValueError(detail)
                if self.path == "/api/sync":
                    sync_result = sync(s, uid, b.get("samples", False))
                    with db(s) as c:
                        c.execute("insert into audit_logs(uid,action,status,details,related_type,related_id,created) values(?,?,?,?,?,?,?)",
                                  (uid, "Email synchronization", "success", "Samples" if b.get("samples") else "Gmail",
                                   "email", "", time.strftime("%Y-%m-%dT%H:%M:%S")))
                    return self.send(200, sync_result)
                if self.path == "/api/gmail/oauth/start":
                    cookie_present = bool(re.search(r"(?:^|;\s*)sid=[\w-]+",
                                                    self.headers.get("Cookie") or ""))
                    print("[oauth] start_request cookie_present=" + str(cookie_present).lower(), flush=True)
                self.send(200, api(s, self.path, b, uid))
            except sqlite3.IntegrityError:
                self.send(409, {"error": "Already exists"})
            except Exception as e:
                self.send(400, {"error": str(e)[:200]})

    return ThreadingHTTPServer(("127.0.0.1", port), H)


def serve_app(s, port=8000):
    srv = make_server(s, port)
    threading.Thread(target=worker, args=(s,), daemon=True).start()
    print(f"ARUVIQ: http://localhost:{port}")
    srv.serve_forever()
