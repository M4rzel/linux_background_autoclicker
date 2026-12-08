#!/usr/bin/env bash
if [ -f /tmp/sway-vnc.env ]; then
    source /tmp/sway-vnc.env
fi
exec "$@"