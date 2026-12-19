#!/usr/bin/env python3
"""
Muse AI PC Agent (Windows)
========================
Runs on the user's own Windows PC and lets the assistant (Muse AI) see the
desktop (screenshot) and control mouse/keyboard over HTTP, e.g. to work
in After Effects / Maya / Lumion.

Safety design:
- Token authentication on every control endpoint (X-Agent-Token header).
- Binds to 127.0.0.1 (this PC only) by default. LAN access is opt-in.
- Big red STOP button in the window: instantly disables all control
  and stops the server. Closing the window also stops everything.
- PyAutoGUI failsafe: slam the mouse into the top-left corner to abort.
- Every action is written to agent-audit.log next to this file.
- Recommended remote access: Tailscale (private VPN). NEVER port-forward
  this agent to the public internet.

Run:  python agent.py            (GUI)
      python agent.py --headless (no GUI, for testing only)
"""

import argparse
import hmac
import io
import json
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
LOG_PATH = APP_DIR / "agent-audit.log"
DEFAULT_PORT = 8765

_state = {
    "enabled": True,          # master switch flipped by STOP button
    "server": None,
    "token": None,
    "started_at": None,
}
_lock = threading.Lock()


# --------------------------------------------------------------------------
# config / token / logging
# --------------------------------------------------------------------------

def load_or_create_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if cfg.get("token"):
                return cfg
        except Exception:
            pass
    cfg = {"token": secrets.token_urlsafe(24), "port": DEFAULT_PORT}
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def audit(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    try:
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


# --------------------------------------------------------------------------
# desktop control (lazy import so --help / syntax checks work anywhere)
# --------------------------------------------------------------------------

def _pyautogui():
    import pyautogui  # installed via requirements.txt on Windows
    pyautogui.FAILSAFE = True   # mouse to top-left corner = emergency abort
    pyautogui.PAUSE = 0.05
    return pyautogui


def take_screenshot(fmt: str = "png", scale: float = 1.0, quality: int = 80) -> tuple[bytes, str]:
    pg = _pyautogui()
    img = pg.screenshot()
    if scale and scale != 1.0:
        w, h = img.size
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
    buf = io.BytesIO()
    if fmt == "jpg":
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        return buf.getvalue(), "image/jpeg"
    img.save(buf, format="PNG")
    return buf.getvalue(), "image/png"


def do_mouse(body: dict) -> dict:
    pg = _pyautogui()
    action = str(body.get("action", "")).lower()
    x, y = body.get("x"), body.get("y")
    duration = float(body.get("duration", 0.25))
    if action == "move":
        pg.moveTo(x, y, duration=duration)
    elif action == "click":
        pg.click(x=x, y=y, button=str(body.get("button", "left")))
    elif action == "double_click":
        pg.doubleClick(x=x, y=y)
    elif action == "right_click":
        pg.rightClick(x=x, y=y)
    elif action == "drag":
        pg.moveTo(body.get("from_x"), body.get("from_y"), duration=duration)
        pg.dragTo(x, y, duration=float(body.get("drag_duration", 0.6)),
                  button=str(body.get("button", "left")))
    elif action == "scroll":
        if x is not None and y is not None:
            pg.moveTo(x, y, duration=duration)
        pg.scroll(int(body.get("amount", -5)))
    elif action == "position":
        pos = pg.position()
        return {"x": pos.x, "y": pos.y}
    else:
        raise ValueError(f"unknown mouse action: {action!r}")
    pos = pg.position()
    return {"x": pos.x, "y": pos.y}


def do_keyboard(body: dict) -> dict:
    pg = _pyautogui()
    action = str(body.get("action", "")).lower()
    if action == "type":
        pg.typewrite(str(body.get("text", "")), interval=float(body.get("interval", 0.01)))
    elif action == "press":
        pg.press(str(body.get("key", "")))
    elif action == "hotkey":
        keys = [str(k) for k in body.get("keys", [])]
        if not keys:
            raise ValueError("hotkey needs a non-empty 'keys' list")
        pg.hotkey(*keys)
    else:
        raise ValueError(f"unknown keyboard action: {action!r}")
    return {"ok": True}


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "Muse AIPCAgent/1.0"

    def log_message(self, fmt, *args):  # keep console clean; audit() logs actions
        pass

    # -- helpers -----------------------------------------------------------
    def _send_json(self, code: int, obj: dict) -> None:
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self) -> bool:
        given = self.headers.get("X-Agent-Token", "")
        return bool(_state["token"]) and hmac.compare_digest(given, _state["token"])

    def _guard(self) -> bool:
        """True if the request may proceed."""
        if not self._authed():
            self._send_json(401, {"error": "bad or missing X-Agent-Token"})
            return False
        if not _state["enabled"]:
            self._send_json(403, {"error": "agent stopped by user (STOP button)"})
            return False
        return True

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    # -- routes ------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)
        try:
            if path == "/health":
                self._send_json(200, {"ok": True, "enabled": _state["enabled"],
                                      "started_at": _state["started_at"]})
            elif path == "/screenshot":
                if not self._guard():
                    return
                fmt = (qs.get("format", ["png"])[0]).lower()
                scale = float(qs.get("scale", ["1.0"])[0])
                quality = int(qs.get("quality", ["80"])[0])
                data, ctype = take_screenshot(fmt, scale, quality)
                audit(f"screenshot format={fmt} scale={scale} bytes={len(data)}")
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif path == "/screen-size":
                if not self._guard():
                    return
                size = _pyautogui().size()
                self._send_json(200, {"width": size.width, "height": size.height})
            else:
                self._send_json(404, {"error": f"no such route: {path}"})
        except Exception as exc:  # never crash the server on one bad request
            audit(f"GET {path} ERROR {exc!r}")
            self._send_json(500, {"error": str(exc)})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/stop":
                if not self._authed():
                    self._send_json(401, {"error": "bad or missing X-Agent-Token"})
                    return
                audit("STOP requested via API")
                self._send_json(200, {"ok": True, "stopping": True})
                threading.Thread(target=stop_server, daemon=True).start()
                return
            if not self._guard():
                return
            body = self._read_json()
            if path == "/mouse":
                result = do_mouse(body)
                audit(f"mouse {body} -> {result}")
                self._send_json(200, {"ok": True, **result})
            elif path == "/keyboard":
                result = do_keyboard(body)
                safe = {k: v for k, v in body.items() if k != "text"}
                if "text" in body:
                    safe["text_len"] = len(str(body["text"]))
                audit(f"keyboard {safe}")
                self._send_json(200, result)
            else:
                self._send_json(404, {"error": f"no such route: {path}"})
        except Exception as exc:
            audit(f"POST {path} ERROR {exc!r}")
            self._send_json(500, {"error": str(exc)})


def start_server(bind: str, port: int) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((bind, port), Handler)
    with _lock:
        _state["server"] = server
        _state["enabled"] = True
        _state["started_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    audit(f"server started on http://{bind}:{port}")
    return server


def stop_server() -> None:
    """Emergency stop: disable control first, then shut the server down."""
    with _lock:
        _state["enabled"] = False
        server, _state["server"] = _state["server"], None
    audit("STOP: control disabled, server shutting down")
    if server is not None:
        server.shutdown()
        server.server_close()


# --------------------------------------------------------------------------
# GUI (Tkinter, ships with Python on Windows)
# --------------------------------------------------------------------------

def run_gui(cfg: dict) -> None:
    import tkinter as tk
    from tkinter import messagebox

    _state["token"] = cfg["token"]
    root = tk.Tk()
    root.title("Muse AI PC Agent")
    root.geometry("460x420")
    root.resizable(False, False)

    status = tk.StringVar(value="Band hai (stopped). Start dabao jab Muse AI ko PC dena ho.")
    lan_var = tk.BooleanVar(value=False)
    port_var = tk.StringVar(value=str(cfg.get("port", DEFAULT_PORT)))

    tk.Label(root, text="Muse AI PC Agent", font=("Segoe UI", 16, "bold")).pack(pady=(14, 2))
    tk.Label(root, text="Ye chalne par Muse AI tumhari screen dekh sakti hai\n"
                        "aur mouse/keyboard chala sakti hai (After Effects / Maya / Lumion).",
             font=("Segoe UI", 10)).pack(pady=4)
    tk.Label(root, textvariable=status, font=("Segoe UI", 10), fg="#0a6c03",
             wraplength=420).pack(pady=8)

    row = tk.Frame(root)
    row.pack(pady=4)
    tk.Label(row, text="Port:").pack(side="left")
    tk.Entry(row, textvariable=port_var, width=8).pack(side="left", padx=6)
    tk.Checkbutton(row, text="LAN access (ghar ke network se)", variable=lan_var).pack(side="left")

    tk.Label(root, text="Token (Muse AI ko ye bhejna hai, kisi aur ko nahi):",
             font=("Segoe UI", 9)).pack(pady=(12, 0))
    token_box = tk.Entry(root, width=46, justify="center")
    token_box.insert(0, cfg["token"])
    token_box.configure(state="readonly")
    token_box.pack(pady=4)

    def copy_token():
        root.clipboard_clear()
        root.clipboard_append(cfg["token"])
        status.set("Token copy ho gaya. Muse AI ko WhatsApp par bhej do.")

    def start():
        if _state["server"] is not None:
            status.set("Pehle se chal raha hai.")
            return
        try:
            port = int(port_var.get())
        except ValueError:
            messagebox.showerror("Port galat hai", "Port me sirf number likho, jaise 8765")
            return
        bind = "0.0.0.0" if lan_var.get() else "127.0.0.1"
        try:
            start_server(bind, port)
        except OSError as exc:
            messagebox.showerror("Start nahi hua", str(exc))
            return
        where = "LAN + is PC" if lan_var.get() else "sirf is PC (Tailscale ke liye LAN on karo)"
        status.set(f"CHAL RAHA HAI — http://{bind}:{port}  ({where})\n"
                   "Band karne ke liye neeche bada STOP dabao.")

    def stop():
        stop_server()
        status.set("BAND ho gaya. Muse AI ab screen nahi dekh sakti, mouse/keyboard bhi band.")

    btns = tk.Frame(root)
    btns.pack(pady=10)
    tk.Button(btns, text="▶  START", font=("Segoe UI", 12, "bold"),
              bg="#1a9e2c", fg="white", width=14, command=start).pack(side="left", padx=6)
    tk.Button(btns, text="Token copy karo", width=16, command=copy_token).pack(side="left", padx=6)

    tk.Button(root, text="⛔  STOP — SAB BAND KARO", font=("Segoe UI", 15, "bold"),
              bg="#d40000", fg="white", width=30, height=2, command=stop).pack(pady=12)
    tk.Label(root, text="Emergency: mouse ko screen ke top-left corner me le jao,\n"
                        "ya ye window band kar do — agent turant ruk jayega.",
             font=("Segoe UI", 9), fg="#555555").pack()

    def on_close():
        stop_server()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse AI PC Agent (Windows)")
    parser.add_argument("--headless", action="store_true",
                        help="no GUI (testing only; stop with Ctrl+C)")
    parser.add_argument("--bind", default="127.0.0.1",
                        help="bind address (default 127.0.0.1; use 0.0.0.0 for LAN/Tailscale)")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    cfg = load_or_create_config()
    _state["token"] = os.environ.get("PC_AGENT_TOKEN") or cfg["token"]
    port = args.port or int(cfg.get("port", DEFAULT_PORT))

    if args.headless:
        start_server(args.bind, port)
        print(f"Headless agent on http://{args.bind}:{port}  (Ctrl+C to stop)")
        print(f"Token: {_state['token']}")
        try:
            while _state["server"] is not None:
                time.sleep(0.5)
        except KeyboardInterrupt:
            stop_server()
        return 0

    run_gui(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
