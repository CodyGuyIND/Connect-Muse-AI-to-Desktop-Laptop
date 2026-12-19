#!/usr/bin/env python3
"""
Muse AI-side client for the PC Agent.

Environment:
  PC_AGENT_URL    e.g. http://100.x.x.x:8765   (user PC's Tailscale IP)
  PC_AGENT_TOKEN  token shown in the agent window on the PC

Examples:
  python client.py health
  python client.py screenshot screen.png
  python client.py screenshot screen.jpg --scale 0.5
  python client.py size
  python client.py click 640 360
  python client.py double-click 640 360
  python client.py right-click 640 360
  python client.py move 640 360
  python client.py drag 100 100 500 400
  python client.py scroll -5
  python client.py type "Hello After Effects"
  python client.py press enter
  python client.py hotkey ctrl s
  python client.py stop
"""

import argparse
import json
import os
import sys
import urllib.request


def _request(method: str, path: str, body: dict | None = None) -> tuple[int, bytes]:
    base = os.environ.get("PC_AGENT_URL", "http://127.0.0.1:8765").rstrip("/")
    token = os.environ.get("PC_AGENT_TOKEN", "")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("X-Agent-Token", token)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _print_json(status: int, payload: bytes) -> int:
    try:
        print(json.dumps(json.loads(payload), indent=2))
    except Exception:
        print(payload.decode("utf-8", "replace"))
    return 0 if status < 400 else 1


def main() -> int:
    p = argparse.ArgumentParser(description="Muse AI PC Agent client")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health")
    sub.add_parser("size")
    sub.add_parser("stop")

    s = sub.add_parser("screenshot")
    s.add_argument("outfile")
    s.add_argument("--scale", type=float, default=1.0)

    for name in ("click", "double-click", "right-click", "move"):
        c = sub.add_parser(name)
        c.add_argument("x", type=int)
        c.add_argument("y", type=int)

    d = sub.add_parser("drag")
    d.add_argument("from_x", type=int)
    d.add_argument("from_y", type=int)
    d.add_argument("to_x", type=int)
    d.add_argument("to_y", type=int)

    sc = sub.add_parser("scroll")
    sc.add_argument("amount", type=int, help="positive = up, negative = down")

    t = sub.add_parser("type")
    t.add_argument("text")

    pr = sub.add_parser("press")
    pr.add_argument("key", help="e.g. enter, esc, space, f5, tab")

    hk = sub.add_parser("hotkey")
    hk.add_argument("keys", nargs="+", help="e.g. ctrl s  |  ctrl shift z")

    args = p.parse_args()

    if args.cmd == "health":
        return _print_json(*_request("GET", "/health"))
    if args.cmd == "size":
        return _print_json(*_request("GET", "/screen-size"))
    if args.cmd == "stop":
        return _print_json(*_request("POST", "/stop", {}))
    if args.cmd == "screenshot":
        fmt = "jpg" if args.outfile.lower().endswith((".jpg", ".jpeg")) else "png"
        status, payload = _request(
            "GET", f"/screenshot?format={fmt}&scale={args.scale}")
        if status >= 400:
            return _print_json(status, payload)
        with open(args.outfile, "wb") as fh:
            fh.write(payload)
        print(f"saved {args.outfile} ({len(payload)} bytes)")
        return 0
    if args.cmd in ("click", "double-click", "right-click", "move"):
        action = {"click": "click", "double-click": "double_click",
                  "right-click": "right_click", "move": "move"}[args.cmd]
        return _print_json(*_request("POST", "/mouse",
                                     {"action": action, "x": args.x, "y": args.y}))
    if args.cmd == "drag":
        return _print_json(*_request("POST", "/mouse",
                                     {"action": "drag", "from_x": args.from_x,
                                      "from_y": args.from_y,
                                      "x": args.to_x, "y": args.to_y}))
    if args.cmd == "scroll":
        return _print_json(*_request("POST", "/mouse",
                                     {"action": "scroll", "amount": args.amount}))
    if args.cmd == "type":
        return _print_json(*_request("POST", "/keyboard",
                                     {"action": "type", "text": args.text}))
    if args.cmd == "press":
        return _print_json(*_request("POST", "/keyboard",
                                     {"action": "press", "key": args.key}))
    if args.cmd == "hotkey":
        return _print_json(*_request("POST", "/keyboard",
                                     {"action": "hotkey", "keys": args.keys}))
    return 2


if __name__ == "__main__":
    sys.exit(main())
