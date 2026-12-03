#!/bin/sh
# Opens Smart Kitchen Hub maximized on the Pi touchscreen (ADR-031, ADR-033).
# Started from ~/.config/labwc/autostart at desktop login; see device/README.md.
# Waits for the local backend so Chromium never opens on an error page.
PORT="${SKH_PORT:-8000}"
URL="http://127.0.0.1:${PORT}/?mode=kiosk"

i=0
until curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; do
  i=$((i + 1))
  if [ "$i" -ge 60 ]; then
    echo "skh kiosk: backend not reachable on port ${PORT} after 60 s; opening anyway" >&2
    break
  fi
  sleep 1
done

BROWSER=chromium
command -v "$BROWSER" >/dev/null 2>&1 || BROWSER=chromium-browser

# Run Chromium as a native Wayland app whenever the labwc session is available (Dec 3, ADR-033).
# Only Wayland apps can ask the on-screen keyboard (squeekboard) to open for a tapped text field;
# as an X11 app (through XWayland) taps never open it. At login the session variables are set, but
# a restart from an SSH shell lacks them and Chromium silently fell back to X11. So this finds the
# session's socket and requests Wayland explicitly. Physical keyboards work the same either way.
: "${XDG_RUNTIME_DIR:=/run/user/$(id -u)}"
export XDG_RUNTIME_DIR
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ -S "$XDG_RUNTIME_DIR/wayland-0" ]; then
  export WAYLAND_DISPLAY=wayland-0
fi
PLATFORM=""
if [ -n "${WAYLAND_DISPLAY:-}" ] && [ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]; then
  export XDG_SESSION_TYPE=wayland
  PLATFORM="--ozone-platform=wayland"
fi

# Maximized app window, not --kiosk (UI-02, Nov 25): labwc hides layer-shell "top" surfaces
# while a window is fullscreen, and the on-screen keyboard (squeekboard) is one, so under
# --kiosk it reports itself visible but never appears. A maximized window is shrunk above
# the keyboard instead. A labwc window rule removes the title bar (device/README.md, step 6);
# the Raspberry Pi taskbar stays visible.
# --noerrdialogs, --disable-infobars, --no-first-run, --start-maximized: Raspberry Pi kiosk
# tutorial. The last three are standard Chromium switches (not from Raspberry Pi docs):
# no pinch-zoom, no swipe-back, no keyring prompt. Remove them if they cause problems.
exec "$BROWSER" --app="$URL" $PLATFORM \
  --noerrdialogs --disable-infobars --no-first-run --start-maximized \
  --disable-pinch --overscroll-history-navigation=0 --password-store=basic
