# linux_background_autoclicker
Background auto-clicker for Linux. Runs apps inside a headless Sway session to automate clicks across multiple coordinates without taking over your physical cursor.

This is more of a Workaround for an autoklicker.

## Requirements

Install the required packages and add your user to the `input` group (you may need to log out and back in for group changes to take effect or restart your PC):

(you could probably skip the input group thing, if you dont want keybindings and replace it with CLI inputs)

```bash
sudo pacman -S sway wayvnc tigervnc python-evdev slurp
sudo usermod -aG input $USER
```

---

## Usage

> **GPU Problems:** If `/dev/dri/renderD128` fails in the log, remove the `WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128 \` line from your script and add `LIBGL_ALWAYS_SOFTWARE=1` inside the `exec env ...` line instead. You could also try `/dev/dri/renderD129` if available.

### 1. Start the background environment
Replace `APP_NAME` with your target application, you might need to experiment with the start options:
```bash
./start.sh APP_NAME
```

as an example I got Firefox working like this: (I created a new Profile here that is seperate from my regular firefox)
```bash
./start.sh "firefox --new-instance --profile ~/firefox_isolated_profile"
``` 
Here is an example using firefox and cookieclicker:
<img width="1080" height="608" alt="output" src="https://github.com/user-attachments/assets/44812153-926c-4276-ac30-a87cc814462f" />

### 3. Record and run clicks
1. Focus the `vncviewer` window and hover over your target positions, pressing **`F4`** to record each click location.
2. When you are ready, press **`F8`** to start clicking.

### Controls

| Key | Action |
| :--- | :--- |
| **`F4`** | Record cursor position |
| **`F6`** | Save current positions and config to `save.ini` |
| **`F7`** | Load positions and config from `save.ini` |
| **`F8`** | Start / Stop clicking |
| **`F9`** | Clear recorded positions |
| **`F10`** | Toggle VNC & Monitor *(Note: May not work on games that require DPMS to stay active)* |

### Config
`start.sh`:
```bash
# Resolution and Framerate
FPS=60
RESOLUTION="1280x720@${FPS}Hz"
# Startup Options for sway, $APP at the end is the Programm you give it
APP_CMD="env -u DISPLAY XDG_CURRENT_DESKTOP=sway MOZ_ENABLE_WAYLAND=1 MOZ_DBUS_REMOTE=0 $APP"
```

`klicker.py`:
```python
CLICK_INTERVAL = 0.1        # Pause between full click cycles in seconds
MOVE_DELAY = 0           # put 0.002 for 2ms pause after moving cursor 
AUTO_LOAD_ON_STARTUP = False  # Automatically load save.ini when script starts
OPEN_VIEWER_ON_START = True  # Set to False to start with virtual monitor already powered off

# Keybindings 
# from evdev import ecodes as e
RECORD_KEY = e.KEY_F4
SAVE_KEY = e.KEY_F6
LOAD_KEY = e.KEY_F7
TOGGLE_KEY = e.KEY_F8
CLEAR_KEY = e.KEY_F9
VIEWER_KEY = e.KEY_F10
```
---

## Tips

Adding the following options to your Sway config (in the `start.sh`) can help improve compatibility and window sizing for certain apps:

```swayconfig
# Disableing XWayland
xwayland disable

# Force specific apps to launch in fullscreen (e.g., Firefox)
for_window [app_id="firefox"] fullscreen enable
```
