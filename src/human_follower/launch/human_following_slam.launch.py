"""
Launch human following with SLAM, without Nav2.

Starts Gazebo, the robot, SLAM Toolbox, YOLO, the direct follower and RViz.
The robot follows the human around the gallery while SLAM builds the map. Save
it with: ros2 run human_follower save_map.sh [name]
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument, GroupAction, IncludeLaunchDescription,
    SetEnvironmentVariable, SetLaunchConfiguration, TimerAction)
from launch.conditions import IfCondition
from launch.launch_description_sources import AnyLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

# YOLO needs the project's virtual environment. pose_estimation.py loads its
# model from this same fixed location.
VENV_PYTHON = os.path.expanduser(
    '~/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/'
    '.venv/bin/python3')

# Open the Gazebo window this long (s) after the server starts. If it connects
# while the server is still loading the world and robot, it sometimes stops
# receiving data: the scene appears, but nothing in it moves.
GUI_DELAY = 8.0

# Laptops with two GPUs use the integrated one for OpenGL unless told otherwise.
# Without the NVIDIA driver, these settings would stop Gazebo from rendering.
NVIDIA_ENVIRONMENT = {
    '__NV_PRIME_RENDER_OFFLOAD': '1',
    '__GLX_VENDOR_LIBRARY_NAME': 'nvidia',
}
HAS_NVIDIA = os.path.exists('/proc/driver/nvidia/version')

FOLLOWER_PARAMETERS = {
    'follow_distance': ('1.5', 'Distance to keep (m); must be below 2.0'),
    # The human walks at 0.8 m/s, so the robot must be able to go faster. Both
    # values matter: the depth camera reports at most 2.0 m, which limits the
    # speed to kp_linear * (2.0 - follow_distance).
    'max_linear_speed': ('1.0', 'Maximum linear speed (m/s)'),
    'kp_linear': ('2.0', 'Speed per metre of distance error (1/s)'),
    'max_angular_speed': ('1.0', 'Maximum angular speed (rad/s)'),
    'lost_timeout': ('2.0', 'Stop after not seeing the person for this (s)'),
}


def use_nvidia():
    """Return actions that put later programs in the group on the NVIDIA GPU."""
    return [
        SetEnvironmentVariable(
            name, value,
            condition=IfCondition(LaunchConfiguration('gazebo_nvidia')))
        for name, value in NVIDIA_ENVIRONMENT.items()
    ]


def generate_launch_description():
    gazebo_share = get_package_share_directory('deepmind_bot_gazebo')
    navigation_share = get_package_share_directory('deepmind_bot_navigation')
    follower_share = get_package_share_directory('human_follower')

    arguments = [
        DeclareLaunchArgument(name, default_value=default, description=text)
        for name, (default, text) in FOLLOWER_PARAMETERS.items()
    ]
    arguments += [
        DeclareLaunchArgument(
            'rviz', default_value='true', description='Start RViz'),
        DeclareLaunchArgument(
            'gui', default_value='true', description='Show the Gazebo window'),
        DeclareLaunchArgument(
            'gazebo_nvidia', default_value='true' if HAS_NVIDIA else 'false',
            description='Run the Gazebo server and window on the NVIDIA GPU'),
        DeclareLaunchArgument(
            'yolo_python',
            default_value=VENV_PYTHON if os.path.exists(VENV_PYTHON) else '',
            description='Python that runs YOLO (empty: the installed default)'),
    ]

    # World, robot and controllers, without the Gazebo window. The group keeps
    # 'gui' and the GPU settings from affecting anything else. The server needs
    # the GPU too, because it renders the robot's cameras.
    simulation = GroupAction(use_nvidia() + [
        SetLaunchConfiguration('gui', 'false'),
        IncludeLaunchDescription(
            AnyLaunchDescriptionSource(os.path.join(
                gazebo_share, 'launch', 'main_human_following.launch.xml'))),
    ])
    gazebo_window = TimerAction(
        period=GUI_DELAY,
        actions=[GroupAction(use_nvidia() + [IncludeLaunchDescription(
            AnyLaunchDescriptionSource(os.path.join(
                get_package_share_directory('gazebo_ros'),
                'launch', 'gzclient.launch.py')))])],
        condition=IfCondition(LaunchConfiguration('gui')))

    # Uses config/slam_toolbox_params.yaml from the same package.
    slam = IncludeLaunchDescription(
        AnyLaunchDescriptionSource(os.path.join(
            navigation_share, 'launch', 'slam_human_following.launch.py')))

    pose_estimation = Node(
        package='advanced_perception',
        executable='pose_estimation_node',
        # Choose Python here: the installed script may name one without YOLO,
        # depending on how the package was built.
        prefix=LaunchConfiguration('yolo_python'),
        output='screen')

    parameters = {
        name: ParameterValue(LaunchConfiguration(name), value_type=float)
        for name in FOLLOWER_PARAMETERS
    }
    follower = Node(
        package='human_follower',
        executable='follower_node',
        output='screen',
        parameters=[{'use_sim_time': True, **parameters}],
        # The names the simulated robot really uses: the drive plugin has no
        # namespace, and the camera topics include the sensor names.
        remappings=[
            ('/deepmind_robot1/cmd_vel', '/cmd_vel'),
            ('/deepmind_robot1/camera_info',
             '/deepmind_robot1/deepmind_robot1_camera/camera_info'),
            ('/deepmind_robot1/depth/image_raw',
             '/deepmind_robot1_depth_sensor/depth/image_raw'),
            ('/deepmind_robot1/depth/camera_info',
             '/deepmind_robot1_depth_sensor/depth/camera_info'),
        ])

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=['-d', os.path.join(
            follower_share, 'rviz', 'human_following_slam.rviz')],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('rviz')))

    return LaunchDescription(
        arguments + [simulation, gazebo_window, slam, pose_estimation,
                     follower, rviz])
