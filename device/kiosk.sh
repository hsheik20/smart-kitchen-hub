#!/bin/sh
# Opens Smart Kitchen Hub full screen on the Pi touchscreen (ADR-031).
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

# First five flags: the Raspberry Pi kiosk tutorial. The last three are standard Chromium
# switches (not from Raspberry Pi docs): no pinch-zoom, no swipe-back, no keyring prompt.
# Remove them if they cause problems on your OS release.
exec "$BROWSER" "$URL" \
  --kiosk --noerrdialogs --disable-infobars --no-first-run --start-maximized \
  --disable-pinch --overscroll-history-navigation=0 --password-store=basic
