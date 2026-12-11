# ARUVIQ — Your Student Life, Intelligently Connected

ARUVIQ is the student-intelligence experience built on the Campus Autopilot backend: it connects
college communications, verified deadlines, academic activity and career opportunities in one
personal workspace. It is not a student-information or learning-management system.

**The chore:** college notices (placement drives, exam schedules, assignment deadlines, club events) arrive
as emails. Today you read each one, copy the deadline into a sheet, make a calendar event, and tell yourself
not to forget. ARUVIQ connects that work end to end – and refuses to be tricked by a malicious email.

```
 inbox (Gmail IMAP / sample folder)
        │
   ┌────▼─────┐   hidden text, "ignore previous instructions", exfil attempts → QUARANTINE
   │  SHIELD  │   + PII redaction on everything that leaves the system
   └────┬─────┘
   ┌────▼───────────┐  badge: reader-agent  (may only: mail.fetch, llm.extract)
   │ READER AGENT   │  Claude (or offline heuristic) → category, deadline, eligibility, link, confidence
   └────┬───────────┘
   ┌────▼───────────┐  routes: placement→Placements tab + calendar + HIGH ping
   │ ROUTER         │          exam/assignment→Academics tab + calendar
   │ (decisions are │          club→Events tab + LOW ping      irrelevant→ignored
   │  logged w/ why)│  dedup (same item+deadline) · conflict (deadline changed) · low-confidence
   └────┬───────────┘
        │ risky? ──► PAUSE: state saved, Telegram Approve/Reject buttons (or `main.py approve ID`) ──► RESUME
   ┌────▼───────────┐  badge: actor-agent  (may only: sheet.append, calendar.create, notify.send)
   │ ACTOR AGENT    │  every call passes CHECKPOINT: permission check · PII redaction · retries · logging
   └────┬───────────┘
        ▼
  Google Sheet / CSV · Google Calendar / .ics · Telegram / console        BLACK BOX RECORDER → out/audit.jsonl
```

## Quick start (no accounts, no API keys, no pip install)

```bash
python main.py serve         # 🌐 WEB DASHBOARD at http://localhost:8000  (best for the demo video)
python main.py demo          # runs the 11 sample emails, shows every notification
python main.py pending       # items the agent paused on
python main.py approve <id>  # human approves → agent resumes and acts
python main.py replay        # full audit timeline: every decision + the reasoning
python main.py eval --offline   # labelled evaluation → out/eval/eval_report.md
python -m unittest discover -s tests -v
```
Needs only Python 3.9+. Outputs land in `out/` (`sheet_*.csv`, `calendar.ics`, `notifications.log`, `audit.jsonl`).

## Turning on the real integrations (copy `.env.example` → `.env`)

| Capability | Set | Notes |
|---|---|---|
| Claude extraction | `ANTHROPIC_API_KEY` | Falls back to heuristics automatically if the call fails |
| Gmail inbox | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Connect each user through Settings > Gmail Integration; ARUVIQ requests `gmail.readonly` |
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Create a bot with @BotFather. Inline Approve/Reject buttons; only your chat id is trusted |
| Google Sheets + Calendar | `GOOGLE_SERVICE_ACCOUNT_FILE`, `GOOGLE_SHEET_ID`, `GOOGLE_CALENDAR_ID`; `pip install -r requirements.txt` | Create a service account, **share** the Sheet and Calendar with its email |
| Background runner | `python main.py watch --interval 300` | Polls mail + approval buttons, survives transient errors |

> **Honest status:** the offline path (sample inbox, CSV, .ics, console) is fully tested (16 unit tests + labelled eval).
> The Gmail / Telegram / Google / Claude adapters are written but need your credentials – test each one once
> before the demo (budget ~1 hr for Google service-account setup, it's the usual time sink).

## How it maps to the judging criteria

| Criterion | Where to look |
|---|---|
| System design | `pipeline.py` (loop), `extract.py`, `state.py` (pause/resume), two agents with separate badges |
| Real-world usefulness | Every student has this inbox. Dedup + "deadline extended" conflict handling are what make it trustworthy |
| Safety & control | `shield.py`, `checkpoint.py`, approval gate, retries + partial-failure handling, PII redaction (also inside the audit log) |
| Proof it works | `tests/`, `main.py eval`, `out/audit.jsonl`, `main.py replay` |
| Innovation | Treats email as *untrusted input* (prompt-injection quarantine), least-privilege agent badges, deadline-change detection with human approval |

## 3-minute demo script
Run `python main.py serve` and use the dashboard:
1. **(0:00)** Say the chore in one sentence. Click **Process next email** twice – watch a placement notice land in Sheet + Calendar + Notifications.
2. **(0:30)** Click **Process all**. Point at the stats cards; open the pizza (ignored) and duplicate emails.
3. **(1:00)** Open the injection email: red Shield banner, *no tools ran*. Then paste your own injection in **Try your own email**.
4. **(1:40)** The amber **Agent paused** box: read why, click **Approve** – the Sheet/Calendar update.
5. **(2:15)** Expand an email → **Black-box timeline** (every decision + reasoning).
6. **(2:40)** Show `out/eval/eval_report.md` (accuracy + time saved). End.

## Before you submit (do these – they're what judges verify)
- Replace the **90 s/email manual baseline** in `autopilot/evaluate.py` with a number you actually timed.
- Run it on *your own* real (or realistic) inbox and add 5–10 more labelled emails to `data/labels.json`.
- Commit often (commit history is required) and **credit** AI assistance + any libraries in your write-up.
- Use only synthetic data or data you have consent for.

## Project layout
```
main.py                    CLI (demo, run, watch, pending, approve, reject, replay, eval)
autopilot/pipeline.py      the agent loop + approval pause/resume
autopilot/shield.py        injection detection, hidden-content stripping, PII redaction
autopilot/checkpoint.py    agent badges + the single gate every tool call passes through
autopilot/extract.py       Claude extraction + deterministic fallback
autopilot/audit.py         Black Box Recorder (JSONL)
autopilot/tools/           sources (IMAP/sample), sheets, calendar, notify (Telegram/console)
data/sample_emails/        11 synthetic notices incl. an injection, a duplicate, a conflict
data/labels.json           ground truth for the evaluation
tests/                     16 tests
```

## ARUVIQ web app
    pip install cryptography
    python main.py app      # http://localhost:8000
Register, then Settings > Gmail Integration > Connect College Gmail:
- Create a Google OAuth Web application client.
- Add `http://127.0.0.1:8000/oauth/google/gmail/callback` as the authorized redirect URI.
- Set `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, and `GOOGLE_OAUTH_REDIRECT_URI`.
- Sample emails are available through Settings > Email Automation > Load demo emails.
- OAuth Gmail synchronization uses the official Gmail API and `gmail.readonly`.

## Google Calendar OAuth
- Create or use a Google OAuth 2.0 **Web application** client in Google Cloud Console.
- Enable the **Google Calendar API**.
- Add `http://127.0.0.1:8000/oauth/google/calendar/callback` as an authorized redirect URI.
- Configure this OAuth scope in the consent screen:
  `https://www.googleapis.com/auth/calendar.events`
- Set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` in `.env`.
- Set `GOOGLE_CALENDAR_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/oauth/google/calendar/callback`.
- Open Settings > Calendar, use **Connect Google Calendar**, and grant consent.
- The app uses the authenticated user's primary Google Calendar (`primary`) and does not require `GOOGLE_CALENDAR_ID`.
