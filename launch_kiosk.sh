#!/usr/bin/env bash
# Lock any connected HDMI TV to 1920x1080@60Hz (scale 1) so 4K/120Hz TVs stay crisp and smooth on Pi
if command -v wlr-randr >/dev/null 2>&1; then
  for HDMI_OUT in $(wlr-randr 2>/dev/null | awk '/^HDMI-/{print $1}'); do
    wlr-randr --output "${HDMI_OUT}" --mode 1920x1080@60Hz --scale 1 2>/dev/null \
      || wlr-randr --output "${HDMI_OUT}" --mode 1920x1080 --scale 1 2>/dev/null \
      || true
  done
fi

# Wait for 8-Bit Jukebox FastAPI backend to be ready before opening Chromium Fullscreen
for i in {1..120}; do
  if curl -s http://localhost:8000/api/state >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# Ensure PipeWire HDMI audio output is unmuted and set to clean 50% default system volume
if command -v wpctl >/dev/null 2>&1; then
  wpctl set-mute @DEFAULT_AUDIO_SINK@ 0 || true
  wpctl set-volume @DEFAULT_AUDIO_SINK@ 0.50 || true
fi

# Clear Chromium crash flag so "Restore pages?" bubble never steals focus/clicks after a power cut
CHROMIUM_PREFS="${HOME}/.config/chromium/Default/Preferences"
if [ -f "${CHROMIUM_PREFS}" ]; then
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/g; s/"exit_type":"Crashed"/"exit_type":"Normal"/g' "${CHROMIUM_PREFS}" || true
fi

CHROMIUM_BIN="chromium"
if command -v chromium-browser >/dev/null 2>&1; then
  CHROMIUM_BIN="chromium-browser"
fi

exec "${CHROMIUM_BIN}" --kiosk --password-store=basic --autoplay-policy=no-user-gesture-required --noerrdialogs --disable-infobars --disable-session-crashed-bubble --check-for-update-interval=31536000 http://localhost:8000/bigscreen
