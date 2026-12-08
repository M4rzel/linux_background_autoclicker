# linux_background_autoclicker
Background multi-point auto-clicker for Linux. Runs apps inside a headless Sway session to automate clicks across multiple coordinates without taking over your physical cursor.

## Requirements

Install the required packages:

```bash
sudo pacman -S sway wayvnc tigervnc slurp
```

---

## Usage

> **GPU Problems:** If `/dev/dri/renderD128` fails in the log, remove the `WLR_RENDER_DRM_DEVICE=/dev/dri/renderD128 \` line from your script and add `LIBGL_ALWAYS_SOFTWARE=1` inside the `exec env ...` line instead. You could also try `/dev/dri/renderD129` if available.

### 1. Start the background environment
Replace `APP_NAME` with your target application, you might need to experiment with the start options:
```bash
./start.sh APP_NAME
```

For Steam Games:
```bash
./start.sh "steam -applaunch <APP_ID>"
```
and put `/path/to/sway-gamescope-wrapper.sh %command%` in your steam Launch options for the game

as an example I got Firefox working like this: (I created a new Profile here that is seperate from my regular firefox)
```bash
./start.sh "firefox --new-instance --profile ~/firefox_isolated_profile"
``` 
Here is an example using firefox and cookieclicker:
<img width="1080" height="465" alt="output" src="https://github.com/user-attachments/assets/73b1b9cd-042c-45e2-ab49-4c5dbbe72d3f" />

### 3. Record and run clicks
1. After starting the Program press enter on the option `Record current cursor position`, then focus the `vncviewer` window and hover over your target positions and press your left mouse button.
2. When you have selected all the Points, go to `Toggle Autoclicker (Start/Stop)` and press enter.


### Controls

<img width="368" height="229" alt="Screenshot_20261206_193913" src="https://github.com/user-attachments/assets/092873c7-9257-4a68-a80d-724d95725164" />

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
