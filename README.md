# 🤖 Human-Following Robot with Pose Estimation, SLAM & Autonomous Following

![ROS 2 Humble](https://img.shields.io/badge/ROS%202-Humble-22314E?logo=ros&logoColor=white)
![Python 3.10](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![Gazebo Classic 11](https://img.shields.io/badge/Gazebo%20Classic-11-F58113)
![YOLOv8n-Pose](https://img.shields.io/badge/YOLO-v8n--Pose-00A3E0)
![Ubuntu 22.04](https://img.shields.io/badge/Ubuntu-22.04-E95420?logo=ubuntu&logoColor=white)
[![License: MIT (planned)](https://img.shields.io/badge/License-MIT%20(planned)-lightgrey)](#-license-and-acknowledgments)

**A simulated robot that finds a walking person with YOLO pose estimation, follows them around a gallery, and maps the room with SLAM as it goes.**

[Project Demonstration](#-project-demonstration) · [Features](#-features) · [Architecture](#-system-architecture) · [Installation](#-installation) · [Usage](#-usage) · [Configuration](#-configuration) · [Results](#-results) · [Troubleshooting](#-troubleshooting)

---

## 🎬 Project Demonstration

See the full end-to-end demonstration of YOLO pose estimation, human following and live SLAM mapping:

https://github.com/user-attachments/assets/ec5d5220-76db-47a7-be5d-52e5be3953d3


*Full end-to-end project demonstration. If the player doesn't load, [watch the video here](videos/Project_demo_embed.mp4).*

![YOLO pose estimation](images/yolo_pose_estimation_image.gif)

*YOLO pose estimation, from the original project.*

---

## ✨ Features

- 🧍 **Pose estimation:** YOLOv8n-Pose finds people and publishes 17 COCO keypoints for each one. It uses CUDA when available.
- 🚶 **Human following:** the robot turns to face the person and keeps its distance, using the camera and depth image.
- 🛑 **Safe stopping:** it slows and stops for obstacles ahead, stops if it loses the person, and sends a stop command on exit. It does not reverse by default.
- 🗺️ **Live mapping:** SLAM Toolbox builds a 2D map while the robot follows.
- 💾 **Map saving:** one command saves the map as `.pgm` and `.yaml`.
- 🎭 **Animated human:** a Gazebo actor walks a 70 m loop around the gallery in 88 s, at about 0.8 m/s.
- 🖼️ **False-detection filter:** the follower ignores small detections without visible knees, such as portraits.
- ⚡ **NVIDIA support:** the main demo runs Gazebo on an NVIDIA GPU if its driver is loaded.
- 🎮 **Manual control:** drive the robot from the keyboard.
- 📊 **Model benchmark:** seven YOLO pose models compared on a GTX 1650.
- 🧪 **Optional Nav2 mode (experimental):** plans paths around mapped obstacles and turns the robot's head to keep the person in view.

---

## 🧠 System Architecture

This is the main demo, `human_following_slam.launch.py`. It does not use Nav2.

```mermaid
flowchart TD
    subgraph SIM["Gazebo Classic"]
        ACTOR["Walking human"]
        ROBOT["DeepMind Bot"]
    end

    ACTOR -. "seen by the cameras" .-> RGB
    ROBOT --> RGB["RGB camera"]
    ROBOT --> DEPTH["Depth camera"]
    ROBOT --> LIDAR["2D LiDAR"]
    ROBOT --> ODOM["Odometry and TF"]

    RGB --> YOLO["YOLOv8n-Pose"]
    DEPTH -- "synchronised with RGB" --> YOLO
    YOLO -- "/yolov8_pose_results" --> FOLLOW["Direct follower"]
    DEPTH -- "distance" --> FOLLOW
    LIDAR -- "obstacles ahead" --> FOLLOW
    FOLLOW -- "/cmd_vel" --> ROBOT

    LIDAR --> SLAM["SLAM Toolbox"]
    ODOM --> SLAM
    SLAM -- "/map" --> RVIZ["RViz"]
    SLAM -- "/map" --> SAVE["save_map.sh"]
    YOLO -- "/pose_estimation_result" --> RVIZ
```

**How following works**

1. YOLO publishes one `PoseResult` per person. It contains keypoints but no bounding box.
2. The follower builds a box from the confident keypoints. Its centre gives the direction to the person.
3. It finds the matching depth pixel. The two cameras have different fields of view, and the depth image is rotated by 90°.
4. Proportional control sets the turning and forward speeds.
5. The LiDAR limits the forward speed near obstacles.
6. With no new detection, the robot stops driving after 0.5 s and stops turning after 2 s.

<details>
<summary><b>📷 Robot sensors</b></summary>

Defined in [`sensors.xacro`](src/deepmind_bot/deepmind_bot_description/robot/sensors.xacro).

| Sensor | Configuration | Rate seen in the demo |
|---|---|---|
| RGB camera | 640 × 480, 80° horizontal field of view | about 225 Hz (`update_rate` is set to 24, but has no effect where it is in the file) |
| Depth camera | 640 × 480, range 0.01–2.0 m, rotated by 90°, about 49° side to side | about 5 Hz |
| 2D LiDAR | 200 rays over 252°, range 0.1–30 m | 100 Hz |

YOLO waits for matching RGB and depth images, so the depth camera limits it to **about 5 frames per second**. Its own speed is not the limit (see [Results](#-results)).

</details>

<details>
<summary><b>📡 Main ROS topics</b></summary>

| Topic | Purpose |
|---|---|
| `/deepmind_robot1/deepmind_robot1_camera/image_raw` | RGB image |
| `/deepmind_robot1/deepmind_robot1_camera/camera_info` | RGB calibration |
| `/deepmind_robot1_depth_sensor/depth/image_raw` | Depth image |
| `/deepmind_robot1_depth_sensor/depth/camera_info` | Depth calibration |
| `/deepmind_robot1_depth_sensor/points` | Point cloud (not used for following) |
| `/deepmind_robot1/laser_scan` | LiDAR, used by SLAM and for stopping at obstacles |
| `/yolov8_pose_results` | `custom_msgs/msg/PoseResult`, one message per person |
| `/pose_estimation_result` | Camera image with the detections drawn on it |
| `/cmd_vel` | Robot velocity. It has **no** robot namespace |
| `/odom` | Odometry, `deepmind_robot1_odom` → `deepmind_robot1_base_link` |
| `/map` | Map from SLAM Toolbox |
| `/tf`, `/tf_static` | Coordinate transforms. SLAM adds `map` → `deepmind_robot1_odom` |

Each `PoseResult` has a header and a list of keypoints. Each keypoint has:

| Field | Meaning |
|---|---|
| `id` | COCO keypoint number, 0–16 |
| `x`, `y` | Position in **image pixels**, not metres |
| `confidence` | The model's confidence in that keypoint |

```bash
ros2 topic list
ros2 topic info /yolov8_pose_results
ros2 topic echo /yolov8_pose_results --once
ros2 topic hz /pose_estimation_result
ros2 interface show custom_msgs/msg/PoseResult
```

</details>

---

## 🧰 Tech Stack

| Component | Technology |
|---|---|
| Operating system | Ubuntu 22.04 |
| Middleware | ROS 2 Humble |
| Simulator | Gazebo Classic 11 (tested with 11.14) |
| Robot | DeepMind Bot (`deepmind_robot1`), differential drive, with a turning head |
| Sensors | RGB camera, depth camera, 2D LiDAR |
| Pose model | `yolov8n-pose.pt`, image size 416, confidence 0.35 |
| Inference | Ultralytics 8.4.220 and PyTorch 2.10.0 (CUDA 12.8) |
| Following | Proportional control in Python (`rclpy`) |
| Mapping | SLAM Toolbox 2.6.10, online asynchronous mode, 5 cm resolution |
| Map saving | `map_saver_cli` from `nav2_map_server` |
| Visualisation | RViz 2, RQT Image View |
| Optional navigation | Nav2 1.1.20 with the DWB controller and NavFn planner |
| Tested GPU | NVIDIA GeForce GTX 1650 Laptop (4 GB) |

---

## 📁 Project Structure

| Package | Purpose |
|---|---|
| [`human_follower`](src/human_follower) | Follower nodes, demo launch files and map saving |
| [`advanced_perception`](src/advanced_perception) | YOLO pose estimation |
| [`custom_msgs`](src/custom_msgs) | `PoseResult`, `PoseKeypoint` and other messages |
| [`deepmind_bot_gazebo`](src/deepmind_bot/deepmind_bot_gazebo) | Gazebo worlds, models and launch files |
| [`deepmind_bot_description`](src/deepmind_bot/deepmind_bot_description) | Robot model, sensors and controllers |
| [`deepmind_bot_navigation`](src/deepmind_bot/deepmind_bot_navigation) | SLAM, Nav2 and older Cartographer settings |
| [`deepmind_bot_trajectory_sender`](src/deepmind_bot/deepmind_bot_trajectory_sender) | Example scripts for the head, arm and gripper |

<details>
<summary><b>🌳 Directory tree</b></summary>

```text
.
├── benchmark/                                # YOLO benchmark: scripts, frames, results, figures, reports
├── images/                                   # README images
├── models/                                   # Extra YOLO11n-Pose weights
└── src/
    ├── yolo_pose_estimation.rviz             # RViz layout for the static demo
    ├── advanced_perception/
    │   ├── advanced_perception/
    │   │   └── pose_estimation.py            # YOLO node: keypoints, joint angles, annotated image
    │   └── data/
    │       └── yolov8n-pose.pt               # The model the node loads
    ├── custom_msgs/
    │   └── msg/
    │       ├── PoseResult.msg                # Header and list of keypoints
    │       └── PoseKeypoint.msg              # id, x, y, confidence
    ├── human_follower/
    │   ├── human_follower/
    │   │   ├── follower_node.py              # Direct follower (main demo)
    │   │   └── nav2_follower_node.py         # Nav2 follower (optional)
    │   ├── launch/
    │   │   ├── human_following_slam.launch.py   # Main demo: following and SLAM
    │   │   ├── human_following_full.launch.py   # Following only, limited to 0.5 m/s
    │   │   └── human_following_nav2.launch.py   # Optional Nav2 mode
    │   ├── rviz/                             # RViz layouts for direct following
    │   └── scripts/
    │       └── save_map.sh                   # Saves the SLAM map
    └── deepmind_bot/
        ├── deepmind_bot_description/
        │   ├── config/                       # Head and arm controllers
        │   ├── launch/                       # Robot state publisher, controllers, RViz
        │   └── robot/
        │       ├── deepmind_bot.xacro        # Main robot model
        │       ├── deepmind_bot.gazebo       # Differential-drive plugin
        │       └── sensors.xacro             # Cameras and LiDAR
        ├── deepmind_bot_gazebo/
        │   ├── launch/
        │   │   ├── main_perception1.launch.xml       # Static people
        │   │   └── main_human_following.launch.xml   # Walking human, robot and controllers
        │   ├── models/                       # Gallery, paintings and people
        │   └── worlds/
        │       ├── perception1.world         # Gallery with two static people
        │       └── human_following.world     # Gallery with the walking human
        ├── deepmind_bot_navigation/
        │   ├── config/
        │   │   ├── slam_toolbox_params.yaml          # SLAM settings
        │   │   ├── nav2_human_following_params.yaml  # Nav2 settings (optional mode)
        │   │   ├── human_following_bt.xml            # Nav2 behaviour tree (optional mode)
        │   │   └── cartographer.lua                  # Older Cartographer settings
        │   ├── launch/
        │   │   └── slam_human_following.launch.py    # SLAM Toolbox only
        │   ├── maps/                         # Maps of a different world (modern_flat)
        │   └── rviz/                         # RViz layouts, including the Nav2 mode
        └── deepmind_bot_trajectory_sender/
            └── scripts/                      # Head, arm and gripper examples
```

</details>

<details>
<summary><b>🌍 Other Gazebo worlds</b></summary>

- `perception2.world` (`main_perception2.launch.xml`) has all its models, but has not been tested recently.
- `room.world`, `room_party.world`, `modern_flat.world`, `modern_flat_gazebolights.world` and `simple.world` use models that are **not in this repository**. Their launch files, including `main.launch.xml` and `main_arm.launch.xml`, will not work fully without them.

</details>

---

## 📋 Prerequisites

| Requirement | Notes |
|---|---|
| **Ubuntu 22.04** | The platform for ROS 2 Humble |
| **ROS 2 Humble** | Desktop version. Follow the [official guide](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html) |
| **Gazebo Classic 11** | Installed below. The newer Gazebo (Fortress, Harmonic) will **not** work |
| **Python 3.10** | Included with Ubuntu 22.04 |
| **NVIDIA GPU** | Recommended. YOLO falls back to the CPU, which has not been tested here |

**Use these folder names.** The code looks for the YOLO model, and the launch files look for `.venv`, in this exact place:

```text
~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
```

<details>
<summary><b>What the Python code uses</b></summary>

| Source | Packages |
|---|---|
| Virtual environment (pip) | `ultralytics`, `torch`, `numpy`, `opencv-python` |
| ROS 2 (apt) | `rclpy`, `cv_bridge`, `message_filters`, `sensor_msgs`, `geometry_msgs` |
| ROS 2, Nav2 mode only | `nav2_msgs`, `nav_msgs`, `action_msgs`, `tf2_ros`, `trajectory_msgs`, `visualization_msgs` |
| This repository | `custom_msgs` |

Keep **NumPy below version 2**. Humble's `cv_bridge` is built for NumPy 1.

</details>

---

## 📦 Installation

### 1. Install the system packages

Some packages in this repository do not list all their dependencies, so `rosdep` alone is not enough.

```bash
sudo apt update
sudo apt install -y \
  git python3-pip python3-venv python3-rosdep python3-colcon-common-extensions \
  ros-humble-desktop \
  ros-humble-gazebo-ros-pkgs \
  ros-humble-gazebo-ros2-control \
  ros-humble-ros2-control \
  ros-humble-ros2-controllers \
  ros-humble-xacro \
  ros-humble-cv-bridge \
  ros-humble-message-filters \
  ros-humble-slam-toolbox \
  ros-humble-nav2-map-server \
  ros-humble-cartographer-ros \
  ros-humble-rqt-image-view \
  ros-humble-teleop-twist-keyboard
```

Cartographer is needed to build `deepmind_bot_navigation`, even though the main demo uses SLAM Toolbox.

For the optional Nav2 mode, also run:

```bash
sudo apt install -y ros-humble-navigation2 ros-humble-nav2-bringup
```

### 2. Clone the repository

The last part of the `git clone` command sets the folder name the code needs.

```bash
mkdir -p ~/human_pose_estimation_ws
cd ~/human_pose_estimation_ws
git clone https://github.com/AyushGarg76/Human-Pose-Estimation-ROS2.git Human-Pose-Estimation-using-YOLOv8-and-ROS2
cd Human-Pose-Estimation-using-YOLOv8-and-ROS2
```

### 3. Install the ROS dependencies

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
[ -f /etc/ros/rosdep/sources.list.d/20-default.list ] || sudo rosdep init
rosdep update
rosdep install --from-paths src --ignore-src -r -y
```

### 4. Install the Python packages

`--system-site-packages` lets the virtual environment use ROS packages such as `rclpy` and `cv_bridge`.

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Next, install PyTorch. This command is for the tested CUDA 12.8 setup. If yours is different, use the [PyTorch selector](https://pytorch.org/get-started/locally/) instead.

```bash
python -m pip install torch==2.10.0 torchvision==0.25.0 --index-url https://download.pytorch.org/whl/cu128
```

Then install the other packages, using the tested versions:

```bash
python -m pip install "ultralytics==8.4.220" "numpy==1.26.4" "opencv-python==4.11.0.86"
```

<details>
<summary><b>Check the Python setup</b></summary>

```bash
which python3
python3 -c "import rclpy, cv_bridge; print('ROS Python packages OK')"
python3 -c "import torch; print('PyTorch:', torch.__version__, '| CUDA:', torch.cuda.is_available())"
python3 -c "import numpy; print('NumPy:', numpy.__version__)"
python3 -c "from ultralytics import YOLO; print('Ultralytics OK')"
```

`which python3` should show a path inside `.venv`.

</details>

### 5. Build and source the workspace

Open a **new terminal**, without `.venv` active:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
colcon build --symlink-install
source install/setup.bash
```

All 7 packages should build. Check that ROS can find them:

```bash
ros2 pkg list | grep -E 'deepmind_bot|advanced_perception|custom_msgs|human_follower'
```

<details>
<summary><b>🔁 When to rebuild</b></summary>

With `--symlink-install`, you usually only need to restart after editing existing Python, launch, world or config files. Rebuild after **adding files**, or after changing a message, `setup.py`, `package.xml` or `CMakeLists.txt`.

To rebuild only the packages used for human following:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
colcon build --symlink-install --packages-select human_follower deepmind_bot_gazebo deepmind_bot_navigation
source install/setup.bash
```

</details>

> [!NOTE]
> Do not run `start_deepmindbot_perception1.sh`. It uses another computer's paths and runs `sudo rm -r /home/user/.ros`.

---

## 🚀 Usage

| Mode | Best for | Walking human | SLAM | Nav2 |
|---|---|:---:|:---:|:---:|
| [A. Static person detection](#a-static-person-detection) | Trying out YOLO | – | – | – |
| **[B. Human following with SLAM](#b-human-following-with-slam)** | **The main demo** | ✅ | ✅ | – |
| [C. Direct following only](#c-direct-following-only) | Following without mapping | ✅ | – | – |
| [D. Following with Nav2](#d-following-with-nav2-experimental) | Experimenting | ✅ | ✅ | ✅ |

Run **one mode at a time**, in a normal terminal. RViz can crash in the terminal of the Snap version of VS Code.

An error from `deepmind_bot_gripper_controller` is expected in every mode. That controller has no settings, and these demos do not need it.

### A. Static Person Detection

The original demo: YOLO finds people who stand still.

```bash
# Terminal 1: Launch the simulation
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash
ros2 launch deepmind_bot_gazebo main_perception1.launch.xml
```

Wait for the robot to appear, then start YOLO:

```bash
# Terminal 2: Start YOLO pose estimation
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source .venv/bin/activate
source install/setup.bash
python3 src/advanced_perception/advanced_perception/pose_estimation.py
```

`YOLOv8 loaded. Device: 0` means that it is using the first CUDA GPU.

```bash
# Terminal 3: View the result
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run rqt_image_view rqt_image_view /pose_estimation_result
```

```bash
# Terminal 4: Drive the robot
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run teleop_twist_keyboard teleop_twist_keyboard
```

**What to expect**

- At first, neither person is clearly in view. One is about 40° to the right and the other about 60° to the left.
- **Turn the robot to see them.** Press `l` to turn right or `j` to turn left, and `k` to stop. `i` drives forward and `,` drives backward.
- YOLO draws a skeleton on each person it finds. The terminal shows keypoints and elbow angles.

> [!CAUTION]
> Gazebo keeps using the last velocity command. Press `k` to stop the robot before you close the keyboard terminal. Do not use keyboard control while a follower is running, because both control `/cmd_vel`.

<details>
<summary><b>View it in RViz instead</b></summary>

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash
rviz2 -d src/yolo_pose_estimation.rviz
```

</details>

### B. Human Following with SLAM

**The main demo.** One command starts Gazebo, the robot, SLAM, YOLO, the follower and RViz.

```bash
# Terminal 1: Launch everything
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash
ros2 launch human_follower human_following_slam.launch.py
```

You do not need to activate `.venv`. The launch file uses it for YOLO.

**What to expect**

1. The **Gazebo window opens about 8 s after** everything else. This is intentional (see [Troubleshooting](#-troubleshooting)).
2. The human starts out of view and walks in front of the robot after about 8 s of simulation time.
3. The robot follows, and the map grows in RViz.
4. One loop takes 88 s. The route crosses the room between the benches and at both ends.

**Save the map**

Wait for one full loop (about 100 s after launch) and keep the demo running:

```bash
# Terminal 2: Save the map
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run human_follower save_map.sh my_map
```

This creates `my_map.pgm` and `my_map.yaml` in the current folder. You can also give a path, as long as the folder exists. The default name is `gallery_map`.

> [!IMPORTANT]
> Saving with the same name **overwrites** the old map.

<details>
<summary><b>More launch options</b></summary>

Run these in a terminal set up like Terminal 1:

```bash
# Run without the Gazebo and RViz windows
ros2 launch human_follower human_following_slam.launch.py gui:=false rviz:=false

# Use the system's default GPU for Gazebo
ros2 launch human_follower human_following_slam.launch.py gazebo_nvidia:=false

# Keep a longer distance (it must stay below 2.0 m)
ros2 launch human_follower human_following_slam.launch.py follow_distance:=1.7

# List all the options
ros2 launch human_follower human_following_slam.launch.py --show-args
```

With `follow_distance:=1.7`, the top speed is only 0.6 m/s, so the robot cannot keep up with the human. Add `kp_linear:=3.4` to bring it back to 1.0 m/s. This setting has not been tested. See [Configuration](#-configuration) for why both matter.

To check that Gazebo is using the NVIDIA GPU, run `nvidia-smi` while the demo is running. It should list `gzserver` and, once the window is open, `gzclient`.

To save a map without the script:

```bash
ros2 run nav2_map_server map_saver_cli -t /map -f my_map --ros-args -p save_map_timeout:=10.0
```

</details>

### C. Direct Following Only

The simpler mode, without SLAM:

```bash
# Terminal 1: Launch the simulation, YOLO, follower and RViz
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash
ros2 launch human_follower human_following_full.launch.py
```

> [!WARNING]
> **This mode cannot keep up on the current route.** It drives at 0.5 m/s at most, but the human walks at about 0.8 m/s. In a 98 s test, it fell up to 10 m behind and lost the human twice. Raising `max_linear_speed` does not help, because `kp_linear` also limits the speed and this launch file has no option for it. For reliable following, use [mode B](#b-human-following-with-slam).

It also opens the Gazebo window straight away and has no `gazebo_nvidia` option.

### D. Following with Nav2 (Experimental)

This optional mode adds Nav2 path planning and turns the robot's head to keep the person in view. If Nav2 fails or the person is within 1 m, it switches to direct control.

<details>
<summary><b>Launch command and warnings</b></summary>

It needs the Nav2 packages from [step 1 of the installation](#1-install-the-system-packages).

```bash
# Terminal 1: Launch everything, including Nav2
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
source install/setup.bash
ros2 launch human_follower human_following_nav2.launch.py
```

To use direct control only, add `use_nav2:=false`.

- It was tested on an **earlier, smaller route**, but not on the current one.
- **Nav2 cannot see the human**, so it may plan a path through them. The only protection is the switch to direct control within 1 m.
- `ros2 run` cannot start `nav2_follower_node.py`. Use the launch file.

</details>

<details>
<summary><b>🔄 After a reboot or crash</b></summary>

You do not need to clone or rebuild. Open a new terminal, use the commands for the mode you want, and run this if something seems wrong:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 pkg list | grep -E 'deepmind_bot|advanced_perception|custom_msgs|human_follower'
ros2 topic list | grep -E 'camera|pose|cmd_vel|odom|laser_scan|map'
ros2 topic info /yolov8_pose_results
```

The topic commands need a demo to be running.

</details>

---

## 🔧 Configuration

### Launch options

Set these with `name:=value`. A dash means the launch file has no such option.

| Option | SLAM (B) | Direct (C) | Nav2 (D) | Meaning |
|---|:---:|:---:|:---:|---|
| `follow_distance` | 1.5 | 1.5 | 1.5 | Distance to keep (m). **Must be below 2.0** |
| `max_linear_speed` | 1.0 | 0.5 | 0.5 | Top speed in direct control (m/s) |
| `kp_linear` | 2.0 | – | – | Speed for each metre of distance error |
| `max_angular_speed` | 1.0 | 1.0 | 1.0 | Top turning speed in direct control (rad/s) |
| `lost_timeout` | 2.0 | 2.0 | 2.0 | Time without a detection before the person counts as lost (s) |
| `gui` | true | true | true | Show the Gazebo window |
| `rviz` | true | true | true | Start RViz |
| `gazebo_nvidia` | automatic | – | – | Run Gazebo on the NVIDIA GPU. On if the driver is loaded |
| `yolo_python` | `.venv` | `.venv` | `.venv` | Python used to run YOLO |
| `use_nav2` | – | – | true | Use Nav2, or direct control only |
| `close_distance` | – | – | 1.0 | Use direct control when closer than this (m) |
| `goal_update_rate` | – | – | 3.0 | Nav2 goal updates per second (2–5) |
| `nav2_params_file` | – | – | [file](src/deepmind_bot/deepmind_bot_navigation/config/nav2_human_following_params.yaml) | Nav2 settings |

> [!TIP]
> **Both speed settings matter.** Depth readings stop at 2.0 m, so the top speed is the lower of `max_linear_speed` and `kp_linear × (2.0 − follow_distance)`. In the main demo, that is `2.0 × 0.5 = 1.0 m/s`.

<details>
<summary><b>Other follower parameters</b></summary>

These have no launch option. To change one, add it to the follower's `parameters` in the launch file. The defaults are in [`follower_node.py`](src/human_follower/human_follower/follower_node.py).

| Parameter | Default | Meaning |
|---|---|---|
| `kp_linear` | 1.0 | Default in the node. The main demo sets it to 2.0 |
| `kp_angular` | 1.5 | How strongly the robot turns towards the person |
| `max_reverse_speed` | 0.0 | Reverse speed (m/s). **Reversing is blind.** In testing, the robot hit a bench and spun out of control |
| `min_keypoint_confidence` | 0.35 | Minimum confidence for a keypoint to be used |
| `drive_timeout` | 0.5 | Stop driving after this long without a detection (s) |
| `obstacle_stop_distance` | 0.4 | Stop this far from obstacles, measured from the LiDAR (m). 0 turns it off |
| `depth_max_range` | 2.0 | Must match the depth camera's `far` value in `sensors.xacro` |
| `depth_rotated` | true | The depth image is rotated by 90° |

For example, in [`human_following_slam.launch.py`](src/human_follower/launch/human_following_slam.launch.py):

```python
parameters=[{'use_sim_time': True, **parameters, 'kp_angular': 1.2}],
```

The Nav2 follower has more parameters, such as `wall_clearance` and `track_with_head`. See [`nav2_follower_node.py`](src/human_follower/human_follower/nav2_follower_node.py).

</details>

### SLAM

Edit [`slam_toolbox_params.yaml`](src/deepmind_bot/deepmind_bot_navigation/config/slam_toolbox_params.yaml). These are the main settings:

```yaml
scan_topic: /deepmind_robot1/laser_scan
odom_frame: deepmind_robot1_odom
base_frame: deepmind_robot1_base_link
resolution: 0.05              # Map cell size (m)
min_laser_range: 0.3          # Ignores the LiDAR seeing the robot itself
max_laser_range: 20.0
minimum_travel_distance: 0.2  # Add a scan after this much movement (m)
minimum_travel_heading: 0.2   # or this much turning (rad)
map_update_interval: 1.0      # Seconds between map updates
```

### YOLO model

[`pose_estimation.py`](src/advanced_perception/advanced_perception/pose_estimation.py) sets the model path, `imgsz=416` and `conf=0.35`. There are no launch options for them.

> [!NOTE]
> **The robot still uses YOLOv8n-Pose.** YOLO11n-Pose was the fastest in the [benchmark](#-results) and is the planned replacement, but it has not been tested on the robot.

<details>
<summary><b>Try YOLO11n-Pose</b></summary>

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
cp models/yolo11n-pose.pt src/advanced_perception/data/
sed -i 's/yolov8n-pose\.pt/yolo11n-pose.pt/' src/advanced_perception/advanced_perception/pose_estimation.py
grep -n 'pose\.pt' src/advanced_perception/advanced_perception/pose_estimation.py
```

Restart the demo afterwards. The startup message will still say "YOLOv8", because that text is fixed in the code. To switch back:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
sed -i 's/yolo11n-pose\.pt/yolov8n-pose.pt/' src/advanced_perception/advanced_perception/pose_estimation.py
```

</details>

### Human's route

The human's waypoints are in [`human_following.world`](src/deepmind_bot/deepmind_bot_gazebo/worlds/human_following.world). If you change them:

- Keep the route clear of the three benches. The direct follower stops at obstacles but cannot drive around them.
- Keep the waypoints evenly spaced, so the walking speed stays constant.
- Do not use `delay_start`. Gazebo repeats the delay every loop and first puts the human on a bench.

---

## 📊 Results

### Following and SLAM

These are **single simulation runs, not averages**. They were compared with the true positions from Gazebo. Distances are between the centres of the robot and the human, so they are larger than `follow_distance`, which is measured from the camera to the person's body.

| Measurement | SLAM demo (B) | Nav2 mode (D), earlier route |
|---|---:|---:|
| Test length | 190 s (about 2 loops) | 285 s (about 9 shorter loops) |
| Human in the camera's view | 92 of 96 samples* | 286 of 286 samples |
| Human lost after first being found | 0 times | 0 times |
| Median distance | 2.25 m | 2.7 m |
| Largest distance | 2.9 m | 4.1 m |
| Largest SLAM correction (`map` → `odom`) | 3.4 cm | 6.5 cm |

\* The other 4 samples were before the human first walked into view.

**The map:** a map saved after about one loop was compared with the room. All the open floor was mapped, with no false obstacles. All four walls and all three benches were there.

**GPU use:** in a separate test of about 2 minutes, Gazebo and YOLO ran together on the GTX 1650. They used about 21% of the GPU, total GPU memory use was 508 MB of 4 GB, and the simulation ran in real time.

> [!NOTE]
> The SLAM correction looks better here than it would on a real robot. The simulated odometry appears to use Gazebo's exact robot position (it starts at the robot's true position in the world), while real wheels slip.

### YOLO pose model benchmark

Seven pretrained models were tested on a GTX 1650 with **248 Gazebo images** (640 × 480). The inference size was 640, the batch size 1 and the confidence threshold 0.25.

| Model | Average latency | P95 latency | FPS | Mean keypoint confidence | Peak GPU memory |
|---|---:|---:|---:|---:|---:|
| YOLOv8n-Pose *(used by the robot)* | 11.40 ms | 13.24 ms | 87.74 | 0.6970 | 27.88 MB |
| YOLOv8s-Pose | 21.80 ms | 24.41 ms | 45.87 | 0.7144 | 71.35 MB |
| YOLOv8m-Pose | 45.70 ms | 48.67 ms | 21.88 | 0.7202 | 147.60 MB |
| **YOLO11n-Pose** *(fastest)* | **9.36 ms** | **11.80 ms** | **106.86** | 0.6955 | 60.85 MB |
| YOLO11s-Pose | 15.48 ms | 15.92 ms | 64.13 | 0.6991 | 101.58 MB |
| YOLO11m-Pose | 36.19 ms | 36.69 ms | 27.63 | 0.7098 | 172.33 MB |
| YOLO11l-Pose | 44.66 ms | 45.19 ms | 22.39 | 0.7078 | 201.82 MB |

> [!IMPORTANT]
> **This benchmark measures speed, not accuracy.** The images have no labels, so precision, recall and pose mAP could not be measured. Keypoint confidence is not accuracy. The robot also uses different settings (size 416, confidence 0.35) and runs at about 5 frames per second, limited by the depth camera.

| Frames per second | Latency |
|:---:|:---:|
| ![FPS comparison](benchmark/figures/fps_comparison.png) | ![Latency comparison](benchmark/figures/latency_comparison.png) |
| **Keypoint confidence** | **GPU memory** |
| ![Keypoint confidence comparison](benchmark/figures/confidence_comparison.png) | ![GPU memory comparison](benchmark/figures/gpu_memory_comparison.png) |

📄 [Full report](benchmark/reports/MODEL_COMPARISON_REPORT.md) · [PDF](benchmark/reports/MODEL_COMPARISON_REPORT.pdf) · [Summary data](benchmark/results/combined_model_summary.csv)

<details>
<summary><b>How the model was chosen</b></summary>

The best model is not always the largest or the fastest. A human-following robot needs a balance of reliability, accuracy and speed.

| Measure | Meaning | Importance |
|---|---|---|
| Pose mAP | Keypoint accuracy compared with labelled data | Very high |
| Recall | How many of the real people are found | Very high |
| Temporal stability | How steady the results are between frames | Very high |
| Precision | How many of the detections are real people | High |
| FPS | Images processed per second | High |
| Average latency | Average time per image | High |
| P95 latency | 95% of images take no longer than this | High |
| GPU memory | Memory used by the model | Medium |

**Provisional choice: YOLO11n-Pose.** It had the highest FPS (106.86), the lowest average latency (9.36 ms) and the lowest P95 latency (11.80 ms). This leaves more of the GPU free for Gazebo.

**Backup: YOLO11s-Pose** (64.13 FPS, 15.48 ms), if tests show that it is more reliable in difficult scenes.

Before a final choice, the models need to be checked visually and tested on the robot. Measuring accuracy needs labelled keypoints and OKS-based mAP. See the [Ultralytics pose guide](https://docs.ultralytics.com/tasks/pose).

</details>

---

## 🚧 Known Limitations

**Simulation**

- **The human has no physical body.** Gazebo actors do not collide with anything, and the LiDAR cannot see them. The robot can pass through the human.
- **The Gazebo window can freeze** while the simulation keeps running. Opening it later seems to help, but the exact cause is not known.

**Following**

- **Depth stops at 2 m.** Farther readings also show 2.0 m, so direct following only knows that the person is at least that far away.
- **The main demo stops at obstacles but does not go around them.** If the human walks behind a bench, the robot can get stuck.
- **The main demo does not search for a lost person.** It waits until they come back into view.
- **Nothing looks behind the robot,** so reversing is off by default. Nav2's recovery can still reverse up to 15 cm.
- **It does not recognise individuals.** With several people in view, it follows whoever is closest to the last position in the image, so it can switch to someone else.

**Perception**

- **YOLO can mistake paintings for people.** It detected the gallery's Mona Lisa with 0.79 confidence. The filters help, but a painting seen up close can still fool the direct follower.

**Project**

- **Some paths are fixed in the code,** so the folder names must match those in [Prerequisites](#-prerequisites).
- **It has only been tested in simulation.** It is **not safe to use around real people**.

<details>
<summary><b>🧭 Possible next steps</b></summary>

- Test YOLO11n-Pose on the robot, and label images to measure accuracy.
- Recognise and track one person among several.
- Add obstacle avoidance and a search for lost people to the main demo.
- Retest the Nav2 mode on the current route, and make the human visible to its costmaps.
- Replace the fixed paths and list all the package dependencies.

</details>

---

## 🩺 Troubleshooting

<details>
<summary><b>The build says <code>CMakeCache.txt</code> is in a different directory</b></summary>

The build files were made in a different folder. This happens if you moved the repository, or cloned an older version that included its build files. Do not keep building with them: if the old folder still exists, the build can change files in it.

Delete the generated files. This does not touch `src/`:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2 && rm -rf build install log
```

Then repeat [step 5 of the installation](#5-build-and-source-the-workspace) in a new terminal.

</details>

<details>
<summary><b>The build cannot find <code>custom_msgs</code>, or ROS cannot find a package</b></summary>

Check that you are in the repository, not in `~/human_pose_estimation_ws`. Then, in a **new terminal**, run:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source /usr/share/gazebo/setup.sh
colcon build --symlink-install
source install/setup.bash
ros2 pkg list | grep -E 'deepmind_bot|human_follower'
```

If it warns about paths that no longer exist, the terminal still has old settings. Open a new one and source the workspace again.

</details>

<details>
<summary><b>Nothing moves in Gazebo, but RViz works</b></summary>

The Gazebo **window** has frozen, but the simulation is still running. This happened in 3 of the 23 starts that were measured when the window opened at the same time as the simulation. It happened on both AMD and NVIDIA GPUs, so changing the GPU alone does not fix it.

The main demo now opens the window 8 s later. All 8 measured starts then worked, but that is too few to prove it is fixed. If it happens again, restart the demo.

</details>

<details>
<summary><b>RViz closes with a <code>libpthread</code> or <code>__libc_pthread_init</code> error</b></summary>

This happens in the terminal of the Snap version of VS Code, which makes RViz load the wrong libraries. Use a normal terminal. If RViz reports an error only while the demo is closing, you can ignore it.

</details>

<details>
<summary><b>Gazebo is slow or uses the wrong GPU</b></summary>

Check which GPU OpenGL programs use by default, and whether they can use the NVIDIA GPU:

```bash
sudo apt install -y mesa-utils
glxinfo -B | grep "OpenGL renderer"
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia glxinfo -B | grep "OpenGL renderer"
```

If the second result shows your NVIDIA GPU, the main demo can use it. If Gazebo does not start properly on the NVIDIA GPU, add `gazebo_nvidia:=false` to the launch command.

</details>

<details>
<summary><b><code>No module named 'ultralytics'</code></b></summary>

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source .venv/bin/activate
which python3
python3 -c "import ultralytics; print('Ultralytics OK')"
```

If it is missing, repeat [step 4 of the installation](#4-install-the-python-packages).

If the error only appears with `ros2 run advanced_perception pose_estimation_node`, check which Python it uses:

```bash
head -n 1 install/advanced_perception/lib/advanced_perception/pose_estimation_node
```

It may be using the system's Python, such as `/usr/bin/python3`, instead of `.venv`. Start YOLO with the command from [mode A](#a-static-person-detection) instead. The following launch files already use `.venv`, if it is in the expected folder.

</details>

<details>
<summary><b><code>No module named 'rclpy'</code> or <code>'cv_bridge'</code>, or a NumPy error</b></summary>

Source ROS before you activate the virtual environment:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
source /opt/ros/humble/setup.bash
source .venv/bin/activate
python3 -c "import rclpy, cv_bridge; print('ROS Python packages OK')"
python3 -c "import numpy; print(numpy.__version__)"
```

If NumPy is version 2 or later, reinstall the tested versions:

```bash
python -m pip install "numpy==1.26.4" "opencv-python==4.11.0.86"
```

If the imports still fail, check that `.venv` was created with `--system-site-packages`. Before you delete an old `.venv`, make sure you can reinstall its PyTorch and CUDA packages.

</details>

<details>
<summary><b><code>YOLO model not found</code></b></summary>

The repository must be in the folder shown in [Prerequisites](#-prerequisites). Check that the model is there:

```bash
ls -lh ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/src/advanced_perception/data/yolov8n-pose.pt
```

If the file is missing, restore it from Git. Do not create an empty file.

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
git checkout -- src/advanced_perception/data/yolov8n-pose.pt
```

</details>

<details>
<summary><b>A Python syntax error in the YOLO node</b></summary>

Check the file in `src/`, not the copy in `build/`:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2
python3 -m py_compile src/advanced_perception/advanced_perception/pose_estimation.py
```

Fix the error it shows. If the old error keeps appearing, rebuild the package:

```bash
cd ~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2 && rm -rf build/advanced_perception install/advanced_perception
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-select advanced_perception
source install/setup.bash
```

</details>

<details>
<summary><b>The camera image is blank, or no keypoints appear</b></summary>

YOLO needs **both** the RGB and depth images. Check that all three topics are publishing, pressing `Ctrl+C` after each one:

```bash
ros2 topic hz /deepmind_robot1/deepmind_robot1_camera/image_raw
ros2 topic hz /deepmind_robot1_depth_sensor/depth/image_raw
ros2 topic hz /pose_estimation_result
```

- If both cameras work but `/pose_estimation_result` does not, check the YOLO terminal for errors.
- In RQT, select `/pose_estimation_result`.
- `/yolov8_pose_results` only has messages when YOLO finds someone, so check that a person is in view. In the static demo, turn the robot first.

</details>

<details>
<summary><b>The robot does not move</b></summary>

```bash
ros2 topic info /cmd_vel --verbose
ros2 topic echo /cmd_vel
```

- The robot listens on `/cmd_vel`, not `/deepmind_robot1/cmd_vel`.
- For keyboard control, click the keyboard terminal first. It only works while that terminal is selected.
- The follower sends no commands until it first finds a person.
- If the log says `Obstacle ahead` or `No recent laser scan`, the follower will not drive forward.
- Starting `follower_node` with `ros2 run` does not set its topic names. Use a launch file.

</details>

<details>
<summary><b>The map cannot be saved</b></summary>

`Failed to spin map subscription` means that no map was received. Keep mode B or D running, then check:

```bash
ros2 topic info /map
```

There should be one publisher. Use the same ROS network settings, such as `ROS_DOMAIN_ID` and `ROS_LOCALHOST_ONLY`, in both terminals.

</details>

<details>
<summary><b>Other robots or simulations on the same network</b></summary>

By default, ROS 2 and Gazebo's Ignition Transport can connect to other computers on your network. To keep both on your computer, run this in **every** terminal before you start anything:

```bash
export ROS_LOCALHOST_ONLY=1
export IGN_IP=127.0.0.1
```

In testing, `IGN_IP` stopped Gazebo connecting to another computer. `ROS_LOCALHOST_ONLY=1` is a standard ROS 2 Humble setting, but the demos have not been tested with it.

</details>

---

## 👥 Contributors

From the Git history:

| Contributor | Commits as | Contribution |
|---|---|---|
| [@AyushGarg76](https://github.com/AyushGarg76) | Ayush Garg | This repository, including its ROS 2 setup and the YOLO benchmark. Also added the SLAM and Human Follower |
| [@devingw](https://github.com/devingw) | dgw, Devin | [Original project](https://github.com/devingw/Human-Pose-Estimation-using-YOLOv8-and-ROS2): DeepMind Bot simulation and YOLOv8 pose estimation |

---

## 📄 License and Acknowledgments

### License

**This repository does not have a `LICENSE` file yet.** MIT is planned for the contributors' own work, but it does not apply until a licence is added. Until then, ask the authors before you reuse their code.

An MIT licence here would not automatically cover other people's work:

- The [original project](https://github.com/devingw/Human-Pose-Estimation-using-YOLOv8-and-ROS2) does not show a licence on its GitHub page. Ask its author before you reuse that code.
- [Ultralytics](https://github.com/ultralytics/ultralytics) offers its YOLO code and models under AGPL-3.0 or a commercial licence.
- The 3D models, textures and paintings may have their own licences. The robot's mesh came from [this source](https://skfb.ly/6XzGu).

### Acknowledgments

- [devingw](https://github.com/devingw/Human-Pose-Estimation-using-YOLOv8-and-ROS2), for the original project
- [The Construct](https://www.theconstruct.ai/), credited by the original project for its platform
- [Ultralytics](https://docs.ultralytics.com/), for YOLOv8 and YOLO11. See also the [COCO pose keypoints](https://docs.ultralytics.com/datasets/pose/coco)
- [PyTorch](https://pytorch.org/), for running the models
- [ROS 2 Humble](https://docs.ros.org/en/humble/) and [Gazebo Classic](https://classic.gazebosim.org/), which also provides the walking animation
- [SLAM Toolbox](https://github.com/SteveMacenski/slam_toolbox), [Nav2](https://docs.nav2.org/) and [Cartographer](https://google-cartographer-ros.readthedocs.io/)
