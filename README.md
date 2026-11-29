# Human Pose Estimation and Human-Following Robot (ROS 2)

A ROS 2 Humble simulation project that combines the **DeepMind Bot**
Gazebo environment with **YOLOv8 human pose estimation**. The current
milestone is a working simulated robot, live camera stream, keyboard
teleoperation, and a ROS 2 node that detects people and publishes 2D
human keypoints.

> **Current status (29 November 2026):** The DeepMind Bot simulation and
> YOLOv8 pose-estimation node have been run successfully on the
> development laptop. Human-following control, depth-based 3D
> localization, and obstacle-aware following are **not implemented
> yet**.

------------------------------------------------------------------------

## Contents

-   [1. Project goal](#1-project-goal)
-   [2. Current architecture](#2-current-architecture)
-   [3. Development environment](#3-development-environment)
-   [4. Repository and workspace
    layout](#4-repository-and-workspace-layout)
-   [5. First-time setup](#5-first-time-setup)
-   [6. Start the simulation](#6-start-the-simulation)
-   [7. Start YOLOv8 pose estimation](#7-start-yolov8-pose-estimation)
-   [8. View the camera and pose
    output](#8-view-the-camera-and-pose-output)
-   [9. Move the robot with keyboard
    teleoperation](#9-move-the-robot-with-keyboard-teleoperation)
-   [10. Useful ROS 2 topics and
    checks](#10-useful-ros-2-topics-and-checks)
-   [11. Restart after a crash or
    reboot](#11-restart-after-a-crash-or-reboot)
-   [12. Troubleshooting](#12-troubleshooting)
-   [13. Current limitations and next
    milestones](#13-current-limitations-and-next-milestones)

------------------------------------------------------------------------

## 1. Project goal

The long-term goal is to make the simulated mobile robot detect a person
and autonomously follow them while maintaining a safe distance.

The intended system will:

1.  Detect a person using the robot's camera.
2.  Estimate the person's body keypoints using YOLOv8 Pose.
3.  Associate detections over time to track the selected person.
4.  Use the depth camera to estimate the person's distance and 3D
    position.
5.  Compute linear and angular velocity commands.
6.  Follow the person while avoiding obstacles and stopping safely if
    the person is lost.

**Important:** At the current checkpoint, only the simulation, camera
stream, keyboard teleoperation, and 2D pose estimation have been
verified. The robot does not autonomously follow a person yet.

## 2. Current architecture

``` text
DeepMind Bot in Gazebo
        |
        +---- RGB camera
        |       |
        |       v
        |   /deepmind_robot1/deepmind_robot1_camera/image_raw
        |       |
        |       v
        |   advanced_perception / YOLOv8 Pose
        |       |
        |       +---- /yolov8_pose_results
        |       |
        |       +---- /pose_estimation_result
        |
        +---- Depth camera topics (available; integration pending)
        |
        +---- /cmd_vel <---- keyboard teleoperation
```

The pose message currently contains 2D image coordinates `(x, y)` and
confidence for the detected keypoints. These are **image pixels**, not
world coordinates or metric 3D positions.

## 3. Development environment

The working setup recorded for this project:

  --------------------------------------------------------------------------------------------------------------
  Item                                Value
  ----------------------------------- --------------------------------------------------------------------------
  Operating system                    Ubuntu 22.04

  ROS 2                               Humble

  Simulator                           Gazebo Classic (the repository's DeepMind Bot environment)

  Robot                               DeepMind Bot (`deepmind_robot1`)

  Pose model                          Ultralytics YOLOv8 Pose, `yolov8n-pose.pt`

  Python                              3.10

  Python environment                  Project-local `.venv`

  GPU                                 NVIDIA laptop GPU; PyTorch CUDA availability was verified as `True`

  Workspace                           `~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2`
  --------------------------------------------------------------------------------------------------------------

The exact PyTorch/CUDA package versions are machine-specific. If setting
up on a different laptop, install a PyTorch build compatible with that
machine and verify CUDA before proceeding.

## 4. Repository and workspace layout

The commands in this guide assume the repository is located here:

``` text
~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
```

The important folders are:

``` text
Human-Pose-Estimation-using-YOLOv8-and-ROS2/
├── .venv/                         # Python virtual environment (local to this machine)
├── src/
│   ├── advanced_perception/        # YOLOv8 pose-estimation ROS 2 Python package
│   │   ├── advanced_perception/
│   │   │   └── pose_estimation.py
│   │   ├── data/
│   │   │   └── yolov8n-pose.pt
│   │   ├── package.xml
│   │   ├── setup.py
│   │   └── setup.cfg
│   ├── deepmind_bot/
│   │   ├── deepmind_bot_description/
│   │   ├── deepmind_bot_gazebo/
│   │   ├── deepmind_bot_navigation/
│   │   ├── deepmind_bot_trajectory_sender/
│   │   └── scripts/
│   └── custom_msgs/                # Custom PoseKeypoint and PoseResult messages, if present
├── build/
├── install/
└── log/
```

`build/`, `install/`, and `log/` are generated by `colcon build`. They
can be recreated; source files and the model file must be preserved.

### Set the workspace path

Do not copy `/home/user/ros2_ws` from the original project's shell
script. That path belongs to the original author's machine. On this
laptop, use:

``` bash
export ROS2_WS_PATH="$HOME/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2"
cd "$ROS2_WS_PATH"
```

If the repository is cloned somewhere else, change `ROS2_WS_PATH` to
that actual directory.

## 5. First-time setup

### 5.1 Install ROS 2 and basic tools

This project expects Ubuntu 22.04 with ROS 2 Humble installed and
sourced. If ROS 2 Humble is not installed, follow the official ROS 2
Humble installation guide before continuing.

Install common build and inspection tools:

``` bash
sudo apt update
sudo apt install -y \
  python3-pip \
  python3-venv \
  python3-colcon-common-extensions \
  python3-rosdep \
  git \
  ros-humble-rqt-image-view \
  ros-humble-cv-bridge \
  ros-humble-teleop-twist-keyboard
```

The DeepMind Bot simulation also requires the Gazebo Classic and
ROS/Gazebo dependencies used by the repository. Install any missing
dependencies indicated by `rosdep` or by the package build errors. Do
not assume that a successful `advanced_perception` build alone means the
simulator dependencies are installed.

### 5.2 Clone the repository

If starting on a new machine:

``` bash
mkdir -p ~/human_pose_estimation_ws
cd ~/human_pose_estimation_ws

git clone https://github.com/AyushGarg76/Human-Pose-Estimation-ROS2.git

cd Human-Pose-Estimation-using-YOLOv8-and-ROS2
```

If the repository is already present, do not clone it again. Just `cd`
into the existing directory.

### 5.3 Check the model file and packages

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

find src -name 'yolov8n-pose.pt'
find src -name package.xml
```

The pose model should be present under:

``` text
src/advanced_perception/data/yolov8n-pose.pt
```

If it is missing, obtain the model file from the project's original
repository/release or the official Ultralytics model source and place it
in that directory. Do not create an empty placeholder file.

Check that the expected ROS packages are discoverable after building:

``` bash
source /opt/ros/humble/setup.bash
ros2 pkg list | grep -E 'deepmind_bot|advanced_perception|custom_msgs'
```

The pose-estimation source imports `custom_msgs.msg.PoseKeypoint` and
`custom_msgs.msg.PoseResult`. Therefore, the `custom_msgs` package must
exist in the workspace or be installed in the sourced ROS environment.

### 5.4 Create and activate the Python virtual environment

From the repository root:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

python3 -m venv --system-site-packages .venv
source .venv/bin/activate

python -m pip install --upgrade pip setuptools wheel
```

`--system-site-packages` allows the virtual environment to see ROS
Python packages installed through apt, such as `rclpy` and `cv_bridge`,
where available.

Install the Python dependencies used by the perception node:

``` bash
python -m pip install ultralytics
```

Install PyTorch using the official PyTorch installation selector for the
target machine's operating system and CUDA configuration. Avoid blindly
copying a CUDA wheel command from another computer.

Verify the environment:

``` bash
which python3
python3 -c "import sys; print(sys.executable)"
python3 -c "import rclpy; print('rclpy OK')"
python3 -c "import cv_bridge; print('cv_bridge OK')"
python3 -c "import torch; print('PyTorch:', torch.__version__); print('CUDA available:', torch.cuda.is_available())"
python3 -c "from ultralytics import YOLO; print('Ultralytics OK')"
```

The Python executable should point inside this project's `.venv`
directory. If `rclpy` or `cv_bridge` cannot be imported, check the ROS
installation and virtual-environment creation before proceeding.

### 5.5 Check machine-specific absolute paths

The original repository contains paths intended for its author's
machine, such as `/home/user/ros2_ws`. These must not be copied
unchanged.

Inspect the pose-estimation model path:

``` bash
grep -nE 'YOLO\\(|\\.pt|image_raw|create_publisher' \
  src/advanced_perception/advanced_perception/pose_estimation.py
```

The model path must resolve to the actual file on this machine. A
machine-independent option inside `pose_estimation.py` is to build the
path relative to the Python source file, for example:

``` python
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = PACKAGE_DIR / "data" / "yolov8n-pose.pt"

self.model = YOLO(str(MODEL_PATH))
```

Use this only after checking the actual package layout. If retaining an
absolute path instead, replace it with the full path under your own
`$HOME`, not `/home/user`.

Also inspect the original simulation helper script before using it:

``` bash
cat src/deepmind_bot/scripts/start_deepmindbot_perception1.sh
```

The original script hard-codes `/home/user/ros2_ws` and removes
`/home/user/.ros`. Do **not** run that script unchanged on this laptop.
The manual launch procedure in Section 6 avoids those machine-specific
lines.

### 5.6 Install workspace dependencies and build

From the workspace root:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source .venv/bin/activate

rosdep update
rosdep install --from-paths src --ignore-src -r -y
```

Build the workspace:

``` bash
colcon build --symlink-install
```

If only the perception package needs rebuilding after a Python source
change:

``` bash
rm -rf build/advanced_perception install/advanced_perception

source /opt/ros/humble/setup.bash
source .venv/bin/activate

colcon build --packages-select advanced_perception --symlink-install
```

After building, source the workspace:

``` bash
source install/setup.bash
```

> **Python entry-point note:** On the development machine, the generated
> `ros2 run advanced_perception pose_estimation_node` launcher used
> `/usr/bin/python3`, which could not import `ultralytics`, even though
> the activated `.venv` could. Running the source file directly with the
> activated virtual-environment interpreter worked. Therefore, the
> verified command in this checkpoint is
> `python3 src/advanced_perception/advanced_perception/pose_estimation.py`
> (Section 7). Do not assume `ros2 run` is fixed until its launcher uses
> the intended interpreter and the command has been tested.

## 6. Start the simulation

Open **Terminal 1**.

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash

export ROS2_WS_PATH="$HOME/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2"

# Gazebo Classic environment
source /usr/share/gazebo/setup.sh

# Source this workspace's built ROS 2 packages
source "$ROS2_WS_PATH/install/setup.bash"

ros2 launch deepmind_bot_gazebo main_perception1.launch.xml
```

Wait for Gazebo to open and for the robot to spawn. The launch file used
at the working checkpoint is:

``` text
src/deepmind_bot/deepmind_bot_gazebo/launch/main_perception1.launch.xml
```

It starts the `perception1.world`, spawns `deepmind_robot1`, and
includes the robot control launch.

### Confirm that the simulation is alive

Open **Terminal 2** and source the same environment:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash
```

Then run:

``` bash
ros2 pkg list | grep deepmind_bot
ros2 topic list
```

Expected package names include:

``` text
deepmind_bot_description
deepmind_bot_gazebo
deepmind_bot_navigation
deepmind_bot_trajectory_sender
```

Expected simulation topics include `/clock`, `/cmd_vel`, `/odom`, `/tf`,
`/tf_static`, and camera topics such as:

``` text
/deepmind_robot1/deepmind_robot1_camera/image_raw
/deepmind_robot1/deepmind_robot1_camera/camera_info
```

The exact topic list can vary with the launch and package version.

## 7. Start YOLOv8 pose estimation

Keep the simulation running in Terminal 1.

Open **Terminal 3**:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source .venv/bin/activate
source install/setup.bash

python3 src/advanced_perception/advanced_perception/pose_estimation.py
```

The working checkpoint produced startup messages similar to:

``` text
[INFO] [pose_estimation_node]: YOLOv8 loaded. Device: 0
[INFO] [pose_estimation_node]: Human Pose Estimation Node Started
```

`Device: 0` indicates that the node selected CUDA device 0 in the
observed run. Confirm GPU availability independently with:

``` bash
python3 -c "import torch; print(torch.cuda.is_available())"
```

Keep this terminal running. The node subscribes to the robot RGB image
topic and publishes the pose message and annotated image.

## 8. View the camera and pose output

Open **Terminal 4**:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source .venv/bin/activate
source install/setup.bash

ros2 run rqt_image_view rqt_image_view
```

In the RQT Image View window, select:

``` text
/pose_estimation_result
```

This is the annotated output image published by the pose-estimation
node.

To view the raw robot camera, select:

``` text
/deepmind_robot1/deepmind_robot1_camera/image_raw
```

If the topic is not visible, check that the simulation and
pose-estimation node are still running, then inspect the topics with
`ros2 topic list`.

## 9. Move the robot with keyboard teleoperation

Open another terminal:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source install/setup.bash

ros2 run teleop_twist_keyboard teleop_twist_keyboard
```

Use the keys shown in the teleoperation terminal. In the standard
`teleop_twist_keyboard` layout, `i` moves forward, `,` moves backward,
`j` rotates left, and `l` rotates right. The terminal displays the
active key mapping.

The observed `j` key successfully rotated the robot in the current
simulation.

**Safety:** This is a velocity-command interface. Keep the simulation
visible, use small movements, and release the key/stop command before
leaving the robot unattended. If the robot continues moving
unexpectedly, stop the teleoperation process with `Ctrl+C` and inspect
the command publisher.

## 10. Useful ROS 2 topics and checks

### Main topics observed in the working simulation

  -------------------------------------------------------------------------------------------
  Topic                                                   Purpose
  ------------------------------------------------------- -----------------------------------
  `/deepmind_robot1/deepmind_robot1_camera/image_raw`     RGB camera input to YOLOv8

  `/deepmind_robot1/deepmind_robot1_camera/camera_info`   RGB camera calibration

  `/deepmind_robot1_depth_sensor/depth/image_raw`         Depth image (3D localization
                                                          integration pending)

  `/deepmind_robot1_depth_sensor/depth/camera_info`       Depth camera calibration

  `/deepmind_robot1_depth_sensor/points`                  Point cloud (integration pending)

  `/yolov8_pose_results`                                  Custom `PoseResult` message with
                                                          keypoints

  `/pose_estimation_result`                               Annotated image

  `/cmd_vel`                                              Robot velocity command

  `/odom`                                                 Robot odometry

  `/tf`, `/tf_static`                                     Coordinate transforms
  -------------------------------------------------------------------------------------------

### Check available topics

``` bash
ros2 topic list
ros2 topic list | grep -E 'camera|image|pose|cmd_vel|odom|depth'
```

### Check the pose publisher

``` bash
ros2 topic info /yolov8_pose_results
ros2 topic echo /yolov8_pose_results --once
```

The observed message type is:

``` text
custom_msgs/msg/PoseResult
```

The message includes a header and a list of keypoints. Each keypoint
includes:

-   `id`: keypoint index
-   `x`: horizontal image coordinate in pixels
-   `y`: vertical image coordinate in pixels
-   `confidence`: model confidence for that keypoint

The observed output contained 17 keypoints, corresponding to the common
YOLOv8 COCO pose layout.

### Check publishing rates

``` bash
ros2 topic hz /deepmind_robot1/deepmind_robot1_camera/image_raw
ros2 topic hz /yolov8_pose_results
ros2 topic hz /pose_estimation_result
```

At the working checkpoint, the RGB camera topic was observed at roughly
230--240 Hz, the pose results around 48--58 Hz, and the annotated image
around 83.5 Hz. These are observations from one run, not guaranteed
rates or performance targets.

### Inspect the message definition

If `custom_msgs` is available:

``` bash
ros2 interface show custom_msgs/msg/PoseResult
ros2 interface show custom_msgs/msg/PoseKeypoint
```

## 11. Restart after a crash or reboot

A reboot does not normally require cloning the repository or rebuilding
everything. First check that the source tree, model, and virtual
environment still exist.

### 11.1 Open Terminal 1 --- start the robot simulation

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash

ros2 launch deepmind_bot_gazebo main_perception1.launch.xml
```

### 11.2 Open Terminal 2 --- start pose estimation

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source .venv/bin/activate
source install/setup.bash

python3 src/advanced_perception/advanced_perception/pose_estimation.py
```

### 11.3 Open Terminal 3 --- view the annotated image

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2

source /opt/ros/humble/setup.bash
source .venv/bin/activate
source install/setup.bash

ros2 run rqt_image_view rqt_image_view
```

Select `/pose_estimation_result`.

### 11.4 Open Terminal 4 --- teleoperate (optional)

``` bash
source /opt/ros/humble/setup.bash
source install/setup.bash

ros2 run teleop_twist_keyboard teleop_twist_keyboard
```

### 11.5 Quick health check

``` bash
ros2 pkg list | grep -E 'deepmind_bot|advanced_perception|custom_msgs'
ros2 topic list | grep -E 'camera|pose|cmd_vel|odom'
ros2 topic info /yolov8_pose_results
```

If the packages are missing after sourcing, rebuild the workspace as
described in Section 5.6.

## 12. Troubleshooting

### A. `Package 'deepmind_bot_gazebo' not found`

Check that the workspace has been built and sourced:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash

ros2 pkg list | grep deepmind_bot
```

If the package is still missing:

``` bash
colcon build --symlink-install
source install/setup.bash
```

### B. `ModuleNotFoundError: No module named 'ultralytics'`

Activate the project virtual environment and test the import:

``` bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source .venv/bin/activate

which python3
python3 -c "import ultralytics; print('Ultralytics OK')"
```

If it is genuinely missing:

``` bash
python3 -m pip install ultralytics
```

Run the node with the same activated interpreter using the direct Python
command in Section 7.

### C. `ModuleNotFoundError: No module named 'rclpy'` or `cv_bridge`

Source ROS before activating the environment:

``` bash
source /opt/ros/humble/setup.bash
source .venv/bin/activate

python3 -c "import rclpy; import cv_bridge; print('ROS Python imports OK')"
```

If imports still fail, recreate the environment with
`--system-site-packages` only after confirming the ROS apt packages are
installed. Do not delete the existing environment until you are sure you
can recreate its PyTorch/CUDA setup.

### D. `SyntaxError: unterminated string literal`

Check the actual source file, not only the generated file under
`build/`:

``` bash
nl -ba src/advanced_perception/advanced_perception/pose_estimation.py | head -50
python3 -m py_compile src/advanced_perception/advanced_perception/pose_estimation.py
```

Fix the syntax error in `src/`, then rebuild the package:

``` bash
rm -rf build/advanced_perception install/advanced_perception
colcon build --packages-select advanced_perception --symlink-install
source install/setup.bash
```

### E. `ros2 run ...` fails to import Ultralytics although the venv import works

This occurred on the development machine because the generated
console-script launcher had a system Python shebang
(`#!/usr/bin/python3`), while Ultralytics was installed in `.venv`.

Check:

``` bash
head -n 1 install/advanced_perception/lib/advanced_perception/pose_estimation_node
which python3
python3 -c "import ultralytics; print('Ultralytics OK')"
```

For the current verified setup, use:

``` bash
python3 src/advanced_perception/advanced_perception/pose_estimation.py
```

Do not assume that changing `setup.py` alone fixes the interpreter in
the generated launcher. Verify the shebang and test the installed
command after any packaging changes.

### F. Camera topic exists but RQT is blank

Check that the camera is publishing:

``` bash
ros2 topic hz /deepmind_robot1/deepmind_robot1_camera/image_raw
```

Check that the pose node is running and publishing:

``` bash
ros2 topic list | grep pose
ros2 topic hz /pose_estimation_result
```

In RQT, choose the exact topic `/pose_estimation_result`. If the raw
camera works but the annotated image does not, inspect the pose-node
terminal for Python/model errors.

### G. No human keypoints appear

-   Confirm a person is visible in the camera image.
-   Confirm the pose node is running.
-   Check `/yolov8_pose_results` with `ros2 topic echo ... --once`.
-   Check the model file path and model file existence.
-   Remember that a photograph or poster can also be classified as a
    person by a pose model; this is not proof that a live person is
    present.

### H. Robot does not move with teleoperation

Check that the teleoperation node is publishing to the expected command
topic:

``` bash
ros2 topic info /cmd_vel
ros2 topic echo /cmd_vel
```

The simulation's differential-drive controller must be subscribed to the
same command topic. The observed DeepMind Bot simulation subscribed to
`/cmd_vel`. If the topic names differ in another launch configuration,
inspect the active publishers and subscribers rather than remapping
blindly.

### I. Build reports stale or missing install paths

If a package was removed from `install/` while the current shell still
contains its old path in `AMENT_PREFIX_PATH`, open a fresh terminal,
source ROS, and rebuild. For a package-specific clean rebuild:

``` bash
rm -rf build/advanced_perception install/advanced_perception
source /opt/ros/humble/setup.bash
source .venv/bin/activate
colcon build --packages-select advanced_perception --symlink-install
source install/setup.bash
```

## 13. Current limitations and next milestones

### What works now

-   DeepMind Bot simulation in Gazebo.
-   Robot RGB camera stream.
-   Keyboard teleoperation through `/cmd_vel`.
-   YOLOv8 pose-estimation node running with GPU support in the tested
    environment.
-   17 2D keypoints published in `custom_msgs/msg/PoseResult`.
-   Annotated pose image published on `/pose_estimation_result` and
    viewable in RQT.

### What is not implemented yet

-   Robust identity tracking across frames.
-   Selecting and maintaining one target person when multiple people are
    visible.
-   Depth sampling aligned with the detected person/keypoints.
-   3D position estimation in the robot coordinate frame.
-   Human-following velocity controller.
-   Safe stopping when the target is lost.
-   Obstacle avoidance integrated with following behaviour.

### Planned implementation order

1.  Inspect depth image encoding, calibration, and point-cloud topics.
2.  Associate 2D pose detections with depth values.
3.  Estimate the person's 3D position and transform it into the robot
    frame.
4.  Add temporal tracking and target-loss handling.
5.  Implement a conservative velocity controller with a minimum
    following distance.
6.  Test stopping, turning, occlusion, false detections (including
    photographs), and obstacle avoidance in simulation.

------------------------------------------------------------------------

## References

-   Original project repository:
    https://github.com/devingw/Human-Pose-Estimation-using-YOLOv8-and-ROS2
-   ROS 2 Humble documentation: https://docs.ros.org/en/humble/
-   Ultralytics documentation: https://docs.ultralytics.com/
-   Ultralytics COCO pose dataset/keypoint layout:
    https://docs.ultralytics.com/datasets/pose/coco
-   PyTorch installation selector:
    https://pytorch.org/get-started/locally/

## Checkpoint

Last documented working checkpoint: **29 November 2026**.

Before changing the architecture or adding the human-following
controller, first reproduce the simulation and pose-estimation pipeline
using the restart steps in Section 11.
## Pose Model Benchmark (GTX 1650)

Seven pretrained pose models were benchmarked on 248 Gazebo RGB frames (640 × 480), with inference size 640. This measures offline per-image inference performance, not ground-truth pose accuracy.

| Model | Avg. latency | FPS | P95 latency | Mean keypoint confidence |
|---|---:|---:|---:|---:|
| YOLOv8n-Pose | 11.40 ms | 87.74 | 13.24 ms | 0.6970 |
| YOLOv8s-Pose | 21.80 ms | 45.87 | 24.41 ms | 0.7144 |
| YOLOv8m-Pose | 45.70 ms | 21.88 | 48.67 ms | 0.7202 |
| **YOLO11n-Pose** | **9.36 ms** | **106.86** | **11.80 ms** | 0.6955 |
| YOLO11s-Pose | 15.48 ms | 64.13 | 15.92 ms | 0.6991 |
| YOLO11m-Pose | 36.19 ms | 27.63 | 36.69 ms | 0.7098 |
| YOLO11l-Pose | 44.66 ms | 22.39 | 45.19 ms | 0.7078 |

**Provisional selection: YOLO11n-Pose (`yolo11n-pose.pt`)** — highest measured throughput and lowest latency on the GTX 1650. YOLO11s-Pose is retained as a fallback for visual robustness testing.

> Mean keypoint confidence is not a ground-truth accuracy metric. No precision, recall, or pose mAP was measured because the 248-frame set was not annotated. Validate the selected model in the live ROS 2 + Gazebo pipeline before treating this as a final accuracy decision.

Full report: [`benchmark/reports/MODEL_COMPARISON_REPORT.md`](benchmark/reports/MODEL_COMPARISON_REPORT.md)

Figures:
- ![FPS](benchmark/figures/fps_comparison.png)
- ![Latency](benchmark/figures/latency_comparison.png)
- ![Confidence](benchmark/figures/confidence_comparison.png)
- ![GPU memory](benchmark/figures/gpu_memory_comparison.png)

Summary data: [`benchmark/results/combined_model_summary.csv`](benchmark/results/combined_model_summary.csv)

## Model Selection: What Makes a Better Model?

A better model is not necessarily the largest or the one with
the highest FPS. For our human-following robot, we need a balance
between detection reliability, pose accuracy, inference speed,
latency and hardware requirements.

### Evaluation Criteria

| Metric | Meaning | Importance |
|---|---|---|
| Pose mAP | Accuracy of predicted keypoints against ground truth | Very High |
| Precision | How many detected people are actually correct | High |
| Recall | How many actual people are successfully detected | Very High |
| FPS | Number of images processed per second | High |
| Average Latency | Average time required for inference | High |
| P95 Latency | Latency below which 95% of predictions complete | High |
| GPU Memory | GPU resources consumed | Medium |
| Temporal Stability | Consistency of predictions across frames | Very High |

### Our Model Selection

**Selected Model: YOLO11n-Pose**

We selected YOLO11n-Pose as our provisional deployment model.

Reasons:

1. Highest measured throughput: 106.86 FPS.
2. Lowest average inference latency: 9.36 ms.
3. Lowest P95 latency: 11.80 ms.
4. Suitable starting point for real-time inference on our GTX 1650.
5. Leaves computational resources available for depth processing,
   tracking and robot control.

**Alternative: YOLO11s-Pose**

YOLO11s-Pose achieved 64.13 FPS and 15.48 ms average latency.
We retain it as a backup if visual testing demonstrates better
reliability in difficult conditions.

### Important Consideration

Our benchmark measures inference performance, not ground-truth
pose accuracy.

Mean keypoint confidence cannot be treated as model accuracy.
A proper accuracy comparison requires labelled keypoints and
pose evaluation metrics such as OKS-based mAP.

Therefore, YOLO11n is our current performance-based choice.
Final selection will depend on visual validation and real-time
ROS 2 simulation results.

See [Ultralytics pose metrics](https://docs.ultralytics.com/tasks/pose) for ground-truth pose evaluation.
