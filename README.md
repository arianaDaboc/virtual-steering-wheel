# Virtual Steering Wheel

Drive racing games with your bare hands: a webcam tracks both hands and turns them into an analog steering wheel, with no extra hardware.

[![Watch the Virtual Steering Wheel demo](docs/demo-preview.svg)](https://arianadaboc.github.io/virtual-steering-wheel/demo.html)

<p align="center">
  <a href="https://arianadaboc.github.io/virtual-steering-wheel/demo.html"><b>Watch the demo</b></a> (1 min, plays in the browser)
  &nbsp;·&nbsp;
  <a href="#quick-start-windows"><b>Quick start</b></a>
  &nbsp;·&nbsp;
  <a href="#controls-and-gestures"><b>Controls</b></a>
  &nbsp;·&nbsp;
  <a href="docs/DOCUMENTATION.md"><b>Documentation</b></a>
</p>

_A 1-minute tour: calibration, the track menu, steering, braking with a fist, themes and all three circuits._

[![Driving the built-in 3D test track](docs/demo.gif)](https://arianadaboc.github.io/virtual-steering-wheel/demo.html)

The demo was recorded from the built-in test track with a scripted driver; the hands in the camera view are drawn, so no webcam footage is shown. The video file is also in [docs/demo.mp4](docs/demo.mp4).

The full project documentation (architecture, algorithms, physics, testing), with diagrams and charts, is in [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md).

## Features

- **Hands as a wheel.** MediaPipe Hands finds both hands in the webcam image. The angle of the line between the palms becomes the steering value.
- **Smooth, analog steering.** A One Euro filter removes landmark jitter without adding noticeable lag, and a dead zone keeps the car straight when you hold still.
- **Gestures.** Make a fist with either hand to brake. Throttle is automatic.
- **Guided calibration.** Hold the wheel straight, then turn fully left and right, 3 seconds each. The result is saved and reused on the next start.
- **Works with real games.** Output goes to a virtual Xbox 360 controller (ViGEmBus + vgamepad), so any game with gamepad support sees a real analog stick. Without the driver, it falls back to keyboard keys.
- **Built-in 3D test track.** A pseudo-3D racing game written in PyGame, so you can try everything without installing a game:
  - a start menu with three circuits, Easy, Medium and Hard: turn your hands to choose one and hold a fist to start;
  - two themes, a retro sunset and a sunny day, switched with `T`;
  - a sport steering wheel at the bottom of the screen that turns with your hands, a round speedometer, gas and brake bars, a lap timer with the best lap of each track, and a minimap;
  - smooth motion: the game redraws in sync with the monitor (vsync), and on a slow computer it draws less far scenery by itself to keep the frame rate;
  - off-track detection and spin recovery;
  - car physics based on a dynamic bicycle model, with Pacejka tires, a friction circle and weight transfer, tuned to road-car numbers;
  - a steering assist, stability control and a corner speed assist that keep it drivable with imprecise hand input.

  ![Start menu with the three tracks](docs/img/menu.png)

- **Safe by design.** If the hands are lost, or on exit, Ctrl+C or a crash, the controller is reset to neutral, so no input stays stuck.
- **Tested.** 152 pytest tests cover the steering math, filter, gestures, calibration, controller outputs, camera thread, the three tracks, car physics, the menu and the game window. None of them need a camera.

## Quick start (Windows)

```powershell
git clone https://github.com/arianaDaboc/virtual-steering-wheel.git; cd virtual-steering-wheel
py -3.12 -m venv venv; venv\Scripts\python.exe -m pip install -r requirements.txt
.\run --output game
```

`run.bat` starts the program with the Python from `venv`, so you don't have to activate the virtual environment first.

## How it works

```mermaid
flowchart LR
    A[Webcam] --> B[MediaPipe Hands<br/>21 landmarks per hand]
    B --> C[Palm centers<br/>sorted left/right]
    C --> D[Angle of the<br/>hand line, atan2]
    D --> E[Calibration<br/>neutral + left/right range]
    E --> F[One Euro filter<br/>+ dead zone + response curve]
    F --> G{Output}
    G --> H[Virtual Xbox pad]
    G --> I[Keyboard keys]
    G --> J[3D test track]
    B --> K[Fist detection] --> G
```

1. **Capture and tracking** run on a background thread (`camera_worker.py`). The main loop always takes the newest result, so a slow frame never blocks drawing.
2. **Steering angle.** Each hand's palm center is MediaPipe landmark 9. The steering angle is `atan2(dy, dx)` of the line from the left palm to the right palm. Lowering the right hand turns right.
3. **Calibration** subtracts your "straight" angle and scales each side by the range you actually turn, so left and right reach full lock even if you turn one way further.
4. **Filtering.** The One Euro filter smooths more when the hands are still and less when they move fast, which keeps both jitter and lag low. A dead zone keeps the car straight when the hands are still, and the sensitivity can be changed while driving with `[` and `]`.
5. **Gestures.** A hand is a fist when at most one finger tip is farther from the wrist than its middle joint.
6. **Output.** The same `(steer, throttle, brake)` values go to every output through one `Controller` interface. The game is just another output.

## Controls and gestures

| Input | Action |
|---|---|
| Both hands, like holding a wheel | Steer: tilt the line between your hands |
| Fist (either hand) | Brake |
| Open hands | Automatic throttle |
| `k` | Guided calibration (straight, full left, full right) |
| `c` | Quick re-center: the current position becomes "straight" |
| `[` and `]` | Lower or raise the steering sensitivity (saved with the calibration) |
| `g` | Turn sending inputs to the game on or off |
| `Space` | Skip the rest of the calibration |
| Turn / fist (menu) | Choose a track / hold to start (test track) |
| `Left`/`Right`, `Enter` | Choose and start a track with the keyboard (test track) |
| `T` | Switch the theme: sunset or day (test track) |
| `r` | Restart the lap from the start line (test track) |
| `Esc` | Back to the menu during a race; quit from the menu |
| `F11` | Full screen (test track) |
| `q` | Quit |

All tunable values (sensitivity, filter, dead zone, car physics, assists, colors) are in [`config.yaml`](config.yaml). There are no magic numbers in the code.

## Challenges and how I solved them

**Latency and choppy drawing.** MediaPipe takes most of each frame on a laptop CPU, so the game first moved at camera speed. Capture and tracking now run in a background thread that keeps only the newest result, and the game redraws at 60 FPS on its own clock with vsync. Drawing was then too slow next to MediaPipe, so I made scenery about 40% cheaper and added a governor that drops far scenery when frames slow down. The road still snapped sideways in corners, because it was rebuilt from the start of each segment; drawing from the camera's exact position fixed it.

**Landmark jitter.** Raw landmarks shake by a few pixels even when the hands are still. A moving average removed the shaking but added lag. The One Euro filter smooths heavily when the hands are still and lightly when they move fast, and with a tuned beta the lag is one camera frame. A small dead zone keeps the car straight at rest.

**Occlusion and losing a hand.** MediaPipe's left/right label flips when the hands get close, so the hands are sorted by screen position instead. A dropout shorter than 0.4 s keeps the last inputs; a longer one sends every output to neutral. A `finally` block does the same on exit, Ctrl+C or an exception, so the car never keeps turning on its own.

**Calibration that survives bad frames.** Each pose is held for 3 seconds and the median is used, so one bad detection can't shift the result. A calibration once came out as 47° left but only 23° right, because the right hand left the image while turning. Now the two sides may differ by at most 20%, and the program says so on the console when it evens them out.

**Making realistic physics drivable.** A realistic car model spun out on quick hand movements and pushed wide in corners. I measured instead of guessing and added three things: a steering assist that scales tire grip with the hands at every speed, stability control against excess yaw, and corner speed assist that brakes early enough for each corner. A straightening assist also re-centres the car after small hand movements, like a real wheel. Each change was checked with simulated drivers, including shaky hands and 120 ms of lag, and kept as tests.

## Results

These numbers come from the test suite and from a headless run of the game:

| Metric | Value |
|---|---|
| Test track redraw rate | 60 FPS, independent of tracking speed (tested with tracking slowed to 20 FPS) |
| Game simulation + rendering | ~4.4 ms per frame |
| Car: 0-100 km/h / top speed / 100-0 km/h braking | 7.3 s / 200 km/h / ~42 m |
| Car: maximum cornering grip | ~0.9 g |
| Steering assist: lateral grip at ¼ / ½ / full hands | 0.22 / 0.45 / 0.89 g, at 54, 90 and 126 km/h alike |
| Simulated shaky-handed driver (noise + 120 ms lag) | full laps, 0% off track, 0 spins |
| Automated tests | 152 passing |

### Camera benchmark

| Metric | Result |
|---|---|
| Camera + hand tracking rate | 29.8 FPS (895 frames in 30 s) |
| Latency, frame captured -> controller updated | 24.1 ms mean, 33.5 ms 95th percentile |
| Both hands detected | 100% of frames |
| Steering jitter at rest, before the One Euro filter | 0.0030 |
| Steering jitter at rest, after the filter | 0.0019 (37% less) |
| Steering jitter at rest, final output (after the dead zone) | 0.0000 |

Measured with `.\run --benchmark` on a laptop's built-in webcam (640x480), hands held still like a wheel for 30 s. Jitter is the standard deviation of the steering value (1.0 = full lock), as the median over one-second windows; 0.0019 is about 0.08 degrees of hand rotation. The dead zone turns the remaining shake into exactly zero, so the car does not twitch at rest. The numbers depend on the webcam, the light and the CPU; run the benchmark to measure your own setup (it saves every frame to a CSV in `logs/`).

## Project structure

```
├── main.py            # main loop: wires everything together
├── camera_worker.py   # capture + hand tracking on a background thread
├── hand_tracker.py    # MediaPipe wrapper: both hands and their palm centers
├── steering.py        # angle, calibration offset, One Euro filter, dead zone, response curve
├── calibration.py     # guided calibration session, save/load
├── gestures.py        # fist detection
├── controller.py      # outputs: virtual gamepad, keyboard, none
├── display.py         # OpenCV window or game window
├── overlay.py         # OpenCV drawing (HUD, calibration panel)
├── metrics.py         # FPS, latency and the --benchmark recorder
├── game/              # 3D test track
│   ├── track.py       #   the three circuits: geometry, hills, scenery, lap timer
│   ├── physics.py     #   bicycle model, tires, steering assist, ESC
│   ├── assist.py      #   corner speed assist, straightening assist
│   ├── render.py      #   pseudo-3D renderer
│   ├── themes.py      #   sunset and day colors
│   ├── car_art.py     #   the car as a small 3D model, drawn at every angle
│   ├── menu.py        #   start menu logic (choose with the wheel, start with a fist)
│   ├── pacing.py      #   keeps frames smooth: scenery detail and vsync fallback
│   ├── hud.py         #   steering wheel, speedometer, lap panel, menu drawing
│   └── app.py         #   window, menu and race states, camera
├── config.yaml        # every tunable value
├── demo.html          # demo page for GitHub Pages: plays docs/demo.mp4
├── docs/              # project documentation, figures, screenshots and the demo video
└── tests/             # pytest suite, no camera needed
```
