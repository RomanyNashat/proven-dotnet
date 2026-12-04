#!/usr/bin/env python3
"""The API a service builds is the contract the other teams were sent, or this says what differs.

    python contract_check.py diff contracts/visits.openapi.json artifacts/openapi.built.json
    python contract_check.py accept artifacts/openapi.built.json contracts/visits.openapi.json [--handoff handoff.md]

diff:   exit 0 when the built document is the agreed one; otherwise exit 1, with each endpoint that differs and
        what that means for an app already installed (api_handoff.py's rules), and any other difference by
        its place in the document. The title, version and servers are not the contract.
accept: the built document becomes the agreed one, written the same way every time (sorted keys, two-space
        indent). When there was an agreed one before, the handoff for the teams that call the API is written
        too: what changed, an example request and response, the errors.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # no-mutate: any place on the path
from api_handoff import Doc, build, markdown  # noqa: E402

NOT_CONTRACT = ("info", "servers")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def contract(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k not in NOT_CONTRACT}


def differences(a, b, path="", out=None, limit=20) -> list[str]:
    """Where two documents differ, as dotted places, the first `limit` of them."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            place = f"{path}.{key}" if path else key
            if key not in a:
                out.append(f"{place}: only in the built API")
            elif key not in b:
                out.append(f"{place}: only in the agreed contract")
            else:
                differences(a[key], b[key], place, out, limit)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            differences(x, y, f"{path}[{i}]", out, limit)
    elif a != b:
        out.append(f"{path}: {json.dumps(a, ensure_ascii=False)[:60]} → {json.dumps(b, ensure_ascii=False)[:60]}")
    return out


def diff(agreed: dict, built: dict) -> tuple[list[dict], list[str]]:
    if contract(agreed) == contract(built):
        return [], []
    endpoints = build(Doc(agreed), Doc(built))["endpoints"]
    return endpoints, differences(contract(agreed), contract(built))


def write(doc: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])  # no-mutate: help text
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("diff"); d.add_argument("agreed", type=Path); d.add_argument("built", type=Path)
    a = sub.add_parser("accept"); a.add_argument("built", type=Path); a.add_argument("agreed", type=Path)
    a.add_argument("--handoff", type=Path, help="where to write what changed for the teams that call the API")
    a.add_argument("--headers", default="", help="comma-separated headers every call sends, for the handoff")
    args = p.parse_args(argv)
    if args.command == "diff":
        endpoints, places = diff(load(args.agreed), load(args.built))
        if not endpoints and not places:
            print("Contract: the built API is the agreed one.")
            return 0
        print("Contract: the built API differs from the agreed one. The web, mobile and integration teams were sent "
              f"{args.agreed}; build to it, or change it on purpose and tell them.")
        for e in endpoints:
            print(f"- {e['endpoint']} ({e['status']}): " + "; ".join(
                f"{c['where']}{' `' + c['field'] + '`' if c['field'] else ''} {c['what']} ({c['impact']})" for c in e["changes"]))
        for place in places:
            print(f"- {place}")
        print(f"To change the contract on purpose: python contract_check.py accept {args.built} {args.agreed} "
              "--handoff handoff.md, and send handoff.md.")
        return 1
    built = load(args.built)
    if args.agreed.exists():
        old = load(args.agreed)
        if args.handoff:
            headers = [h.strip() for h in args.headers.split(",") if h.strip()]
            args.handoff.write_text(markdown(build(Doc(old), Doc(built)), headers), encoding="utf-8")
        write(built, args.agreed)
        print(f"Contract changed: {args.agreed}." + (f" Send {args.handoff} to the teams that call the API." if args.handoff
              else " Write the handoff with --handoff and send it to the teams that call the API."))
    else:
        write(built, args.agreed)
        print(f"The first contract: {args.agreed}. Send it to the teams that call the API.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
