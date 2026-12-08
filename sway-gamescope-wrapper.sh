#!/usr/bin/env bash
# If our custom env file exists, load the dynamic Sway sockets and run inside gamescope
if [ -f /tmp/sway-vnc.env ]; then
    source /tmp/sway-vnc.env
    exec gamescope -W 1280 -H 720 -- "$@"
else
    # Otherwise, launch normally on KDE
    exec "$@"
fi
