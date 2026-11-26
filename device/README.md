# Raspberry Pi deployment

Hardware (Nov 25, owner-reported): Raspberry Pi 5 (2 GB), Eyoyo 7-inch 1024×600 touchscreen, Arducam IMX708 camera. The camera captures JPEG images on the Pi. **Status: the steps below have been rehearsed on a Mac (same single-process setup, full browser walkthrough passing) but not yet run on the Pi.** Record what actually happens on the device in `docs/journal/week-3.md`.

## How it runs (ADR-031)
```
systemd user service → uvicorn (1 worker, 127.0.0.1:8000)
                         ├─ /api/*  FastAPI
                         └─ /*      built frontend (SKH_STATIC_DIR=frontend/dist)
labwc autostart → device/kiosk.sh → Chromium --kiosk http://127.0.0.1:8000/?mode=kiosk
```
Nothing listens beyond localhost. Demo data (My Kitchen, groceries) is stored in the kiosk browser's local storage and persists across reboots on this Pi; it is still labelled as browser demo data.

## One-time setup on the Pi
Assumes the repository is cloned to `~/smart-kitchen-hub`. Check your OS release first: `cat /etc/os-release` (current Raspberry Pi docs describe Trixie; earlier images are Bookworm — both use the labwc desktop).

1. **Code and backend**
   ```sh
   cd ~ && git clone https://github.com/hsheik20/smart-kitchen-hub.git
   cd ~/smart-kitchen-hub/backend
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python -m pytest -q          # should pass on the Pi too
   ```
2. **Frontend build** — build on the Mac and copy it over (no Node needed on the Pi). On the Mac:
   ```sh
   cd frontend && npm ci && npm run build
   rsync -a --delete dist/ <pi-user>@<pi-hostname>.local:~/smart-kitchen-hub/frontend/dist/
   ```
   This needs SSH enabled on the Pi (Raspberry Pi Configuration → Interfaces). Alternatively, copy `frontend/dist` with a USB stick. Leave `VITE_API_BASE_URL` unset so the app calls `/api` on the same origin.
3. **Backend service**
   ```sh
   mkdir -p ~/.config/systemd/user
   cp ~/smart-kitchen-hub/device/skh-backend.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now skh-backend
   sudo loginctl enable-linger "$USER"     # start the service at boot
   curl http://127.0.0.1:8000/api/health   # → {"status":"ok",...}
   ```
4. **Kiosk at login** — add this line to `~/.config/labwc/autostart` (create the file if needed):
   ```sh
   ~/smart-kitchen-hub/device/kiosk.sh &
   ```
5. **Desktop settings** (from the Raspberry Pi configuration docs): turn on desktop auto-login (`sudo raspi-config` → System Options → Auto Login, or Control Centre → System) and turn off screen blanking (`sudo raspi-config` → Display Options → Screen Blanking, or Control Centre → Display). Reboot.

To leave the kiosk, press Alt+F4 (with a keyboard attached) or sign in over SSH and run `pkill chromium`.

## Updating
```sh
cd ~/smart-kitchen-hub && git pull
backend/.venv/bin/pip install -r backend/requirements.txt
systemctl --user restart skh-backend
```
Then rebuild and copy `frontend/dist` from the Mac (step 2) and reload the kiosk (reboot, or `pkill chromium` then run `~/smart-kitchen-hub/device/kiosk.sh &`).

## Checklist for the first run on the Pi (M3.1 evidence)
- [ ] `cat /etc/os-release` and `python3 --version` recorded
- [ ] Backend tests pass on the Pi; `systemctl --user status skh-backend` is active; health returns ok
- [ ] After reboot, the kiosk opens on its own with no keyboard
- [ ] Touch works across the whole screen (taps land where touched); note if a mouse cursor is visible
- [ ] Full journey by touch: Home → simulated scan → My Kitchen → Find recipes → recipe → guided cooking → review deduction → undo → grocery list
- [ ] Memory with the kiosk open: `free -h`
- [ ] **1024×600 issue list:** for every screen, note clipped text, controls you can't reach, or things too small to tap
- [ ] Photo or short video of the running device

## Troubleshooting
- Kiosk shows a connection error: `journalctl --user -u skh-backend -n 50`; check `frontend/dist/index.html` exists (the service refuses to start without it when `SKH_STATIC_DIR` is set).
- Chromium not found: the script tries `chromium`, then `chromium-browser`.
- The extra Chromium switches in `kiosk.sh` (`--disable-pinch`, `--overscroll-history-navigation=0`, `--password-store=basic`) are not from Raspberry Pi docs; remove them if they cause problems.

## Camera (SKH-07, planned — ADR-032)
Camera capture is being built next: the backend will run `rpicam-still` to capture a photo into memory and pass it through the `POST /api/scans` validation. Nothing in `backend/` imports Pi-only packages; on a Mac the camera endpoint reports "not available" and photo upload is offered instead. Until then, scanning in the app remains simulated.

Official docs: [camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html) · [configuration](https://www.raspberrypi.com/documentation/computers/configuration.html) · [kiosk tutorial](https://www.raspberrypi.com/tutorials/how-to-use-a-raspberry-pi-in-kiosk-mode/)
