#!/usr/bin/env bash
# Muse Desktop Connector - setup + start (Linux)
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 not found. Install it first, e.g.: sudo apt install python3 python3-venv python3-tk"
  exit 1
fi

# PyAutoGUI on Linux needs an X11 session (Wayland blocks global mouse/keyboard
# control and screenshots for other apps). Warn, but still try.
if [ "${XDG_SESSION_TYPE:-}" = "wayland" ]; then
  echo "[WARNING] Wayland session detected. Mouse/keyboard control and screenshots"
  echo "          may not work. Log in with an X11/Xorg session for full control."
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "First-time setup, 1-2 minutes..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi

echo "Starting agent. Stop it with the STOP button or by closing the window."
exec .venv/bin/python agent.py
