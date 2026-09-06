"""`hl` - the command line for the health ledger.

  hl init                 create the data folder, database and profile
  hl demo                 load 90 days of realistic sample data (no accounts needed)
  hl login garmin         one-time Garmin login; saves refreshable tokens, not your password
  hl login renpho         stores your Renpho email+password locally (Renpho has no tokens)
  hl sync [all|garmin|renpho] [--days N | --since DATE]
  hl status               what is in the ledger and when it was last synced
  hl note DATE KIND [TEXT]  annotate a day (illness, travel, alcohol, ...)
  hl mcp                  run the MCP server (Claude Desktop / Claude Code start this for you)
  hl mcp-config           print the exact config to paste into Claude Desktop / Claude Code
  hl config               print paths
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from . import __version__, config, db, ledger
from .sources.base import RateLimited


def _eprint(*a: object) -> None:
    print(*a, file=sys.stderr)


# ---------- commands ----------

def cmd_init(_: argparse.Namespace) -> int:
    config.ensure_home()
    conn = db.connect()
    conn.close()
    p = config.ensure_profile()
    print(f"Data folder : {config.home()}")
    print(f"Database    : {config.db_path()}")
    print(f"Profile     : {p}  <- open this and fill it in; Claude reads it")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from .sources import demo

    config.ensure_home()
    config.ensure_profile()
    conn = db.connect()
    real = conn.execute(
        "SELECT COUNT(*) FROM (SELECT date FROM daily_summary WHERE source!='demo' UNION ALL SELECT date FROM body_composition WHERE source!='demo')"
    ).fetchone()[0]
    if real and not args.force:
        _eprint("The ledger already contains real data. Demo data would mix with it. Use --force if you really want that.")
        return 2
    if args.clear:
        demo.clear(conn)
        conn.close()
        print("Sample data removed.")
        return 0
    if args.reset:
        demo.clear(conn)
    counts = demo.load(conn, days=args.days, seed=args.seed)
    conn.close()
    print("Loaded sample data:", json.dumps(counts))
    print("Next: run `hl mcp-config` and add the server to Claude, then ask Claude for your weekly review.")
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    config.ensure_home()
    if args.source == "garmin":
        from .sources.garmin import GarminSource

        email = input("Garmin email: ").strip()
        password = getpass.getpass("Garmin password (not stored): ")

        def prompt_mfa() -> str:
            return input("Garmin sent you a code (email or authenticator). Enter it: ").strip()

        try:
            name = GarminSource.login_and_save(email, password, config.garmin_tokens_dir(), prompt_mfa=prompt_mfa)
        except Exception as exc:  # noqa: BLE001
            _eprint(f"Garmin login failed: {exc}")
            _eprint("If you see 429 / Too Many Requests, wait an hour and try again. Do not retry in a loop.")
            return 1
        print(f"Garmin login OK{f' as {name}' if name else ''}. Tokens saved to {config.garmin_tokens_dir()} (treat like a password).")
        return 0

    if args.source == "renpho":
        from .sources.renpho import RenphoSource

        print("Note: use the account from the 'Renpho Health' app (blue icon). The old 'Renpho' app is not supported.")
        email = input("Renpho email: ").strip()
        password = getpass.getpass("Renpho password: ")
        try:
            info = RenphoSource.verify_login(email, password)
        except Exception as exc:  # noqa: BLE001
            _eprint(f"Renpho login failed: {exc}")
            return 1
        config.set_secret("renpho", {"email": email, "password": password})
        print(f"Renpho login OK (user id {info.get('user_id')}).")
        print(f"Renpho has no long-lived tokens, so the password is stored locally in {config.secrets_path()} (mode 600).")
        return 0
    return 2


def _sync_window(conn, source: str, args: argparse.Namespace) -> tuple[date, date]:
    end = date.today()
    if args.since:
        return date.fromisoformat(args.since), end
    if args.days:
        return end - timedelta(days=args.days - 1), end
    last = db.last_sync(conn, source, ok_only=True)
    if source == "renpho" and not last:
        return date(2000, 1, 1), end  # Renpho returns full history in one call; take all of it the first time
    if last and last["range_end"]:
        # overlap two days so late-arriving Garmin data (sleep, HRV) gets corrected
        return date.fromisoformat(last["range_end"]) - timedelta(days=2), end
    return end - timedelta(days=29), end


def cmd_sync(args: argparse.Namespace) -> int:
    import logging

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    logging.getLogger("garminconnect").setLevel(logging.WARNING)
    logging.getLogger("garth").setLevel(logging.WARNING)
    config.ensure_home()
    conn = db.connect()
    raw = None if args.no_raw else config.raw_dir()
    sources = ["garmin", "renpho"] if args.source == "all" else [args.source]
    rc = 0
    for name in sources:
        start, end = _sync_window(conn, name, args)
        run_id = db.start_sync_run(conn, name, start.isoformat(), end.isoformat())
        try:
            if name == "garmin":
                from .sources.garmin import GarminSource

                if not config.garmin_tokens_dir().exists():
                    raise RuntimeError("No Garmin tokens. Run `hl login garmin` first.")
                src = GarminSource.from_tokens(config.garmin_tokens_dir(), raw_dir=raw)
            else:
                from .sources.renpho import RenphoSource

                sec = config.get_secret("renpho")
                if not sec.get("email"):
                    raise RuntimeError("No Renpho credentials. Run `hl login renpho` first.")
                src = RenphoSource.from_credentials(sec["email"], sec["password"], raw_dir=raw)
            _eprint(f"[{name}] syncing {start} .. {end}")
            n = src.sync(conn, start, end)
            db.finish_sync_run(conn, run_id, True, n)
            print(f"[{name}] OK, {n} rows written")
        except RateLimited as exc:
            db.finish_sync_run(conn, run_id, False, 0, str(exc))
            _eprint(f"[{name}] rate limited: {exc}\nStop for at least an hour. Existing data is intact.")
            rc = 1
        except Exception as exc:  # noqa: BLE001
            db.finish_sync_run(conn, run_id, False, 0, repr(exc))
            _eprint(f"[{name}] failed: {exc}")
            rc = 1
    conn.close()
    return rc


def cmd_status(_: argparse.Namespace) -> int:
    if not config.db_path().exists():
        print(ledger.NO_DB_MESSAGE)
        return 1
    conn = db.connect(readonly=True)
    st = ledger.sync_status(conn)
    conn.close()
    print(f"Database: {config.db_path()}")
    print("\nTables:")
    for t, s in st["tables"].items():
        print(f"  {t:17s} {s['rows']:6d} rows   {s['first_date'] or '-'} .. {s['last_date'] or '-'}")
    print("\nFreshness:")
    for k, v in st["freshness"].items():
        print(f"  {k:13s} last {v['last_date'] or '-'}  ({v['days_ago'] if v['days_ago'] is not None else '-'} days ago)")
    print("\nSources:")
    for s, v in st["sources"].items():
        ok = v["last_success"]
        att = v["last_attempt"]
        line = f"  {s:7s} last success: {ok['finished_at'] if ok else '-'}"
        if att and not att["ok"]:
            line += f"   LAST ATTEMPT FAILED: {att['error']}"
        print(line)
    return 0


def cmd_note(args: argparse.Namespace) -> int:
    conn = db.connect()
    date.fromisoformat(args.date)
    nid = db.add_annotation(conn, args.date, args.kind, args.note)
    conn.close()
    print(f"Annotation #{nid} added for {args.date}: {args.kind} {args.note or ''}")
    return 0


def cmd_mcp(_: argparse.Namespace) -> int:
    from .mcp_server import main as mcp_main

    mcp_main()
    return 0


def cmd_mcp_config(_: argparse.Namespace) -> int:
    py = sys.executable
    home = str(config.home())
    desktop = {
        "mcpServers": {
            "health-ledger": {
                "command": py,
                "args": ["-m", "health_ledger.mcp_server"],
                "env": {config.ENV_HOME: home},
            }
        }
    }
    print("=== Claude Desktop ===")
    print("Open: Claude Desktop > Settings > Developer > Edit Config, and merge this in")
    print("(file is usually ~/Library/Application Support/Claude/claude_desktop_config.json on macOS):")
    print(json.dumps(desktop, indent=2))
    print("\n=== Claude Code (run this once in a terminal) ===")
    print(f"claude mcp add --scope user --env {config.ENV_HOME}={home} health-ledger -- {py} -m health_ledger.mcp_server")
    print("\nThen restart Claude Desktop, or run /mcp in Claude Code, and ask: 'give me my weekly health review'.")
    return 0


def cmd_config(_: argparse.Namespace) -> int:
    print(json.dumps({
        "home": str(config.home()), "db": str(config.db_path()), "profile": str(config.profile_path()),
        "garmin_tokens": str(config.garmin_tokens_dir()), "secrets": str(config.secrets_path()), "raw": str(config.raw_dir()),
        "python": sys.executable, "version": __version__,
    }, indent=2))
    return 0


# ---------- parser ----------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hl", description="Health ledger: Garmin + Renpho -> local database -> Claude")
    p.add_argument("--version", action="version", version=f"hl {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="create data folder, database and profile").set_defaults(fn=cmd_init)

    d = sub.add_parser("demo", help="load realistic sample data (no accounts needed)")
    d.add_argument("--days", type=int, default=90)
    d.add_argument("--seed", type=int, default=42)
    d.add_argument("--reset", action="store_true", help="delete previous demo rows first, then load again")
    d.add_argument("--clear", action="store_true", help="delete demo rows and stop (do this before syncing real data)")
    d.add_argument("--force", action="store_true", help="allow mixing with real data")
    d.set_defaults(fn=cmd_demo)

    l = sub.add_parser("login", help="log in to a source once")
    l.add_argument("source", choices=["garmin", "renpho"])
    l.set_defaults(fn=cmd_login)

    s = sub.add_parser("sync", help="pull new data into the ledger")
    s.add_argument("source", nargs="?", default="all", choices=["all", "garmin", "renpho"])
    s.add_argument("--days", type=int, help="sync the last N days")
    s.add_argument("--since", help="sync from this ISO date")
    s.add_argument("--no-raw", action="store_true", help="do not keep raw vendor payloads on disk")
    s.set_defaults(fn=cmd_sync)

    sub.add_parser("status", help="show what is in the ledger").set_defaults(fn=cmd_status)

    n = sub.add_parser("note", help="annotate a day")
    n.add_argument("date")
    n.add_argument("kind", help="e.g. illness, travel, alcohol, injury")
    n.add_argument("note", nargs="?")
    n.set_defaults(fn=cmd_note)

    sub.add_parser("mcp", help="run the MCP server over stdio").set_defaults(fn=cmd_mcp)
    sub.add_parser("mcp-config", help="print Claude Desktop / Claude Code configuration").set_defaults(fn=cmd_mcp_config)
    sub.add_parser("config", help="print paths").set_defaults(fn=cmd_config)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
