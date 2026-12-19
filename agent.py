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
import socket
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
    "chat_in": [],    # messages typed in Screen Mate chat, for Muse
    "chat_out": [],   # Muse replies, shown in Screen Mate chat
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
            elif path == "/chat":
                if not self._guard():
                    return
                with _lock:
                    msgs = _state["chat_in"][:]
                    _state["chat_in"].clear()
                self._send_json(200, {"messages": msgs})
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
            elif path == "/chat/reply":
                text = str(body.get("text", "")).strip()
                if text:
                    with _lock:
                        _state["chat_out"].append(text)
                self._send_json(200, {"ok": True})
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


def detect_host_ip() -> str:
    """Best IP for Muse to reach this PC: Tailscale (100.64.0.0/10) first,
    then LAN IP, then 127.0.0.1."""
    candidates = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in candidates:
                candidates.append(ip)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("8.8.8.8", 80))
        candidates.append(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    for ip in candidates:  # Tailscale range 100.64.x.x - 100.127.x.x
        parts = ip.split(".")
        if len(parts) == 4 and parts[0] == "100" and 64 <= int(parts[1]) <= 127:
            return ip
    for ip in candidates:
        if not ip.startswith("127."):
            return ip
    return "127.0.0.1"


def qr_payload(port: int) -> str:
    """Connection details Muse reads from the QR photo the user sends."""
    return json.dumps({
        "app": "muse-desktop-connector",
        "v": 1,
        "host": detect_host_ip(),
        "port": port,
        "token": _state["token"],
    })


def make_qr_png(port: int, scale: int = 8) -> bytes:
    import segno  # pure-python QR generator, in requirements.txt
    buf = io.BytesIO()
    segno.make(qr_payload(port), error="m").save(buf, kind="png", scale=scale, border=2)
    return buf.getvalue()


# --------------------------------------------------------------------------
# GUI (Tkinter, ships with Python on Windows)
# --------------------------------------------------------------------------

def run_gui(cfg: dict) -> None:
    import tkinter as tk
    from tkinter import messagebox

    _state["token"] = cfg["token"]
    root = tk.Tk()
    root.title("Muse Desktop Connector")
    root.geometry("480x600")
    root.resizable(False, False)

    status = tk.StringVar(value="Stopped. Press START when you want to give Muse AI access to this PC.")
    lan_var = tk.BooleanVar(value=False)
    port_var = tk.StringVar(value=str(cfg.get("port", DEFAULT_PORT)))

    tk.Label(root, text="Muse Desktop Connector", font=("Segoe UI", 16, "bold")).pack(pady=(14, 2))
    tk.Label(root, text="While running, Muse AI can see your screen and use\n"
                        "your mouse/keyboard (Blender / After Effects / Maya / Unreal).",
             font=("Segoe UI", 10)).pack(pady=4)
    tk.Label(root, textvariable=status, font=("Segoe UI", 10), fg="#0a6c03",
             wraplength=420).pack(pady=8)

    row = tk.Frame(root)
    row.pack(pady=4)
    tk.Label(row, text="Port:").pack(side="left")
    tk.Entry(row, textvariable=port_var, width=8).pack(side="left", padx=6)
    tk.Checkbutton(row, text="LAN access (home network / Tailscale)", variable=lan_var).pack(side="left")

    tk.Label(root, text="Token (give this to Muse AI only, nobody else):",
             font=("Segoe UI", 9)).pack(pady=(12, 0))
    token_box = tk.Entry(root, width=46, justify="center")
    token_box.insert(0, cfg["token"])
    token_box.configure(state="readonly")
    token_box.pack(pady=4)

    def copy_token():
        root.clipboard_clear()
        root.clipboard_append(cfg["token"])
        status.set("Token copied. Send it to Muse AI.")

    def show_qr():
        # One click: start the agent (LAN/Tailscale on) and show the QR,
        # so the photo the user sends Muse connects right away.
        if _state["server"] is None:
            lan_var.set(True)
            start()
            if _state["server"] is None:
                return  # start() already showed the error
        try:
            port = int(port_var.get())
        except ValueError:
            port = DEFAULT_PORT
        try:
            png = make_qr_png(port)
        except ImportError:
            messagebox.showerror("QR not available",
                                 "segno package missing. Run the installer again.")
            return
        win = tk.Toplevel(root)
        win.title("Connect QR — photo bhejo Muse ko")
        win.resizable(False, False)
        tk.Label(win, text="Take a photo of this QR with your phone\n"
                           "and send it to Muse on WhatsApp.\n"
                           "Muse will connect automatically.",
                 font=("Segoe UI", 11, "bold")).pack(pady=10)
        img = tk.PhotoImage(data=png)
        label = tk.Label(win, image=img)
        label.image = img  # keep reference
        label.pack(padx=16)
        tk.Label(win, text=f"{detect_host_ip()}:{port}  —  send only in your private Muse chat,\n"
                           "never in a group. Anyone with this QR can control the PC.",
                 font=("Segoe UI", 9), fg="#b00000").pack(pady=8)

        def save_qr():
            path = APP_DIR / "connect-qr.png"
            path.write_bytes(png)
            status.set(f"QR saved: {path} — send this file to Muse on WhatsApp.")
            win.destroy()

        tk.Button(win, text="Save QR image file", command=save_qr).pack(pady=(0, 12))


    def copy_connection_text():
        # Alternative to QR: one line the user pastes into Muse's WhatsApp chat.
        if _state["server"] is None:
            lan_var.set(True)
            start()
            if _state["server"] is None:
                return
        try:
            port = int(port_var.get())
        except ValueError:
            port = DEFAULT_PORT
        text = (f"Connect my PC: http://{detect_host_ip()}:{port} "
                f"token={_state['token']}")
        root.clipboard_clear()
        root.clipboard_append(text)
        status.set("Copied. Paste it in Muse WhatsApp chat — on this PC use "
                   "web.whatsapp.com (scan once with your phone), or use the QR photo instead.")


    def start():
        if _state["server"] is not None:
            status.set("Already running.")
            return
        try:
            port = int(port_var.get())
        except ValueError:
            messagebox.showerror("Invalid port", "Port must be a number, e.g. 8765")
            return
        bind = "0.0.0.0" if lan_var.get() else "127.0.0.1"
        try:
            start_server(bind, port)
        except OSError as exc:
            messagebox.showerror("Could not start", str(exc))
            return
        where = "LAN + this PC" if lan_var.get() else "this PC only (turn LAN on for Tailscale)"
        status.set(f"RUNNING — http://{bind}:{port}  ({where})\n"
                   "Press the big STOP button below to stop.")

    def stop():
        stop_server()
        status.set("STOPPED. Muse AI can no longer see the screen or use mouse/keyboard.")

    btns = tk.Frame(root)
    btns.pack(pady=10)
    tk.Button(btns, text="▶  START", font=("Segoe UI", 12, "bold"),
              bg="#1a9e2c", fg="white", width=14, command=start).pack(side="left", padx=6)
    tk.Button(btns, text="Copy token", width=16, command=copy_token).pack(side="left", padx=6)
    tk.Button(root, text="Connect with QR",
              font=("Segoe UI", 14, "bold"), bg="#0b5cad", fg="white",
              width=42, height=2, command=show_qr).pack(pady=(2, 2))
    tk.Label(root, text="Click, take a photo of the QR, send it to Muse on WhatsApp.",
             font=("Segoe UI", 9), fg="#555555").pack(pady=(0, 4))
    tk.Button(root, text="Alternative: Copy connection text for WhatsApp",
              width=42, command=copy_connection_text).pack(pady=(0, 6))

    # Screen Mate: little animated Muse at the bottom of the desktop
    mate = {"obj": None}
    def toggle_mate():
        try:
            if mate["obj"] is None or not mate["obj"].win.winfo_exists():
                from screen_mate import ScreenMate
                def _send_chat(text):
                    with _lock:
                        _state["chat_in"].append(text)
                    audit(f"screen-mate chat from user: {text[:120]}")
                def _poll_replies():
                    with _lock:
                        out = _state["chat_out"][:]
                        _state["chat_out"].clear()
                    return out
                mate["obj"] = ScreenMate(root, status_fn=lambda: (
                    "Connected 💜" if _state["server"] is not None else "Press START ▶"),
                    on_send=_send_chat, poll_replies=_poll_replies)
                status.set("Screen Mate ON — drag her anywhere, double-click to hide, right-click for menu.")
            else:
                mate["obj"].toggle()
        except Exception as exc:
            messagebox.showerror("Screen Mate", str(exc))
    tk.Button(root, text="💜 Screen Mate ON / OFF", width=42,
              command=toggle_mate).pack(pady=(0, 6))
    root.after(600, toggle_mate)  # mate appears by default

    tk.Button(root, text="STOP — DISCONNECT EVERYTHING", font=("Segoe UI", 15, "bold"),
              bg="#d40000", fg="white", width=30, height=2, command=stop).pack(pady=12)
    tk.Label(root, text="Emergency: move the mouse to the top-left corner,\n"
                        "or close this window — the agent stops instantly.",
             font=("Segoe UI", 9), fg="#555555").pack()

    def on_close():
        stop_server()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse Desktop Connector agent")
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
