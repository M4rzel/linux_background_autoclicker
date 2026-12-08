#!/bin/bash
#WAYLAND_DISPLAY=wayland-2 DISPLAY=:2 gamescope -W 1280 -H 720 -- %command%
#ls -lt $XDG_RUNTIME_DIR/wayland-* /tmp/.X11-unix/

if [ $# == 0 ]; then
    echo "$0 \"your App starting options\""
    echo "For steam games: $0 \"steam -applaunch <APP_ID>\""
    echo "and put /path/to/sway-gamescope-wrapper.sh %command% in your steam Launch options for the game"
    exit 1
fi

APP=$1

# --- CONFIGURATION ---
FPS=60
RESOLUTION="1280x720@${FPS}Hz"
APP_CMD="env -u DISPLAY XDG_CURRENT_DESKTOP=sway MOZ_ENABLE_WAYLAND=1 MOZ_DBUS_REMOTE=0 $APP"
# ---------------------

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR=$(mktemp -d)
SWAY_CONF="$TMP_DIR/headless_sway.conf"

pkill -f "headless_sway.conf" 2>/dev/null
pkill -f "/tmp/wayvnc_bg.sock" 2>/dev/null
rm -f /tmp/wayvnc_bg.sock /tmp/sway-vnc.env

cleanup() {
    echo -e "\nShutting down klicker, WayVNC, and Sway..."
    kill $PY_PID $VNC_PID $SWAY_PID 2>/dev/null
    rm -rf "$TMP_DIR" /tmp/wayvnc_bg.sock /tmp/sway-vnc.env
    exit 0
}
trap cleanup SIGINT SIGTERM EXIT

# 1. Create Sway Config
cat << EOF > "$SWAY_CONF"
output HEADLESS-1 resolution $RESOLUTION
default_border none

exec $APP_CMD
EOF

# 2. Start Headless Sway & detect both its Wayland socket and IPC socket
BEFORE_SOCKETS=$(ls "$XDG_RUNTIME_DIR"/wayland-* 2>/dev/null | grep -v '\.lock')
WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128 sway --config "$SWAY_CONF" >/dev/null 2>&1 &
SWAY_PID=$!

NESTED_DISPLAY=""
for i in {1..30}; do
    AFTER_SOCKETS=$(ls "$XDG_RUNTIME_DIR"/wayland-* 2>/dev/null | grep -v '\.lock')
    NEW_SOCKET=$(comm -13 <(echo "$BEFORE_SOCKETS" | sort) <(echo "$AFTER_SOCKETS" | sort) | head -n 1)
    if [ -n "$NEW_SOCKET" ]; then
        NESTED_DISPLAY=$(basename "$NEW_SOCKET")
        break
    fi
    sleep 0.2
done

XDISPLAY=$(ls -t /tmp/.X11-unix/ | head -1)
echo "WAYLAND_DISPLAY=$NESTED_DISPLAY DISPLAY=:$XDISPLAY" > /tmp/sway-vnc.env

# Find Sway's exact IPC socket for this PID so klicker.py can toggle DPMS on/off
HEADLESS_SWAYSOCK="$XDG_RUNTIME_DIR/sway-ipc.$(id -u).${SWAY_PID}.sock"

# 3. Start WayVNC
#WAYLAND_DISPLAY=$NESTED_DISPLAY wayvnc -f 15 -S /tmp/wayvnc_bg.sock 127.0.0.1 $VNC_PORT >/dev/null 2>&1 &
WAYLAND_DISPLAY=$NESTED_DISPLAY wayvnc -f $FPS -u /tmp/wayvnc_bg.sock >/dev/null 2>&1 &
VNC_PID=$!
while [ ! -S /tmp/wayvnc_bg.sock ]; do sleep 0.05; done

# 4. Launch Python clicker with HEADLESS_SWAYSOCK exported so F10 controls monitor power
HEADLESS_SWAYSOCK="$HEADLESS_SWAYSOCK" WAYLAND_DISPLAY="$NESTED_DISPLAY" python3 "$SCRIPT_DIR/klicker.py"
PY_PID=$!
