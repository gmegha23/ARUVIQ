"""The agent loop: shield -> extract -> decide -> (approval) -> act -> record."""
import time
import uuid
from dataclasses import asdict

from . import shield
from .audit import Audit
from .checkpoint import BADGES, Checkpoint, PermissionDenied, ToolError
from .extract import extract, make_key
from .models import Action, Extraction, Notice
from .state import State
from .tools.calendar import make_calendar
from .tools.notify import make_notifier
from .tools.sheets import make_sheet

TABS = {"placement": "Placements", "exam": "Academics", "assignment": "Academics", "club": "Events"}
LABEL = {"placement": "Placement", "exam": "Exam", "assignment": "Assignment", "club": "Club event"}
EMOJI = {"placement": "💼", "exam": "📝", "assignment": "📚", "club": "🎉"}
PRIORITY = {"placement": "high", "exam": "high", "assignment": "normal", "club": "low"}
CALENDAR_CATS = {"placement", "exam", "assignment"}
DEADLINE_CATS = CALENDAR_CATS


class Pipeline:
    def __init__(self, settings, approval="defer", quiet=False):
        """approval: 'defer' = pause and wait for a human; 'auto' = approve immediately (demo only)."""
        self.s = settings
        settings.out_dir.mkdir(parents=True, exist_ok=True)
        self.audit = Audit(settings.out_dir)
        self.cp = Checkpoint(self.audit)
        self.state = State(settings.out_dir)
        self.sheet = make_sheet(settings)
        self.calendar = make_calendar(settings)
        self.notifier = make_notifier(settings, quiet=quiet)
        self.approval = approval
        self.reader, self.actor = BADGES["reader"], BADGES["actor"]

    # ------------------------------------------------------------------ public
    def process(self, n: Notice) -> dict:
        if n.msg_id in self.state.data["processed"]:
            self.audit.log("skipped_already_processed", msg_id=n.msg_id)
            return {"msg_id": n.msg_id, "subject": n.subject, "status": "already_processed", "actions": []}
        try:
            res = self._process(n)
        finally:
            self.state.data["processed"].append(n.msg_id)
            self.state.save()
        self.audit.log("email_done", msg_id=n.msg_id, status=res["status"], reasoning=res.get("reason", ""))
        return res

    def resolve(self, pid, approve, by="human"):
        """Resume a paused item after a human decision."""
        p = self.state.data["pending"].pop(pid, None)
        if not p:
            return None
        self.state.save()
        res = {"msg_id": p["msg_id"], "subject": p["subject"], "category": p["category"],
               "deadline": p["deadline"], "confidence": p["confidence"], "actions": []}
        if not approve:
            self.audit.log("approval_denied", agent=by, msg_id=p["msg_id"], reasoning="Human rejected the plan.", approval_id=pid)
            self._notify(p["msg_id"], f"Skipped (rejected): {p['subject']}", "low")
            res.update(status="rejected", reason="human rejected")
            return res
        self.audit.log("approval_granted", agent=by, msg_id=p["msg_id"], reasoning="Human approved the plan; resuming.", approval_id=pid)
        plan = [Action(**a) for a in p["plan"]]
        res.update(self._execute(plan, p["msg_id"], p["key"], p["deadline"], p["title"]))
        return res

    def poll_approvals(self):
        out = []
        for pid, ok in self.notifier.poll():
            r = self.resolve(pid, ok, by="human(telegram)")
            if r:
                out.append(r)
        return out

    # ----------------------------------------------------------------- internals
    def _notify(self, msg_id, text, priority="normal", approval_id=None):
        try:
            self.cp.call(self.actor, "notify.send", self.notifier.send, msg_id=msg_id,
                         reasoning="Keep the human informed.", text=text, priority=priority,
                         approval_id=approval_id)
        except (ToolError, PermissionDenied):
            pass

    def _process(self, n: Notice) -> dict:
        res = {"msg_id": n.msg_id, "subject": n.subject, "status": None, "category": None,
               "deadline": None, "confidence": None, "actions": [], "reason": ""}
        self.audit.log("email_received", agent=self.reader.agent, msg_id=n.msg_id,
                       subject=n.subject, sender_domain=n.sender.split("@")[-1].strip("> "))

        # 1) SHIELD
        scan = shield.scan(n.subject, n.body)
        self.audit.log("shield_scan", agent="shield", msg_id=n.msg_id, verdict=scan.verdict,
                       findings=scan.findings,
                       reasoning={"clean": "No injection or hidden content.",
                                  "warn": "Hidden content found but no instructions; stripped before the model sees it.",
                                  "block": "Instruction-like text aimed at the agent; email quarantined, nothing executed."}[scan.verdict])
        if scan.verdict == "block":
            self._notify(n.msg_id, f"🛡️ Quarantined a suspicious email: \"{n.subject}\". "
                         f"Shield flags: {', '.join(scan.findings)}. No actions were taken.", "high")
            res.update(status="quarantined", reason="; ".join(scan.findings))
            return res

        # 2) EXTRACT (reader agent)
        ex: Extraction = self.cp.call(self.reader, "llm.extract",
                                      lambda subject, body: extract(self.s, subject, body),
                                      msg_id=n.msg_id, reasoning="Turn the email into structured fields.",
                                      subject=n.subject, body=scan.clean_text)
        self.audit.log("extracted", agent=self.reader.agent, msg_id=n.msg_id,
                       reasoning=ex.reasoning, extraction=ex.to_dict())
        res.update(category=ex.category, deadline=ex.deadline, confidence=ex.confidence)

        # 3) DECIDE
        if ex.category == "other":
            self.audit.log("decision", agent="router", msg_id=n.msg_id, decision="ignore",
                           reasoning="Not relevant to placements, academics or clubs.")
            res.update(status="ignored", reason="irrelevant")
            return res

        key = make_key(ex)
        seen = self.state.data["seen"].get(key)
        if seen and seen["deadline"] == ex.deadline:
            self.audit.log("decision", agent="router", msg_id=n.msg_id, decision="skip_duplicate",
                           reasoning=f"Same item and same deadline already logged (key {key}).")
            res.update(status="duplicate", reason=f"already logged as {key}")
            return res

        reasons, note = [], ""
        if seen:
            reasons.append(f"deadline changed {seen['deadline']} -> {ex.deadline}")
            note = f"UPDATE (was {seen['deadline']})"
        if ex.confidence < self.s.approval_threshold:
            reasons.append(f"low confidence {ex.confidence:.2f} < {self.s.approval_threshold}")
        if ex.category in DEADLINE_CATS and not ex.deadline:
            note = note or "NO DEADLINE FOUND - check manually"
            reasons.append("no deadline found")

        plan = self._plan(n, ex, note)
        mode = self.s.approval_mode
        needs = mode == "always" or (mode == "risky" and bool(reasons))
        self.audit.log("decision", agent="router", msg_id=n.msg_id,
                       decision="needs_approval" if needs else "auto_execute",
                       reasoning=("; ".join(reasons) if reasons else "High confidence, new item, safe to act.")
                       + f" Plan: {[a.tool for a in plan]}")

        # 4) APPROVAL GATE (pause / resume)
        if needs and self.approval != "auto":
            pid = uuid.uuid4().hex[:6]
            self.state.data["pending"][pid] = {
                "id": pid, "msg_id": n.msg_id, "subject": n.subject, "category": ex.category,
                "deadline": ex.deadline, "confidence": ex.confidence, "key": key, "title": ex.title,
                "reasons": reasons, "plan": [asdict(a) for a in plan], "created": time.time()}
            self.state.save()
            self.audit.log("paused_for_approval", agent="runner", msg_id=n.msg_id, approval_id=pid,
                           reasoning="Waiting for a human decision; state saved so the run can resume later.")
            self._notify(n.msg_id,
                         f"⏸️ Approval needed [{pid}]\n{n.subject}\nWhy: {'; '.join(reasons) or 'policy: always ask'}\n"
                         f"Proposed: {', '.join(a.tool for a in plan)}", "high", approval_id=pid)
            res.update(status="awaiting_approval", reason="; ".join(reasons) or "policy")
            return res
        if needs:
            self.audit.log("auto_approved", agent="demo-flag", msg_id=n.msg_id,
                           reasoning="--auto-approve used (demo only).")

        # 5) ACT
        res.update(self._execute(plan, n.msg_id, key, ex.deadline, ex.title))
        return res

    def _plan(self, n, ex, note):
        cat, tab = ex.category, TABS[ex.category]
        row = {"logged_at": time.strftime("%Y-%m-%d %H:%M"), "category": cat, "title": ex.title,
               "organisation": ex.organisation, "deadline": ex.deadline or "",
               "eligibility": ex.eligibility, "link": ex.link, "summary": ex.summary,
               "confidence": f"{ex.confidence:.2f}", "status_note": note, "source_email": n.msg_id}
        plan = [Action("sheet.append", {"tab": tab, "row": row}, f"{cat} notices are tracked in the '{tab}' tab")]
        if cat in CALENDAR_CATS and ex.deadline:
            desc = " | ".join(x for x in (ex.eligibility and f"Eligibility: {ex.eligibility}", ex.link, ex.summary[:120]) if x)
            plan.append(Action("calendar.create", {
                "summary": f"[{LABEL[cat]}] {(ex.organisation or ex.title)[:70]}",
                "start": ex.deadline, "minutes": 30, "description": desc},
                "A concrete deadline exists, so create a calendar reminder"))
        lines = [f"{EMOJI[cat]} {LABEL[cat]}: {ex.title}",
                 f"When: {ex.deadline.replace('T', ' ') if ex.deadline else 'not found'}"]
        if ex.eligibility:
            lines.append(f"Eligibility: {ex.eligibility}")
        if ex.link:
            lines.append(f"Link: {ex.link}")
        if note:
            lines.append(f"Note: {note}")
        lines.append(f"Summary: {ex.summary[:140]}")
        plan.append(Action("notify.send", {"text": "\n".join(lines), "priority": PRIORITY[cat]},
                           f"{PRIORITY[cat]}-priority heads-up for a {cat} item"))
        return plan

    def _tool_fn(self, tool):
        return {"sheet.append": self.sheet.append, "calendar.create": self.calendar.create,
                "notify.send": self.notifier.send}[tool]

    def _execute(self, plan, msg_id, key, deadline, title):
        done, errors = [], []
        for a in plan:
            try:
                self.cp.call(self.actor, a.tool, self._tool_fn(a.tool), msg_id=msg_id,
                             reasoning=a.why, **a.args)
                done.append(a.tool)
            except (ToolError, PermissionDenied) as e:
                errors.append(str(e))
        if "sheet.append" in done:
            self.state.data["seen"][key] = {"deadline": deadline, "title": title}
            self.state.save()
        status = "processed" if not errors else "partial_failure"
        if errors:
            self.audit.log("failure_handled", agent="runner", msg_id=msg_id, errors=errors,
                           reasoning="A tool failed after retries; other steps continued and the failure is recorded.")
        return {"status": status, "actions": done, "reason": "; ".join(errors)}
