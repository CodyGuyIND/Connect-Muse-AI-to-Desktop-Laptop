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
  python client.py decode-qr qr-photo.jpg   # QR photo user sent on WhatsApp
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


def decode_qr(image_path: str) -> dict:
    """Read the Connect QR from a photo the user sent (e.g. on WhatsApp).
    Returns {host, port, token}. Needs opencv-python-headless on Muse's side;
    if unavailable, Muse can read the QR image with its own vision instead."""
    import cv2
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"cannot read image: {image_path}")
    data, _points, _ = cv2.QRCodeDetector().detectAndDecode(img)
    if not data:
        # try harder: grayscale + upscale
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        big = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        data, _points, _ = cv2.QRCodeDetector().detectAndDecode(big)
    if not data:
        raise ValueError("no QR code found in image — ask for a clearer, straight photo")
    info = json.loads(data)
    if info.get("app") != "muse-desktop-connector":
        raise ValueError("QR is not a Muse Desktop Connector QR")
    return info


def main() -> int:
    p = argparse.ArgumentParser(description="Muse AI PC Agent client")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health")
    dq = sub.add_parser("decode-qr")
    dq.add_argument("image")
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

    if args.cmd == "decode-qr":
        try:
            info = decode_qr(args.image)
        except Exception as exc:
            print(f"error: {exc}")
            return 1
        print(json.dumps(info, indent=2))
        print(f"export PC_AGENT_URL=http://{info['host']}:{info['port']}")
        print("export PC_AGENT_TOKEN=<token above>")
        return 0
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
