"""Agent Badges + Checkpoint: every tool call goes through Checkpoint.call().

Each agent has its own badge (identity + least-privilege permission set). There is no shared
master key: the reader agent can never touch outbound tools, the actor agent can never read mail.
Outbound payloads are PII-redacted here, in one place, before they leave the system.
"""
import time
from dataclasses import dataclass
from typing import FrozenSet

from .shield import redact_obj

OUTBOUND = {"sheet.append", "calendar.create", "notify.send"}


class PermissionDenied(Exception):
    pass


class ToolError(Exception):
    pass


@dataclass(frozen=True)
class Badge:
    agent: str
    permissions: FrozenSet[str]


BADGES = {
    "reader": Badge("reader-agent", frozenset({"mail.fetch", "llm.extract"})),
    "actor": Badge("actor-agent", frozenset({"sheet.append", "calendar.create", "notify.send"})),
}


def _brief(args):
    out = {}
    for k, v in args.items():
        if isinstance(v, str):
            out[k] = v if len(v) <= 80 else v[:80] + f"...(+{len(v) - 80} chars)"
        elif isinstance(v, dict):
            out[k] = _brief(v)
        else:
            out[k] = v
    return out


class Checkpoint:
    def __init__(self, audit, retries=2):
        self.audit = audit
        self.retries = retries

    def call(self, badge, tool, fn, msg_id=None, reasoning="", **args):
        if tool not in badge.permissions:
            self.audit.log("tool_denied", agent=badge.agent, msg_id=msg_id,
                           reasoning=f"{badge.agent} has no permission for '{tool}'", tool=tool)
            raise PermissionDenied(f"{badge.agent} may not call {tool}")
        if tool in OUTBOUND:
            args = redact_obj(args)
        self.audit.log("tool_call", agent=badge.agent, msg_id=msg_id, reasoning=reasoning,
                       tool=tool, args=_brief(args))
        last = None
        for attempt in range(1, self.retries + 2):
            try:
                result = fn(**args)
                self.audit.log("tool_result", agent=badge.agent, msg_id=msg_id, tool=tool,
                               ok=True, attempt=attempt, result=str(result)[:120])
                return result
            except Exception as e:  # noqa: BLE001 - we log and retry any tool failure
                last = e
                self.audit.log("tool_error", agent=badge.agent, msg_id=msg_id, tool=tool,
                               attempt=attempt, error=repr(e)[:200])
                time.sleep(0.2 * attempt)
        raise ToolError(f"{tool} failed after {self.retries + 1} attempts: {last!r}")
