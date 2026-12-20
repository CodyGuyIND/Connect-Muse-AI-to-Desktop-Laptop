# Muse Desktop Connector

## ▶ Watch the tutorial



https://github.com/user-attachments/assets/38fbfd14-c9ea-4bf1-9089-2551106d6aa0



Connect your Muse AI assistant to your Windows desktop or laptop, so it can
see your screen and use your mouse and keyboard to work in apps like
Blender, After Effects, Maya, Unreal Engine, and more — while you watch,
with a big STOP button always in your hand.

**You stay in control.** Agent closed = access closed. Every action is
written to an audit log on your PC.

## How it works

```
Your Muse AI  --(Tailscale private VPN + token)-->  agent.py on your PC
                                                        |
                                              screenshot / mouse / keyboard
```

- `agent.py` runs on your Windows PC with a small window: START, STOP,
  and your private token.
- `client.py` is the command-line client your AI assistant uses.
- Access is protected by a random token generated on first run.
- The agent listens only on `127.0.0.1` by default. For remote access,
  use [Tailscale](https://tailscale.com/download) (free private VPN) and
  tick "LAN access" in the agent window. **Never port-forward this agent
  to the public internet.**

## Setup (Windows, ~5 minutes)

1. Install Python 3 from https://www.python.org/downloads/
   (tick **"Add python.exe to PATH"**).
2. Download this repo as ZIP and unzip it, e.g. `Desktop\muse-desktop-connector`.
3. Double-click **`install-and-start.bat`** — first run sets itself up.
4. Click **START** in the agent window.
5. Install Tailscale on the PC, sign in, tick **LAN access**, restart the agent.
6. Give your Muse AI the PC's Tailscale IP (`100.x.x.x`) and the token
   shown in the agent window. Never share the token with anyone else —
   whoever has it can control the PC.

Next time: double-click the `.bat`, click START. That's it.

## Control it from WhatsApp

You don't need to sit at the PC. Once the agent is running:

1. In the agent window, press START, then **"Connect with QR"** (one click — it also starts the agent).
2. **Take a photo of the QR on your laptop/PC screen with your phone**
   (or use "Save QR image file").
3. Send that QR photo to your **Muse AI chat on WhatsApp**.
   Muse reads the QR (IP + port + token) and **connects automatically** —
   no typing anything.
3. Just tell Muse what to do, like:
   *"PC par Blender kholo aur screen dikhao"* or
   *"Open my project and render the first frame."*
4. Muse connects to the agent, sees the screen, and works with mouse
   and keyboard — you watch progress and screenshots right in WhatsApp.
5. Done? Press **STOP** on the PC, or tell Muse to stop.

### Alternative ways to connect (no QR)

1. **Copy connection text** — press "Alternative: Copy connection text
   for WhatsApp" in the agent window, then paste the one line into your
   Muse WhatsApp chat. Copy happens on the PC, so paste needs WhatsApp
   on the PC too: open **web.whatsapp.com** in the PC browser and scan
   the QR once with your phone (WhatsApp > Linked devices). After that,
   paste works. No WhatsApp on PC? Use the **QR photo** way above —
   that needs only your phone.
2. **Manual** — send Muse your Tailscale IP + the token shown in the
   agent window, typed yourself.

> ⚠️ Send the token **only in your private Muse chat** — never in a
> group, never to any other person. Whoever has the token + IP can
> control the PC while the agent runs.

## Setup (Linux)

The agent code is cross-platform (Python + PyAutoGUI + Tkinter).

1. Install Python 3 with Tkinter, e.g. on Ubuntu/Debian:
   `sudo apt install python3 python3-venv python3-tk`
2. Download this repo as ZIP and unzip it.
3. Run `./install-and-start.sh`, then click **START**.
4. Same Tailscale + token steps as Windows.

**Wayland note:** PyAutoGUI needs an **X11/Xorg session** on Linux.
On Wayland, global mouse/keyboard control and screenshots of other apps
are blocked by the compositor, so log in with an X11 session for full
control. The setup script warns you if it detects Wayland.

## Stop anytime

- Click the big red **STOP** button, or
- close the agent window, or
- move the mouse to the **top-left corner** of the screen (emergency stop).

## Client usage

```bash
export PC_AGENT_URL=http://100.x.x.x:8765   # PC's Tailscale IP
export PC_AGENT_TOKEN=<token from agent window>

python client.py health
python client.py screenshot screen.png
python client.py size
python client.py click 640 360
python client.py drag 100 100 500 400
python client.py type "Hello"
python client.py hotkey ctrl s
python client.py stop
```

## API

All control endpoints need header `X-Agent-Token: <token>`.

- `GET  /health` — is the agent running (no token needed)
- `GET  /screenshot?format=png|jpg&scale=0.5&quality=80`
- `GET  /screen-size`
- `POST /mouse` — `{"action":"click|double_click|right_click|move|drag|scroll|position","x":..,"y":..}`
- `POST /keyboard` — `{"action":"type","text":".."}` / `{"action":"press","key":"enter"}` / `{"action":"hotkey","keys":["ctrl","s"]}`
- `POST /stop` — stop the agent

## Safety

- Don't open banking/password screens while the agent runs — screenshots
  show whatever is on screen.
- If the token leaks, delete `config.json` and restart the agent to get a
  fresh token.
- Every action is recorded in `agent-audit.log`.

## Supported platforms

| Platform | Status | Notes |
|---|---|---|
| Windows 10/11 | ✅ Full | Double-click `install-and-start.bat` |
| Linux (X11/Xorg) | ✅ Full | Run `./install-and-start.sh`, needs `python3-tk` |
| Linux (Wayland) | ⚠️ Limited | Compositor blocks global mouse/keyboard + screenshots; use an X11 session |
| macOS | ⚠️ Untested | Code is cross-platform; macOS will ask for Accessibility + Screen Recording permission for the terminal/Python |

## Support

If this tool helps you, consider sponsoring the project on GitHub.

> Maintainer note: donations work through
> [GitHub Sponsors](https://github.com/sponsors) — set up a Sponsors
> profile (India is a supported region, payout via Stripe to an Indian
> bank account), and the Sponsor button appears on this repo through
> `.github/FUNDING.yml`. Donations usually come only after people
> actually use the tool, so share the repo where Muse AI users hang out.

## License

MIT
