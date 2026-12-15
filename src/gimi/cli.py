"""The `gimi` command.

gimi serve                 start the API and the dashboard
gimi create-key NAME       make an API key (add --admin for the first one)
gimi scan FILE --url URL   screen one local file and print the verdict
gimi eval                  run the sample pages and print the scores
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("gimi.api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def _create_key(args: argparse.Namespace) -> int:
    from . import db

    db.init_db()
    record, secret = db.create_key(args.name, "admin" if args.admin else "user", args.rate)
    print(f"Created {record['role']} key '{record['name']}' ({record['id']}).")
    print()
    print(f"  {secret}")
    print()
    print("Copy it now. Only its hash is stored, so it cannot be shown again.")
    return 0


def _scan(args: argparse.Namespace) -> int:
    from .engine import scan

    body = Path(args.file).read_text(encoding="utf-8", errors="replace")
    is_text = args.text or args.file.endswith(".txt")
    result = scan(url=args.url, **({"text": body} if is_text else {"html": body}))
    print(json.dumps(result.response.model_dump(mode="json"), indent=2, ensure_ascii=False))
    return 0 if result.response.verdict.value in ("PASS", "FLAG") else 2


def _eval(args: argparse.Namespace) -> int:
    from .evaluate import main as eval_main

    return eval_main(Path(args.samples), write=args.write)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gimi", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="start the API and the dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true", help="restart when code changes")
    serve.set_defaults(func=_serve)

    key = sub.add_parser("create-key", help="make an API key")
    key.add_argument("name")
    key.add_argument("--admin", action="store_true")
    key.add_argument("--rate", type=int, default=None, help="requests per minute")
    key.set_defaults(func=_create_key)

    one = sub.add_parser("scan", help="screen one local file")
    one.add_argument("file")
    one.add_argument("--url", default=None, help="where the file came from")
    one.add_argument("--text", action="store_true", help="treat the file as plain text")
    one.set_defaults(func=_scan)

    ev = sub.add_parser("eval", help="run the sample pages")
    ev.add_argument("--samples", default="samples")
    ev.add_argument("--write", default=None, help="also write the report to this file")
    ev.set_defaults(func=_eval)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
