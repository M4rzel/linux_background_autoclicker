#!/usr/bin/env python3
import configparser
import os
import select
import socket
import struct
import subprocess
import sys
import threading
import time
import evdev
from evdev import ecodes as e

# --- CONFIGURATION ---
CLICK_INTERVAL = 0.1        # Pause between full click cycles in seconds
MOVE_DELAY = 0           # put 0.002 for 2ms pause after moving cursor 
AUTO_LOAD_ON_STARTUP = False  # Automatically load save.ini when script starts
OPEN_VIEWER_ON_START = True  # Set to False to start with virtual monitor already powered off

SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "save.ini")
HEADLESS_SWAYSOCK = os.environ.get("HEADLESS_SWAYSOCK", "")

RECORD_KEY = e.KEY_F4
SAVE_KEY = e.KEY_F6
LOAD_KEY = e.KEY_F7
TOGGLE_KEY = e.KEY_F8
CLEAR_KEY = e.KEY_F9
VIEWER_KEY = e.KEY_F10
# ---------------------

saved_points = []
clicking = False
running = True
viewer_proc = None


class RawVNCPointer:
    """lightweight VNC client that ONLY sends 6-byte pointer packets (0% video decoding overhead)."""
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(3.0)
        self.sock.connect("/tmp/wayvnc_bg.sock")

        # 1. RFB Protocol Version Handshake
        version = self.sock.recv(12)
        self.sock.sendall(b"RFB 003.008\n")

        # 2. Security Types Handshake (Security Type 1 = None)
        num_types = struct.unpack("!B", self._recv_exact(1))[0]
        if num_types == 0:
            raise ConnectionError("VNC server rejected connection")
        sec_types = self._recv_exact(num_types)
        if 1 not in sec_types:
            raise ConnectionError("VNC server requires authentication")
        self.sock.sendall(b"\x01")

        # 3. SecurityResult (4 bytes, 0 = OK)
        res = struct.unpack("!I", self._recv_exact(4))[0]
        if res != 0:
            raise ConnectionError("VNC security handshake failed")

        # 4. ClientInit (1 = shared desktop)
        self.sock.sendall(b"\x01")

        # 5. ServerInit (24 bytes header + desktop name; we never request framebuffers!)
        header = self._recv_exact(24)
        name_len = struct.unpack("!I", header[20:24])[0]
        self._recv_exact(name_len)

    def _recv_exact(self, n):
        data = bytearray()
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("VNC socket closed")
            data.extend(chunk)
        return bytes(data)

    def move_and_click(self, x, y, need_move=True, move_delay=0.0):
        click_pkts = (
            struct.pack("!BBHH", 5, 1, x, y) +
            struct.pack("!BBHH", 5, 0, x, y)
        )
        if not need_move:
            self.sock.sendall(click_pkts)
        elif move_delay > 0:
            self.sock.sendall(struct.pack("!BBHH", 5, 0, x, y))
            time.sleep(move_delay)
            self.sock.sendall(click_pkts)
        else:
            self.sock.sendall(struct.pack("!BBHH", 5, 0, x, y) + click_pkts)

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def set_virtual_monitor_power(turn_on: bool):
    if not HEADLESS_SWAYSOCK or not os.path.exists(HEADLESS_SWAYSOCK):
        return
    state = "on" if turn_on else "off"
    try:
        subprocess.run(
            ["swaymsg", "-s", HEADLESS_SWAYSOCK, f"output HEADLESS-1 dpms {state}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        print(f"Virtual monitor HEADLESS-1 powered {state.upper()}.")
    except Exception as err:
        print(f"Warning: Could not set virtual monitor power: {err}")


def watch_viewer_and_power_off(proc):
    proc.wait()
    if running:
        set_virtual_monitor_power(False)


def toggle_vnc_viewer():
    global viewer_proc
    if viewer_proc is not None and viewer_proc.poll() is None:
        print("Closing VNC Viewer...")
        viewer_proc.terminate()
        viewer_proc = None
    else:
        set_virtual_monitor_power(True)
        time.sleep(0.15)
        print(f"Opening VNC Viewer (/tmp/wayvnc_bg.sock)...")
        viewer_proc = subprocess.Popen(
            ["vncviewer", f"/tmp/wayvnc_bg.sock"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        threading.Thread(target=watch_viewer_and_power_off, args=(viewer_proc,), daemon=True).start()


def save_points_to_ini():
    if not saved_points:
        print("Nothing to save! Record points with [F4] first.")
        return
    config = configparser.ConfigParser()
    config["POINTS"] = {f"point_{i+1}": f"{x},{y}" for i, (x, y) in enumerate(saved_points)}
    with open(SAVE_FILE, "w", encoding="utf-8") as f:
        config.write(f)
    print(f"Saved {len(saved_points)} point(s) to {SAVE_FILE}")


def load_points_from_ini():
    global clicking
    if not os.path.exists(SAVE_FILE):
        return
    config = configparser.ConfigParser()
    config.read(SAVE_FILE, encoding="utf-8")
    if "POINTS" not in config:
        return
    sorted_keys = sorted(config["POINTS"].keys(), key=lambda k: int(k.split("_")[1]))
    loaded = [tuple(map(int, config["POINTS"][k].split(","))) for k in sorted_keys]
    clicking = False
    saved_points.clear()
    saved_points.extend(loaded)
    print(f"Loaded {len(saved_points)} point(s) from save.ini: {saved_points}")


def get_exact_cursor_pos():
    try:
        result = subprocess.run(
            ["slurp", "-p"],
            capture_output=True,
            text=True,
            check=True,
        )

        coords = result.stdout.strip().split()[0]
        x, y = map(int, coords.split(","))
        return (x, y)
    except Exception as err:
        print(f"Error getting cursor pos: {err}")
        return None


def click_loop():
    client = None
    last_pos = None
    while running:
        if clicking and saved_points:
            if client is None:
                try:
                    client = RawVNCPointer()
                    last_pos = None
                except Exception as err:
                    print(f"VNC connection error: {err}")
                    time.sleep(0.5)
                    continue
            try:
                for x, y in list(saved_points):
                    if not clicking or not running:
                        break
                    client.move_and_click(x, y, need_move=(x, y) != last_pos, move_delay=MOVE_DELAY)
                    last_pos = (x, y)
                if CLICK_INTERVAL > 0:
                    time.sleep(CLICK_INTERVAL)
            except Exception as err:
                print(f"Connection dropped ({err}), reconnecting...")
                client.close()
                client = None
                last_pos = None
        else:
            if client is not None:
                client.close()
                client = None
                last_pos = None
            time.sleep(0.05)

    if client is not None:
        client.close()


if AUTO_LOAD_ON_STARTUP:
    load_points_from_ini()

if OPEN_VIEWER_ON_START:
    toggle_vnc_viewer()
else:
    set_virtual_monitor_power(False)

threading.Thread(target=click_loop, daemon=True).start()

devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
keyboards = [dev for dev in devices if e.EV_KEY in dev.capabilities() and e.KEY_F8 in dev.capabilities()[e.EV_KEY]]

if not keyboards:
    print("Error: No keyboards found! Make sure you are in the 'input' group.")
    sys.exit(1)

devices_map = {dev.fd: dev for dev in keyboards}
print("Controls: [F4] Record | [F6] Save INI | [F7] Load INI | [F8] Start/Stop | [F9] Clear | [F10] Toggle VNC & Monitor")

try:
    while running:
        r, _, _ = select.select(devices_map, [], [], 0.1)
        for fd in r:
            for event in devices_map[fd].read():
                if event.type == e.EV_KEY and event.value == 1:
                    if event.code == RECORD_KEY:
                        pos = get_exact_cursor_pos()
                        if pos:
                            saved_points.append(pos)
                            print(f"Recorded point #{len(saved_points)}: {pos}")
                    elif event.code == SAVE_KEY:
                        save_points_to_ini()
                    elif event.code == LOAD_KEY:
                        load_points_from_ini()
                    elif event.code == TOGGLE_KEY:
                        if not saved_points:
                            print("No points recorded! Hover inside vncviewer and press [F4] first.")
                        else:
                            clicking = not clicking
                            print(f"Autoclicker: {'RUNNING' if clicking else 'STOPPED'}")
                    elif event.code == CLEAR_KEY:
                        clicking = False
                        saved_points.clear()
                        print("Cleared all points.")
                    elif event.code == VIEWER_KEY:
                        toggle_vnc_viewer()
except KeyboardInterrupt:
    running = False
    if viewer_proc is not None and viewer_proc.poll() is None:
        viewer_proc.terminate()