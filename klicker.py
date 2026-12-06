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
import curses

# --- CONFIGURATION ---
CLICK_INTERVAL = 0.1        # Pause between full click cycles in seconds
MOVE_DELAY = 0           # put 0.002 for 2ms pause after moving cursor 
AUTO_LOAD_ON_STARTUP = False  # Automatically load save.ini when script starts
OPEN_VIEWER_ON_START = True  # Set to False to start with virtual monitor already powered off

SAVE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "save.ini")
HEADLESS_SWAYSOCK = os.environ.get("HEADLESS_SWAYSOCK", "")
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
        return "ERROR: Nothing to save! Record points with [F4] first."
        
    config = configparser.ConfigParser()
    config["POINTS"] = {f"point_{i+1}": f"{x},{y}" for i, (x, y) in enumerate(saved_points)}
    with open(SAVE_FILE, "w", encoding="utf-8") as f:
        config.write(f)
    return f"Saved {len(saved_points)} point(s) to {SAVE_FILE}"


def load_points_from_ini():
    global clicking
    if not os.path.exists(SAVE_FILE):
        return f"ERROR: {SAVE_FILE} doesnt exist!"
    config = configparser.ConfigParser()
    config.read(SAVE_FILE, encoding="utf-8")
    if "POINTS" not in config:
        return "ERROR: Check SAVE_FILE syntax (ini)"
    sorted_keys = sorted(config["POINTS"].keys(), key=lambda k: int(k.split("_")[1]))
    loaded = [tuple(map(int, config["POINTS"][k].split(","))) for k in sorted_keys]
    clicking = False
    saved_points.clear()
    saved_points.extend(loaded)
    return f"Loaded {len(saved_points)} point(s) from save.ini: {saved_points}"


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

# --- Color Customization ---
# Available built-in colors:
# COLOR_BLACK, COLOR_RED, COLOR_GREEN, COLOR_YELLOW,
# COLOR_BLUE, COLOR_MAGENTA, COLOR_CYAN, COLOR_WHITE
# (Use -1 for your terminal's default transparent background)
def init_colors():
    curses.start_color()
    curses.use_default_colors()

    # Pair 1: Highlighted menu selection (Text, Background)
    curses.init_pair(1, curses.COLOR_WHITE, curses.COLOR_CYAN)

    # Pair 2: Header / Borders
    curses.init_pair(2, curses.COLOR_CYAN, -1)

    # Pair 3: Status RUNNING
    curses.init_pair(3, curses.COLOR_GREEN, -1)

    # Pair 4: Status STOPPED / Warnings
    curses.init_pair(4, curses.COLOR_RED, -1)

    # Pair 5: Log message text
    curses.init_pair(5, curses.COLOR_YELLOW, -1)

# --- Curses Arrow-Key Menu ---
MENU_OPTIONS = [
    "Record current cursor position",
    "Save points to .ini",
    "Load points from .ini",
    "Toggle Autoclicker (Start/Stop)",
    "Clear all points",
    "Toggle VNC Viewer",
    "Exit",
]

def menu_loop(stdscr):
    global clicking, running

    curses.curs_set(0)  # Hide blinking cursor
    init_colors()

    current_idx = 0
    status_msg = "Use UP/DOWN arrows and ENTER to select."

    while running:
        stdscr.clear()

        # Header
        stdscr.addstr(0, 0, "=" * 44, curses.color_pair(2))
        stdscr.addstr(1, 0, " AUTOCLICKER CLI  |  Status: ", curses.color_pair(2) | curses.A_BOLD)

        if clicking:
            stdscr.addstr("RUNNING", curses.color_pair(3) | curses.A_BOLD)
        else:
            stdscr.addstr("STOPPED", curses.color_pair(4) | curses.A_BOLD)

        stdscr.addstr(2, 0, f" Saved Points: {len(saved_points)} {saved_points}", curses.color_pair(2))
        stdscr.addstr(3, 0, "=" * 44, curses.color_pair(2))

        # Render Menu Items
        for idx, label in enumerate(MENU_OPTIONS):
            y = 5 + idx
            if idx == current_idx:
                stdscr.addstr(y, 2, f"> {label} ", curses.color_pair(1) | curses.A_BOLD)
            else:
                stdscr.addstr(y, 2, f"  {label}")

        # Footer / Feedback Message
        stdscr.addstr(5 + len(MENU_OPTIONS) + 1, 0, "-" * 44, curses.color_pair(2))
        stdscr.addstr(5 + len(MENU_OPTIONS) + 2, 0, "Log: ", curses.A_BOLD)
        stdscr.addstr(status_msg, curses.color_pair(5))
        stdscr.refresh()

        # Wait for Key Press
        key = stdscr.getch()

        if key == curses.KEY_UP:
            current_idx = (current_idx - 1) % len(MENU_OPTIONS)
        elif key == curses.KEY_DOWN:
            current_idx = (current_idx + 1) % len(MENU_OPTIONS)
        elif key in (curses.KEY_ENTER, 10, 13):
            match current_idx:
                case 0:  # Record
                    stdscr.addstr(5 + len(MENU_OPTIONS) + 2, 0, "Log: ", curses.A_BOLD)
                    stdscr.addstr("Move cursor to target...", curses.color_pair(5))
                    stdscr.refresh()
                    pos = get_exact_cursor_pos()
                    if pos:
                        saved_points.append(pos)
                        status_msg = f"Recorded point #{len(saved_points)}: {pos}"
                case 1:  # Save
                    status_msg = save_points_to_ini()
                case 2:  # Load
                    status_msg = load_points_from_ini()
                case 3:  # Toggle Autoclicker
                    if not saved_points:
                        status_msg = "No points recorded! Record or load first."
                    else:
                        clicking = not clicking
                        status_msg = f"Autoclicker: {'RUNNING' if clicking else 'STOPPED'}"
                case 4:  # Clear
                    clicking = False
                    saved_points.clear()
                    status_msg = "Cleared all points."
                case 5:  # Toggle VNC
                    toggle_vnc_viewer()
                    status_msg = "VNC Viewer Toggled."
                case 6:  # Exit
                    print("Exiting...")
                    clicking = False
                    running = False
                    if viewer_proc is not None and viewer_proc.poll() is None:
                        viewer_proc.terminate()
        elif key == ord("q"):
            print("Exiting...")
            clicking = False
            running = False
            if viewer_proc is not None and viewer_proc.poll() is None:
                viewer_proc.terminate()

try:
    curses.wrapper(menu_loop)
except KeyboardInterrupt:
    print("Exiting...")
    clicking = False
    running = False
    if viewer_proc is not None and viewer_proc.poll() is None:
        viewer_proc.terminate()