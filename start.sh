#!/bin/bash
#ls -lt $XDG_RUNTIME_DIR/wayland-* /tmp/.X11-unix/

if [ $# == 0 ]; then
    echo "$0 \"your App starting options\""
    echo "For steam games: $0 \"steam -applaunch <APP_ID>\""
    echo "and put the following command in your steam Launch options for the game:"
    echo $(realpath steam-wrapper.sh)" %command%"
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
xwayland enable
output HEADLESS-1 resolution $RESOLUTION
default_border none
default_floating_border none
hide_edge_borders both
for_window [class=".*"] fullscreen enable
for_window [app_id=".*"] fullscreen enable

exec $APP_CMD
EOF

# 2. Start Headless Sway & detect both its Wayland socket and XWayland socket
BEFORE_SOCKETS=$(ls "$XDG_RUNTIME_DIR"/wayland-* 2>/dev/null | grep -v '\.lock')
BEFORE_XSOCKETS=$(ls /tmp/.X11-unix/X* 2>/dev/null)

# Let wlroots pick the primary iGPU render node automatically on laptops
WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 sway --config "$SWAY_CONF" >/dev/null 2>&1 &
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

# Wait briefly for XWayland socket to spawn and strip the leading 'X'
XDISPLAY=""
for i in {1..20}; do
    AFTER_XSOCKETS=$(ls /tmp/.X11-unix/X* 2>/dev/null)
    NEW_XSOCKET=$(comm -13 <(echo "$BEFORE_XSOCKETS" | sort) <(echo "$AFTER_XSOCKETS" | sort) | head -n 1)
    if [ -n "$NEW_XSOCKET" ]; then
        XNAME=$(basename "$NEW_XSOCKET")
        XDISPLAY="${XNAME#X}"
        break
    fi
    sleep 0.1
done

# get the display and unset the Wayland display you could alternatively add unset WAYLAND_DISPLAY too steam-wrapper.sh
printf 'export WAYLAND_DISPLAY=\nexport DISPLAY=:%q\n' "$XDISPLAY" > /tmp/sway-vnc.env

# Find Sway's exact IPC socket for this PID so klicker.py can toggle DPMS on/off
HEADLESS_SWAYSOCK="$XDG_RUNTIME_DIR/sway-ipc.$(id -u).${SWAY_PID}.sock"

# 3. Start WayVNC
WAYLAND_DISPLAY=$NESTED_DISPLAY wayvnc -f $FPS -u /tmp/wayvnc_bg.sock >/dev/null 2>&1 &
VNC_PID=$!
while [ ! -S /tmp/wayvnc_bg.sock ]; do sleep 0.05; done

# 4. Launch Python clicker with HEADLESS_SWAYSOCK exported so VNC Toggle controls monitor power
HEADLESS_SWAYSOCK="$HEADLESS_SWAYSOCK" WAYLAND_DISPLAY="$NESTED_DISPLAY" python3 "$SCRIPT_DIR/klicker.py"
PY_PID=$!
