# Raspberry Pi deployment

Hardware: Raspberry Pi 5 (2 GB) on Raspberry Pi OS Trixie (Debian 13, labwc desktop, Python 3.13.5), Eyoyo 7-inch 1024×600 touchscreen (HDMI video, USB touch), Arducam IMX708 camera.

**Status (Nov 29, 2026): running on the Pi since Nov 25.** The steps below were carried out on the device (results in `docs/journal/week-3.md`). The app starts at login as a maximized window, works by touch with swipe scrolling and the on-screen keyboard, and survived reboots on Nov 25 and Nov 29. The camera's **Take photo** works; ingredient recognition is still **simulated**.

## How it runs (ADR-031)
```
systemd user service → uvicorn (1 worker, 127.0.0.1:8000)
                         ├─ /api/*  FastAPI
                         └─ /*      built frontend (SKH_STATIC_DIR=frontend/dist)
labwc autostart → device/kiosk.sh → Chromium --app=http://127.0.0.1:8000/?mode=kiosk (maximized, ADR-033)
```
Nothing listens beyond localhost. Demo data (My Kitchen, groceries) is stored in the kiosk browser's local storage and persists across reboots on this Pi; it is still labelled as browser demo data.

## One-time setup on the Pi
The code lives in `~/smart-kitchen-hub`. Check your OS release first: `cat /etc/os-release` (this Pi runs Trixie; earlier images are Bookworm — both use the labwc desktop).

1. **Code and backend** — copy the code from the Mac with rsync (how this Pi was set up), excluding `.git/`, `.venv/`, `node_modules/`, caches, `.env*`, logs, databases, `uploads/` and `.claude/`; or, once the code is on GitHub, `cd ~ && git clone https://github.com/hsheik20/smart-kitchen-hub.git`. Then:
   ```sh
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
   # optional: sudo loginctl enable-linger "$USER" — not needed when desktop auto-login is on (step 5), as on this Pi
   curl http://127.0.0.1:8000/api/health   # → {"status":"ok",...}
   ```
4. **Kiosk at login** — add this line to `~/.config/labwc/autostart` (create the file if needed):
   ```sh
   ~/smart-kitchen-hub/device/kiosk.sh &
   ```
5. **Desktop settings** (from the Raspberry Pi configuration docs): turn on desktop auto-login (`sudo raspi-config` → System Options → Auto Login, or Control Centre → System) and turn off screen blanking (`sudo raspi-config` → Display Options → Screen Blanking, or Control Centre → Display). Reboot.
6. **Touch scrolling and on-screen keyboard** (found on the device, Nov 25; ADR-033). Back up `~/.config/labwc/rc.xml` first.
   - Raspberry Pi OS's `autotouch` helper writes a `<touch … mouseEmulation="yes"/>` line to that file. With emulation on, a finger swipe arrives as a mouse drag (no scrolling) and squeekboard never opens. Change it to `mouseEmulation="no"`, keeping the attribute: if it's missing, `autotouch` adds the line back.
   - Add a window rule inside `<openbox_config>` so the app window has no title bar:
     ```xml
     <windowRules>
       <windowRule identifier="chrom*" serverDecoration="no"/>
     </windowRules>
     ```
   - Turn on the on-screen keyboard: `sudo raspi-config nonint do_squeekboard S2` (Autodetect), or Control Centre → Display → On-screen keyboard.
   - Why not `--kiosk`: labwc hides the keyboard's layer while any window is full screen, so the keyboard would open behind Chromium. `kiosk.sh` therefore opens a maximized app window; the Raspberry Pi taskbar stays visible (app area 1024×564), and its keyboard button can open squeekboard by hand.

To leave the kiosk, press Alt+F4 (with a keyboard attached), use the taskbar, or sign in over SSH and run `pkill chromium`.

## Backing up the kiosk's saved data (before storage migrations)
The app's demo data (My Kitchen, grocery list, preferences, cooking position, undo record) lives in Chromium's Local Storage on the Pi. It is private: keep backups on the Pi, outside the repository, and never upload them.

Taking a backup:
1. Stop the kiosk browser so its data is written out: `kill $(pgrep -o -x chromium)`. Wait until `pgrep -x chromium` prints nothing.
2. Copy the data folder into a private, dated folder with checksums:
   ```sh
   B=~/skh-backups/<date>-<reason>; mkdir -p "$B"; chmod 700 ~/skh-backups "$B"
   cp -a ~/.config/chromium/Default/"Local Storage" "$B/"; rm -f "$B/Local Storage/leveldb/LOCK"
   (cd "$B" && find "Local Storage" -type f -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
   ```
3. Start the kiosk again: `setsid -f ~/smart-kitchen-hub/device/kiosk.sh >/dev/null 2>&1 </dev/null`.

Restoring: stop the browser (step 1), then move the current folder aside: `mv ~/.config/chromium/Default/"Local Storage" ~/.config/chromium/Default/"Local Storage.before-restore"`. Copy the backup's `Local Storage` back with `cp -a`, then start the kiosk (step 3). Each backup folder has its own `RESTORE.txt`.

The first backup, `~/skh-backups/2026-12-03-pre-m41a`, was taken before storage v3 (M4.1a). Besides the byte-exact copy, it holds a readable `skh-state-v2.json` for checking.

## Updating
Re-run the rsync from the Mac (or `git pull` if the Pi has a clone), then on the Pi:
```sh
backend/.venv/bin/pip install -r backend/requirements.txt   # only if requirements changed (Nov 29: adds anthropic)
backend/.venv/bin/python -m pytest -q
systemctl --user restart skh-backend
```
Rebuild and copy `frontend/dist` from the Mac (step 2) and reload the kiosk (reboot is simplest). Over SSH, stop the browser with `kill $(pgrep -o -x chromium)` (match the process name only; a `pkill -f` pattern can match your own SSH shell). Then relaunch it with `setsid -f ~/smart-kitchen-hub/device/kiosk.sh >/dev/null 2>&1 </dev/null`. Since Dec 3, `kiosk.sh` finds the desktop's Wayland session by itself and starts Chromium as a Wayland app. Before that, a restart from SSH ran Chromium as an X11 app, and tapping a text field no longer opened the on-screen keyboard. If `device/skh-backend.service` changed, copy it to `~/.config/systemd/user/` and run `systemctl --user daemon-reload` first.

## Checklist for the first run on the Pi (M3.1 evidence, status Nov 29)
- [x] OS release and Python recorded: Raspberry Pi OS Trixie (Debian 13), Python 3.13.5
- [x] Backend tests pass on the Pi (183 on Nov 29); `systemctl --user status skh-backend` is active; health returns ok
- [x] After reboot, the kiosk opens on its own with no keyboard (owner, Nov 25; reboots on Nov 25 and Nov 29)
- [x] Touch works across the whole screen; finger swipes scroll every screen, including over the recipe cards and grocery lists (owner retest, Nov 25)
- [x] Tapping a quantity field opens the on-screen keyboard, and the field and Save stay visible above it (owner retest, Nov 25)
- [ ] Full journey by touch: scan, My Kitchen, recipes, guided cooking and grocery confirmed by the owner; **review deduction → Undo not yet confirmed by touch** (covered by the automated walkthrough)
- [x] Memory with the kiosk open: about 0.8 GiB used, 1.2 GiB available (`free -h`, Nov 25)
- [x] 1024×600 issue list: UI-01 (swipe scrolling) and UI-02 (on-screen keyboard) found and fixed; see the Week 3 journal
- [ ] Photo or short video of the running device (owner to add)

## Troubleshooting
- Kiosk shows a connection error: `systemctl --user status skh-backend -n 50` (on this Pi `journalctl --user` finds no journal files); check `frontend/dist/index.html` exists (the service refuses to start without it when `SKH_STATIC_DIR` is set).
- Chromium not found: the script tries `chromium`, then `chromium-browser`.
- The extra Chromium switches in `kiosk.sh` (`--disable-pinch`, `--overscroll-history-navigation=0`, `--password-store=basic`) are not from Raspberry Pi docs; remove them if they cause problems.

## Camera (SKH-07 — ADR-032, ADR-036)
`skh-backend.service` sets `SKH_CAMERA=rpicam`, which turns on **Take photo** on the Scan screen ("From a photo"). The backend runs `rpicam-still` and reads the JPEG from its stdout, so no image file is written; the photo goes through the same checks and the same **simulated** suggestions as an upload, and isn't kept. Check the camera with `curl http://127.0.0.1:8000/api/camera` (expects `"available": true`). Remove the `SKH_CAMERA` line (then `systemctl --user daemon-reload && systemctl --user restart skh-backend`) to turn the camera off; upload keeps working. Nothing in `backend/` imports Pi-only packages. The OS camera setup from Week 2 (`dtoverlay=imx708,cam0` in `/boot/firmware/config.txt`) is used as is.

## Real AI recognition (M4.1 — ADR-037)
This is off until you add a private settings file. Without the file, the Scan screen offers simulated suggestions only, exactly as before. With it, the **From a photo** panel shows a **Recognition: Simulated demo / Real AI (Claude)** switch. Each visit starts on Simulated.

**Turn it on.** Type these on the Pi yourself, so the key never passes through anyone else. It stays out of the repository, the browser and the logs.
```sh
mkdir -p ~/.config/smart-kitchen-hub
install -m 600 /dev/null ~/.config/smart-kitchen-hub/ai.env    # empty file, readable only by you
nano ~/.config/smart-kitchen-hub/ai.env
```
Put two lines in the file, then save:
```
SKH_VISION=claude
ANTHROPIC_API_KEY=<your key from the Claude Console>
```
Then:
```sh
systemctl --user daemon-reload && systemctl --user restart skh-backend
curl http://127.0.0.1:8000/api/scans/recognition     # expects "available": true (doesn't call the API)
```
Optional extra lines: `SKH_VISION_MODEL=` (default `claude-opus-5-5`) and `SKH_VISION_EFFORT=` (default `low`).

**Turn it off:** delete the file, or remove the `SKH_VISION` line, then restart the service. If a key is ever exposed, revoke it in the Claude Console and create a new one. Setting a monthly spend limit in the Console is recommended.

Each real scan sends one photo to Anthropic over the internet. Without internet the app shows "Couldn't reach the AI service", and you can switch back to Simulated. Record test results in [docs/evaluation/ai-recognition-log.md](../docs/evaluation/ai-recognition-log.md).

Official docs: [camera software](https://www.raspberrypi.com/documentation/accessories/camera-software.html) · [configuration](https://www.raspberrypi.com/documentation/computers/configuration.html) · [kiosk tutorial](https://www.raspberrypi.com/tutorials/how-to-use-a-raspberry-pi-in-kiosk-mode/)

## Live recipes from TheMealDB (M4.3 — ADR-041)
Off unless the service sets `SKH_RECIPE_SOURCES=themealdb`. On the Pi this lives in a systemd drop-in, so the main unit (localhost binding, camera, the private `ai.env` line) is not edited:
```
mkdir -p ~/.config/systemd/user/skh-backend.service.d
printf '[Service]\nEnvironment=SKH_RECIPE_SOURCES=themealdb\n' > ~/.config/systemd/user/skh-backend.service.d/recipe-sources.conf
systemctl --user daemon-reload && systemctl --user restart skh-backend
curl -s http://127.0.0.1:8000/api/providers      # TheMealDB should report "ok"
```
**Tiny Plates (M4.3b, ADR-042), Dec 4 — disabled again the same day (ADR-046); the steps below are how to re-enable it:** the same file now also sets `themealdb,tinyplates` and `EnvironmentFile=-%h/.config/smart-kitchen-hub/tinyplates.env`. The key file is private (mode 600) and holds one line, `TINYPLATES_API_KEY=…`. Without it, Tiny Plates reports "off" and everything else works. The previous file is kept as `recipe-sources.conf.bak-20261204`.

To turn it off again, delete `recipe-sources.conf`, then run `daemon-reload` and restart the service. It needs internet. Without internet, the Recipes screen shows "TheMealDB: unavailable right now" and the four sample recipes are still listed. TheMealDB recipes opened before going offline stay readable from the in-memory cache until the service restarts.

Backup taken before this deployment: `~/skh-backups/2026-12-03-pre-m43` (storage v3, restore steps in its `RESTORE.txt`). The M4.1a backup is kept.

Backup taken before the Dec 4 deployment (Tiny Plates, Top 5, QR links): `~/skh-backups/2026-12-04-pre-m43b` (storage v3, restore steps in its `RESTORE.txt`). Earlier backups are kept.

Backup taken before the Dec 4 Gordon deployment (commit `d24ecc8`): `~/skh-backups/2026-12-04-pre-gordon`. It holds the browser data with checksums, plus a snapshot of the code without `.venv` (`code-before.tar.gz`). Restore steps are in its `RESTORE.txt`.

## Gordon, the cooking assistant (ADR-049)
- **Default:** simulated Gordon only, clearly labelled. Timers and the unit converter are real and work offline.
- **To turn on AI Gordon:** the owner adds one line, `SKH_ASSISTANT=on`, to the private `~/.config/smart-kitchen-hub/ai.env` (the same file that holds `ANTHROPIC_API_KEY`), then restarts the service: `systemctl --user restart skh-backend`. The key stays on the Pi and is never sent to the browser.
- **Optional:** `SKH_ASSISTANT_MODEL=` to use another model (default `claude-haiku-5-5`).
- **Check:** `curl -s http://127.0.0.1:8000/api/assistant/status` should report `"real_available": true`. The first real question confirms the model is available to the key; an unavailable model shows a clear error.

## Split-screen cooking, "Cook from the original" (ADR-050)

After a reboot, split screen becomes available as soon as the desktop is running, with no backend restart. The backend looks for the desktop each time split screen is used (ADR-057, Dec 9).
**Status Dec 5:** implemented on the Mac, not yet deployed. The labwc rule below is still the **temporary** experiment from Dec 4: the owner decides whether it stays after the touch check.
- **Window rule** (in `~/.config/labwc/rc.xml`, inside `<windowRules>`): the side window uses the browser profile directory `SKHOriginal`, so its app_id ends in `-SKHOriginal`.
  ```xml
  <windowRule identifier="chrome-*-SKHOriginal" serverDecoration="yes">
    <action name="SnapToEdge" direction="right"/>
    <action name="ToggleAlwaysOnTop"/>
  </windowRule>
  ```
  Check the file before reloading: `python3 -c "import xml.dom.minidom as m; m.parse('$HOME/.config/labwc/rc.xml')"`. Then reload with `kill -HUP $(pgrep -x labwc)`; `labwc --reconfigure` doesn't work over SSH. XML comments must not contain two hyphens in a row.
  Undo: `cp -p ~/.config/labwc/rc.xml.skh-backup-20261204-split ~/.config/labwc/rc.xml && kill -HUP $(pgrep -x labwc)`. Another backup, from before always-on-top was added, is `rc.xml.skh-backup-20261204-split-snap`.
- **Turn on** (owner approval): add `Environment=SKH_SPLIT=on` to `~/.config/systemd/user/skh-backend.service.d/recipe-sources.conf`. Then run `systemctl --user daemon-reload && systemctl --user restart skh-backend`. Check that `curl -s http://127.0.0.1:8000/api/side-window` reports `"enabled": true`.
- **Turn off:** remove that line, then daemon-reload and restart. The recipe page keeps the QR code.
- **Browser data:** the side window has its own profile in `~/.config/skh-original` (mode 700). Cookies from recipe sites stay there, on the Pi. The kiosk's profile is separate.
- **Touch check:**
  1. Open a TheMealDB recipe and tap **Cook with TheMealDB page**. TheMealDB's page for that recipe opens on the right (ADR-053), and the Hub moves to the left half.
  2. Tap and scroll both sides. The site must stay visible.
  3. Type a question to Gordon with the on-screen keyboard.
  4. Close the site with **Close website** (back to the recipe), then reopen it and close it with the **×** on its title bar. The Hub should return to full width both times. **Close and choose another recipe** closes it and opens the recommendations.

## Scan with phone (ADR-052)
**Status Dec 6:** implemented on the Mac, not yet deployed. Test on home Wi-Fi first, then on the showcase hotspot. Don't assume the hotspot works until it has been tested.
- **Turn on** (owner approval): add `Environment=SKH_PHONE_SCAN=on` to `~/.config/systemd/user/skh-backend.service.d/recipe-sources.conf`, then run `systemctl --user daemon-reload && systemctl --user restart skh-backend`.
  - Check: `curl -s http://127.0.0.1:8000/api/phone-scan` should report `"enabled": true`.
  - `ss -ltn | grep 8001` shows the listener.
- **Turn off:** remove the line, then daemon-reload and restart. Port 8001 closes, the button disappears, and everything else is unchanged.
- **What the network can reach:** only `GET /p/<code>` and `POST /p/<code>/photo`. The rest of the API stays on 127.0.0.1:8000. This Pi has no firewall, so the listener's own rules are the protection:
  - private addresses only;
  - single-use 10-minute codes;
  - a limit on wrong guesses.
- **Network:** the phone must be on the same network as the Pi. Venue Wi-Fi often blocks devices from reaching each other.
  - The dependable showcase setup is the Pi joined to the owner's phone hotspot. The QR code uses the Pi's current private address, so it follows the network change.
  - Many Android phones can't open `.local` names, so the QR code uses the address.
- **Privacy:** plain HTTP, so other devices on the same network could see a photo in transit. Use only a trusted home network or your own hotspot. Photos stay in memory and aren't saved, and codes and photos aren't logged.
- **Test on the Pi:**
  1. Open Scan → From a photo → Scan with phone, and scan the code with the phone.
  2. Take a photo, then Send. The phone should say "Done…".
  3. On the Hub, the suggestions appear in the list. Save, then check My Kitchen and the recipe ranking.
  4. Scan the same code again: it should say "already been used".
  5. Make a code and press Cancel: the phone should say "cancelled".

## Recipe library (ADR-054, deployed Dec 9)
- **Setting:** the last line in `~/.config/systemd/user/skh-backend.service.d/recipe-sources.conf` is `Environment=SKH_RECIPE_LIBRARY=/home/hsheik20k/.local/share/smart-kitchen-hub/recipes.sqlite3`. The folder is private (mode 700).
- **Fill or refresh:** run `cd ~/smart-kitchen-hub/backend && .venv/bin/python -m app.library --db /home/hsheik20k/.local/share/smart-kitchen-hub/recipes.sqlite3 sync themealdb`.
  - It needs internet and calls only TheMealDB's official API.
  - On Dec 9 it took 31 s and stored 793 recipes.
  - `status` shows what is stored.
- **Code or catalog changes:** after an update, the backend rebuilds the stored recipes at startup, offline, so no new download is needed.
- **Turn it off:** restore `recipe-sources.conf.bak-20261209-prelibrary`, then run `systemctl --user daemon-reload` and restart the backend. The app goes back to live TheMealDB.
- **Full rollback:** follow `~/skh-backups/2026-12-09-pre-library/RESTORE.txt` (code `b13dc72`, settings, and the saved browser data with checksums).

