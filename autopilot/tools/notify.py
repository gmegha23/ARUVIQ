"""Notifier: console + log file (offline) or Telegram with inline Approve/Reject buttons."""
import json
import time
import urllib.request
from pathlib import Path


class ConsoleNotifier:
    def __init__(self, out_dir, quiet=False):
        self.path = Path(out_dir) / "notifications.log"
        self.quiet = quiet

    def send(self, text, priority="normal", approval_id=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = f"[{time.strftime('%H:%M:%S')}] ({priority}) {text}"
        if approval_id:
            line += f"\n    -> approve:  python main.py approve {approval_id}   |   reject:  python main.py reject {approval_id}"
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n\n")
        if not self.quiet:
            print("   NOTIFY>", line.replace("\n", "\n          "))
        return "console+log"

    def poll(self):
        return []


class TelegramNotifier:
    def __init__(self, token, chat_id):
        self.token, self.chat_id, self.offset = token, str(chat_id), None

    def _api(self, method, payload):
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}",
            data=json.dumps(payload).encode(), headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)

    def send(self, text, priority="normal", approval_id=None):
        payload = {"chat_id": self.chat_id, "text": text[:3900], "disable_web_page_preview": True}
        if approval_id:
            payload["reply_markup"] = {"inline_keyboard": [[
                {"text": "Approve", "callback_data": f"approve:{approval_id}"},
                {"text": "Reject", "callback_data": f"reject:{approval_id}"}]]}
        self._api("sendMessage", payload)
        return "telegram"

    def poll(self):
        """Return [(approval_id, approve_bool)] from button presses. Only our own chat is trusted."""
        payload = {"timeout": 0, "allowed_updates": ["callback_query"]}
        if self.offset:
            payload["offset"] = self.offset
        out = []
        for u in self._api("getUpdates", payload).get("result", []):
            self.offset = u["update_id"] + 1
            cb = u.get("callback_query")
            if not cb or str(cb.get("message", {}).get("chat", {}).get("id")) != self.chat_id:
                continue
            action, _, pid = cb.get("data", "").partition(":")
            if action in ("approve", "reject") and pid:
                out.append((pid, action == "approve"))
                try:
                    self._api("answerCallbackQuery", {"callback_query_id": cb["id"], "text": action.title() + "d"})
                except Exception:  # noqa: BLE001
                    pass
        return out


def make_notifier(s, quiet=False):
    if s.tg_token and s.tg_chat:
        return TelegramNotifier(s.tg_token, s.tg_chat)
    return ConsoleNotifier(s.out_dir, quiet=quiet)
