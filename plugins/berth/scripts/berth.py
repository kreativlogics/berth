#!/usr/bin/env python3
"""berth claims.

  berth.py status [--json] [ENV ...]       Who holds each guarded environment, with lock refs.
  berth.py claim ENV [--hours N] [--reason TEXT]
                                           Claim an environment (at most max_claim_hours).
  berth.py extend ENV [--hours N]          Move your claim's end to N hours from now (same cap).
  berth.py release ENV                     Remove your own claim. Never removes someone else's.
  berth.py takeover ENV --ref REF [--yes] [--hours N] [--reason TEXT]
                                           Replace a stale lock (expired, or older than stale_after_hours with
                                           no end time). REF is the lock ref status shows. A person confirms.

Common: --data DIR, --project-dir DIR.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)

from berth import cfg, claims, locks, store  # noqa: E402

LABELS = {
    locks.FREE: "free",
    locks.MINE: "yours",
    locks.MINE_EXPIRED: "yours, expired",
    locks.OTHER: "held",
    locks.OTHER_STALE: "held, stale",
    locks.AMBIGUOUS: "ambiguous",
}


def _service(args):
    data = args.data or os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.join(os.path.expanduser("~"), ".claude",
                                                                             "berth")
    project = args.project_dir or cfg.find_project(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    try:
        eff = cfg.resolve(data, project)
    except cfg.ConfigError as exc:
        sys.exit("Config error: %s" % exc)
    for note in eff.notes:
        print("Note: %s" % note, file=sys.stderr)
    return claims.Service(eff, project, data)


def cmd_status(svc, args):
    if not svc.guarded() and args.json:
        print(json.dumps({"me": svc.me, "store": None, "environments": [], "global": None}, indent=2, sort_keys=True))
        return
    if not svc.guarded():
        if _in_git(svc.project_dir):
            print("No guarded environments here. Choose them with /berth:config init.")
        else:
            print("No guarded environments here, and this folder is not in a git repository. berth needs a git remote, "
                  "or a local store: /berth:config explain store.")
        return
    rows, glob = svc.status(args.envs or None)
    if args.json:
        print(json.dumps({"me": svc.me, "store": svc.store.describe(), "environments": rows, "global": glob},
                         indent=2, sort_keys=True))
        return
    print("You are %s (%s). Store: %s." % (svc.me, svc.me_source, svc.store.describe()))
    if not rows:
        print("No guarded environments. Add one with /berth:config (berthcfg.py set environments ...) or run "
              "berthcfg.py detect.")
    for row in rows:
        ref = "  ref %s" % row["ref"] if row["ref"] else ""
        label = LABELS[row["state"]]
        text = "" if row["text"] == label else row["text"]
        print(("  %-16s %-15s %s%s" % (row["env"], label, text, ref)).rstrip())
    if glob:
        print("  %-16s %-15s %s  ref %s" % ("(global)", LABELS[glob["state"]], glob["text"], glob["ref"]))


def _in_git(folder):
    folder = os.path.abspath(folder or os.getcwd())
    while True:
        if os.path.exists(os.path.join(folder, ".git")):
            return True
        parent = os.path.dirname(folder)
        if parent == folder:
            return False
        folder = parent


def cmd_claim(svc, args):
    print(svc.claim(args.env, args.hours, args.reason))


def cmd_extend(svc, args):
    print(svc.extend(args.env, args.hours))


def cmd_release(svc, args):
    print(svc.release(args.env))


def cmd_takeover(svc, args):
    if not args.yes:
        if not sys.stdin.isatty():
            sys.exit("takeover replaces someone else's lock. Run it again with --yes once a person has agreed.")
        answer = input("Replace the stale lock on %s (ref %s)? Type yes: " % (args.env, args.ref))
        if answer.strip().lower() != "yes":
            sys.exit("Nothing changed.")
    print(svc.takeover(args.env, args.ref, args.hours, args.reason))


def build_parser():
    p = argparse.ArgumentParser(prog="berth.py", allow_abbrev=False, description="Deploy claims on lock branches.",
                                epilog="Exit codes: 0 done, 1 refused, 2 usage, 3 store failed.")
    p.add_argument("--data", help="berth's data folder (the hooks' folder when Claude runs it)")
    p.add_argument("--project-dir", help="the project to use instead of the current folder's")
    sub = p.add_subparsers(dest="cmd", metavar="command")
    s = sub.add_parser("status", allow_abbrev=False, help="who holds each guarded environment, with lock refs")
    s.add_argument("envs", nargs="*", help="only these environments (default: every guarded one)")
    s.add_argument("--json", action="store_true", help="print JSON instead of a table")
    s = sub.add_parser("claim", allow_abbrev=False, help="claim an environment for up to max_claim_hours")
    s.add_argument("env", help="the guarded environment to claim")
    s.add_argument("--hours", type=float, help="how long the claim runs (default: max_claim_hours)")
    s.add_argument("--reason", help="why, shown to others (under 200 characters)")
    s = sub.add_parser("extend", allow_abbrev=False, help="move your claim's end to N hours from now")
    s.add_argument("env", help="the environment you hold")
    s.add_argument("--hours", type=float, help="hours from now for the new end (default: max_claim_hours)")
    s = sub.add_parser("release", allow_abbrev=False, help="remove your own claim (never someone else's)")
    s.add_argument("env", help="the environment you hold")
    s = sub.add_parser("takeover", allow_abbrev=False, help="replace a stale lock; a person confirms")
    s.add_argument("env", help="the environment with a stale lock")
    s.add_argument("--ref", required=True, help="the lock's ref as status shows it (at least 7 characters)")
    s.add_argument("--yes", action="store_true", help="the person at the keyboard confirmed")
    s.add_argument("--hours", type=float, help="how long your claim runs (default: max_claim_hours)")
    s.add_argument("--reason", help="why, shown to others (under 200 characters)")
    for sp in sub.choices.values():
        sp.add_argument("--data", default=argparse.SUPPRESS, help="berth's data folder")
        sp.add_argument("--project-dir", default=argparse.SUPPRESS, help="the project to use")
    return p


def _os_problem(exc):
    """One line for a file berth could not read or write (a data-folder file with the wrong owner, say)."""
    where = exc.filename or "a file in berth's data folder"
    return "berth: cannot use %s: %s. Run /berth:config doctor." % (where, exc.strerror or exc)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return 2
    if getattr(args, "reason", None) is not None and len(args.reason) > 200:
        sys.exit("Keep the reason under 200 characters.")
    handler = globals()["cmd_" + args.cmd]
    try:
        svc = _service(args)
        handler(svc, args)
    except OSError as exc:
        print(_os_problem(exc), file=sys.stderr)
        return 3
    except claims.ClaimError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except store.StoreError as exc:
        print("The claim store failed: %s" % exc, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
