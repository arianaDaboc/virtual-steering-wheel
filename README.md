# Virtual Steering Wheel

Drive racing games with your bare hands: a webcam tracks both hands and turns them into an analog steering wheel, with no extra hardware.

[![Driving the built-in 3D test track](docs/demo.gif)](https://cdn.jsdelivr.net/gh/arianaDaboc/virtual-steering-wheel@main/docs/demo.mp4)

**[▶ Watch the full 1-minute demo](https://cdn.jsdelivr.net/gh/arianaDaboc/virtual-steering-wheel@main/docs/demo.mp4)** (plays in the browser, the file is also in [docs/demo.mp4](docs/demo.mp4)): calibration, the track menu, steering, braking with a fist, themes and all three circuits.
The demo was recorded from the built-in test track with a scripted driver; the hands in the camera view are drawn, so no webcam footage is shown.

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

## Requirements

- Windows 10 or 11
- Python 3.10, 3.11 or 3.12. MediaPipe 0.10.14 has no wheels for newer versions.
- A webcam
- Optional: the [ViGEmBus driver](https://github.com/nefarius/ViGEmBus/releases), for the virtual gamepad output

## Quick start (Windows)

```powershell
git clone https://github.com/arianaDaboc/virtual-steering-wheel.git; cd virtual-steering-wheel
py -3.12 -m venv venv; venv\Scripts\python.exe -m pip install -r requirements.txt
.\run --output game
```

`run.bat` starts the program with the Python from `venv`, so you don't have to activate the virtual environment first.

Other ways to run it:

| Command | What it does |
|---|---|
| `.\run` | Picks the best output: virtual gamepad if ViGEmBus is installed, otherwise keyboard |
| `.\run --output game` | Built-in 3D test track |
| `.\run --output gamepad` | Virtual Xbox 360 controller, for real games |
| `.\run --output keyboard` | W/A/S/D keys, for games without gamepad support |
| `.\run --calibrate` | Runs the guided calibration again on start |
| `.\run --benchmark` | Measures camera FPS, latency, hand detection rate and steering jitter for 30 s, prints a table and saves a CSV in `logs/` |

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

**Latency and a stuttering game window.** MediaPipe takes most of each frame's time on a laptop CPU. At first the game redrew only when tracking finished a frame, so it moved at camera speed and felt choppy. I moved capture and tracking to a background thread that keeps only the newest result. The game now redraws at 60 FPS on its own clock and uses each new steering value as soon as it arrives. The HUD shows the real latency, from camera read to controller update. The game still looked a little jerky in recordings: it ran at 57 FPS on a 60 Hz monitor, so every few frames one image stayed on screen twice. Now it waits for the monitor's refresh (vsync), and every frame is shown for the same time. On my laptop that was not enough: drawing took too long next to MediaPipe, so frames were missed, and the palms wobbled because their lean depended on their screen position. I made drawing about 40% cheaper (the sky, sun and far mountains are one image, small plants are drawn once and then copied, texts are kept), fixed the palms, and added a governor that drops far scenery when frames get slow and turns vsync off if it stalls. The road still looked jerky in corners at over 100 FPS, and that turned out to be a drawing bug: the view was rebuilt from the start of each 4 m road segment, so the road snapped sideways about 7 times a second. Drawing the first segment from the camera's exact position fixed it (36 px jumps became 0.8 px). I also changed the camera to follow the road and not the car, so steering turns the car on screen and the road stays calm.

**Landmark jitter.** Raw landmarks shake by a few pixels even when the hands are still, so the wheel trembled. A plain moving average fixed the shaking but added lag. The One Euro filter adapts its cutoff to the speed of the signal: it smooths heavily when the hands are still and lightly when they move fast. Its first tuning (beta 0.02) was too timid and still lagged about 130 ms, which made drivers over-correct and swerve; with beta 1.0 the lag is one camera frame. A small dead zone, rescaled so there is no jump at its edge, keeps the car straight at rest.

**Occlusion and losing a hand.** MediaPipe's left/right label can flip when the hands get close, so I sort the hands by screen position instead. On hard right turns my right hand kept dipping out of the bottom of the image, and the car snapped straight in the middle of the corner. Now a dropout shorter than 0.4 s keeps the last inputs, and the tracking confidence is lower so MediaPipe keeps following a hand that is partly out of view. If the hands stay lost for longer, every output goes to neutral, so a car never keeps turning or accelerating on its own. When a palm sits in the bottom fifth of the image, the program asks you to move back or tilt the camera up. The same happens on exit, Ctrl+C or an exception, through a `finally` block.

**Calibration that survives bad frames.** A one-frame calibration was unreliable. The guided calibration needs each pose held for 3 seconds and uses the median instead of the mean, so a single bad detection can't shift it. Single outlier frames count as glitches and are dropped. Several in a row mean the user is really moving, so the step restarts. A spread check rejects slow drift. Later, a calibration came out as 47° to the left but only 23° to the right, because my right hand left the image while turning. Right turns felt twitchy and left turns felt late. Now the two sides may differ by at most 20% (`max_span_ratio`). The measured values are still saved, and the program says on the console when it evened them out.

**Making real car physics drivable with hands.** A realistic car model spun out whenever the hands moved quickly, and when it was made stable it pushed wide in corners. I measured instead of guessing: at 118 km/h a speed-based steering limit left only 5° of wheel angle, and the automatic throttle reached corners faster than the tires could turn. I fixed it in three ways:

- **Steering assist.** The hands now request a share of the front tires' grip. The assist inverts the Pacejka tire formula to find the exact slip angle for that grip, relative to where the front axle is actually moving. As a result, cornering force grows in proportion to the hands at every speed, and the tires never go past their peak.
- **Stability control.** It brakes against excess yaw when the rear slides.
- **Corner speed assist.** It looks down the road and brakes early enough for each corner (`v² = a_lat/κ + 2·a_brake·d`).
- **Straightening assist.** After a small hand movement the car kept pointing a few degrees off the road and drifted sideways. With the hands near the center, the assist now lines the car up with the road again, like a real wheel centering itself, and it fades out as soon as the hands really steer.

I validated each change with simulated drivers, including shaky hands and 120 ms of input lag, and kept the results as tests.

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

## Known limitations and future work

- **Holding your arms up gets tiring.** There is also no force feedback, so precision is lower than with a real wheel or a gamepad.
- **Lighting matters.** In dim light or with a busy background, detection drops out more often, and after 0.4 s without both hands the car goes to neutral. Many laptop webcams also drop from 30 to 15 FPS in dim light, which doubles the delay. The program warns when that happens. Setting `camera.exposure` (for example -5) in `config.yaml` can keep 30 FPS.
- **The throttle is not analog.** It is automatic, and braking is on/off. A natural analog gesture for the pedals is an open problem.
- **Windows only** for the gamepad and keyboard outputs. Tracking and the test track would run elsewhere.
- **Future work:**
  - a pinch gesture for analog throttle;
  - a track editor;
  - a GPU MediaPipe path for lower latency.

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
├── docs/              # project documentation, figures and screenshots
└── tests/             # pytest suite, no camera needed
```

Run the tests with:

```powershell
venv\Scripts\python.exe -m pytest
```

## Credits

- [MediaPipe Hands](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker) (Google): hand landmark detection
- [ViGEmBus](https://github.com/nefarius/ViGEmBus) (Nefarius): virtual gamepad driver
- [vgamepad](https://github.com/yannbouteiller/vgamepad): Python bindings for ViGEmBus
- [pydirectinput](https://github.com/learncodebygaming/pydirectinput): keyboard input that works in DirectX games
- Géry Casiez, Nicolas Roussel and Daniel Vogel, [*1€ Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems*](https://gery.casiez.net/1euro/), CHI 2012
- Hans B. Pacejka, *Tyre and Vehicle Dynamics*: the "magic formula" tire model
- The pseudo-3D road technique of classic arcade racers, as explained in Lou Gorenfeld's [*Lou's Pseudo 3d Page*](http://www.extentofthejam.com/pseudo/)
