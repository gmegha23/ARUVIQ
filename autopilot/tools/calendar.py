"""Calendar sink: local .ics file (offline, importable into any calendar) or Google Calendar."""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HEADER = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//campus-autopilot//EN\n"
FOOTER = "END:VCALENDAR\n"


def _esc(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


class LocalCalendar:
    def __init__(self, out_dir):
        self.path = Path(out_dir) / "calendar.ics"

    def create(self, summary, start, minutes=30, description=""):
        s = datetime.strptime(start, "%Y-%m-%dT%H:%M")
        e = s + timedelta(minutes=int(minutes))
        ev = ("BEGIN:VEVENT\n"
              f"UID:{uuid.uuid4()}@campus-autopilot\n"
              f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\n"
              f"DTSTART:{s.strftime('%Y%m%dT%H%M%S')}\n"
              f"DTEND:{e.strftime('%Y%m%dT%H%M%S')}\n"
              f"SUMMARY:{_esc(summary)}\n"
              f"DESCRIPTION:{_esc(description)}\n"
              "BEGIN:VALARM\nACTION:DISPLAY\nDESCRIPTION:Reminder\nTRIGGER:-PT1H\nEND:VALARM\n"
              "END:VEVENT\n")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        body = ""
        if self.path.exists():
            body = self.path.read_text(encoding="utf-8").replace(HEADER, "").replace(FOOTER, "")
        self.path.write_text(HEADER + body + ev + FOOTER, encoding="utf-8")
        return f"event '{summary[:50]}' at {start} -> {self.path.name}"


class GoogleCalendar:
    def __init__(self, calendar_id, sa_file, tz):
        from google.oauth2 import service_account  # lazy: optional dependency
        from googleapiclient.discovery import build
        creds = service_account.Credentials.from_service_account_file(
            sa_file, scopes=["https://www.googleapis.com/auth/calendar"])
        self.svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self.cal_id, self.tz = calendar_id, tz

    def create(self, summary, start, minutes=30, description=""):
        s = datetime.strptime(start, "%Y-%m-%dT%H:%M")
        e = s + timedelta(minutes=int(minutes))
        body = {"summary": summary, "description": description,
                "start": {"dateTime": s.isoformat(), "timeZone": self.tz},
                "end": {"dateTime": e.isoformat(), "timeZone": self.tz},
                "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 60}]}}
        ev = self.svc.events().insert(calendarId=self.cal_id, body=body).execute()
        return f"google event {ev.get('id')}"


def make_calendar(s):
    if s.calendar_id and s.sa_file:
        return GoogleCalendar(s.calendar_id, s.sa_file, s.timezone)
    return LocalCalendar(s.out_dir)
