#!/usr/bin/env python3
"""Campus Autopilot CLI.

  python main.py demo                 # clean offline demo on the sample inbox (auto-approves nothing)
  python main.py run [--source imap]  # process the inbox once
  python main.py watch --interval 300 # background runner (polls mail + approvals)
  python main.py pending | approve ID | reject ID
  python main.py replay [RUN_ID]      # Black Box Recorder timeline
  python main.py eval [--offline]     # labelled evaluation -> out/eval/eval_report.md
  python main.py serve [--port 8000]  # WEB DASHBOARD (open http://localhost:8000)
"""
import argparse
import shutil
import sys
import time

from autopilot.audit import read_log
from autopilot.config import Settings
from autopilot.evaluate import run_eval
from autopilot.pipeline import Pipeline
from autopilot.state import State
from autopilot.tools.sources import ImapSource, SampleSource


def get_source(s, name):
    if name == "imap":
        if not (s.imap_user and s.imap_password):
            sys.exit("Set IMAP_USER and IMAP_PASSWORD in .env to use --source imap")
        return ImapSource(s.imap_host, s.imap_user, s.imap_password)
    return SampleSource(s.sample_dir)


def print_results(results):
    print(f"\n{'EMAIL':34} {'STATUS':20} {'CATEGORY':11} DEADLINE")
    for r in results:
        print(f"{r['msg_id'][:33]:34} {r['status']:20} {(r.get('category') or '-'):11} {r.get('deadline') or '-'}")
    print()


def cmd_replay(s, run_id):
    recs = read_log(s.out_dir, run_id)
    if not recs:
        print("No audit records yet. Run `python main.py demo` first.")
        return
    print(f"{len(recs)} events across {len({r['run_id'] for r in recs})} run(s)\n")
    last = None
    for r in recs:
        if r["msg_id"] != last:
            last = r["msg_id"]
            print(f"\n=== {last} ===")
        d = r["data"]
        extra = ""
        if r["event"] in ("tool_call", "tool_denied", "tool_result", "tool_error"):
            extra = f" tool={d.get('tool')}"
        elif r["event"] == "shield_scan":
            extra = f" verdict={d.get('verdict')} {d.get('findings') or ''}"
        elif r["event"] == "extracted":
            e = d["extraction"]
            extra = f" cat={e['category']} deadline={e['deadline']} conf={e['confidence']} via={e['source']}"
        elif r["event"] in ("decision",):
            extra = f" -> {d.get('decision')}"
        print(f"{r['seq']:>3} {r['ts'][11:]} {r['agent']:<14} {r['event']:<24}{extra}")
        if r["reasoning"]:
            print(f"      why: {r['reasoning'][:160]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    r = sub.add_parser("run"); r.add_argument("--source", default="samples", choices=["samples", "imap"])
    r.add_argument("--auto-approve", action="store_true", help="demo only: skip human approval")
    r.add_argument("--reset", action="store_true")
    w = sub.add_parser("watch"); w.add_argument("--source", default="imap", choices=["samples", "imap"])
    w.add_argument("--interval", type=int, default=300)
    sub.add_parser("pending")
    for c in ("approve", "reject"):
        sub.add_parser(c).add_argument("id")
    rp = sub.add_parser("replay"); rp.add_argument("run_id", nargs="?")
    e = sub.add_parser("eval"); e.add_argument("--offline", action="store_true")
    sv = sub.add_parser("serve"); sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--no-browser", action="store_true")
    ap2 = sub.add_parser("app"); ap2.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    s = Settings.from_env()

    if a.cmd == "app":
        from autopilot.webapp import serve_app
        status = s.gmail_oauth_credentials_status
        print("Gmail OAuth configuration:",
              f"client_id={'present' if status['client_id'] else 'missing'}",
              f"client_secret={'present' if status['client_secret'] else 'missing'}",
              f"redirect_uri={'present' if status['redirect_uri'] else 'missing'}")
        serve_app(s, a.port)
    elif a.cmd == "demo":
        shutil.rmtree(s.out_dir, ignore_errors=True)
        p = Pipeline(s)
        print(f"Extractor: {'Claude ' + s.model if s.use_llm else 'offline heuristic'} | notices in sample inbox\n")
        results = []
        for n in SampleSource(s.sample_dir).fetch():
            print(f"-> {n.msg_id}: {n.subject[:70]}")
            results.append(p.process(n))
        print_results(results)
        print(f"Outputs in {s.out_dir}/ : sheet_*.csv, calendar.ics, notifications.log, audit.jsonl")
        print("Next: `python main.py pending`, then `approve <id>`, then `python main.py replay`")
    elif a.cmd == "run":
        if a.reset:
            shutil.rmtree(s.out_dir, ignore_errors=True)
        p = Pipeline(s, approval="auto" if a.auto_approve else "defer")
        print_results([p.process(n) for n in get_source(s, a.source).fetch()])
    elif a.cmd == "watch":
        p = Pipeline(s)
        src = get_source(s, a.source)
        print(f"Watching every {a.interval}s. Ctrl+C to stop.")
        while True:
            try:
                for n in src.fetch():
                    p.process(n)
                p.poll_approvals()
            except Exception as ex:  # noqa: BLE001 - a background runner must survive transient errors
                p.audit.log("runner_error", agent="runner", reasoning=repr(ex)[:200])
                print("cycle error:", repr(ex)[:120])
            time.sleep(a.interval)
    elif a.cmd == "pending":
        pend = State(s.out_dir).data["pending"]
        if not pend:
            print("Nothing waiting for approval.")
        for pid, p_ in pend.items():
            print(f"[{pid}] {p_['subject']}\n      why: {'; '.join(p_['reasons'])}\n"
                  f"      plan: {[x['tool'] for x in p_['plan']]}")
    elif a.cmd in ("approve", "reject"):
        res = Pipeline(s).resolve(a.id, a.cmd == "approve")
        print(res if res else f"No pending item {a.id}")
    elif a.cmd == "replay":
        cmd_replay(s, a.run_id)
    elif a.cmd == "serve":
        from autopilot.dashboard import serve
        serve(s, a.port, open_browser=not a.no_browser)
    elif a.cmd == "eval":
        _, report = run_eval(s, offline=a.offline)
        print(report)


if __name__ == "__main__":
    main()
