# Campus Autopilot – Write-up  (fill the [brackets] with YOUR numbers)

## Problem
Students get [N] college notice emails a week. Each needs reading, a deadline copied to a sheet, a calendar event,
and a reminder. Missed deadlines cost real opportunities (placement registrations, submissions).
I timed the manual process: [X] seconds per email → [Y] minutes/week.

## What I built
An autonomous two-agent pipeline (reader → router → actor) that processes incoming notices end to end:
classify → extract deadline/eligibility/link → deduplicate → log to Sheets → create calendar event → notify on Telegram.

## Architecture
[paste the diagram from README.md]. Key choices: reader and actor agents have separate badges (least privilege);
all tool calls pass one Checkpoint; approval pauses are persisted so a run can resume days later.

## Safety
- Shield quarantines emails containing instructions aimed at the agent (tested with a hidden HTML-comment injection).
- Checkpoint enforces per-agent permissions and redacts phone numbers / IDs / emails from every outbound payload and from the audit log.
- Human approval required for: low-confidence extraction, changed deadlines, missing deadlines.
- Failures: retries with backoff, partial-failure status, everything recorded.

## Evidence
- Evaluation on [N] labelled emails: routing accuracy [..]%, deadline accuracy [..]% (see out/eval/eval_report.md)
- [N] unit tests passing; injection email: 0 actions taken; PII test: 0 leaks in sheet/calendar/notifications/audit
- Real run: [screenshots of Telegram, Sheet, Calendar] and audit replay
- Time: [X] min manual vs [Y] s automated for the same inbox

## Credits
Python stdlib; Claude API ([model]) for extraction; [gspread / google-api-python-client if used]; AI coding assistance: Claude.
