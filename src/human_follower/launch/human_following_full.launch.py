"""Launch the walking-human world, robot, YOLO, follower and RViz."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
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

FOLLOWER_PARAMETERS = {
    'follow_distance': ('1.5', 'Distance to keep (m); must be below 2.0'),
    'max_linear_speed': ('0.5', 'Maximum linear speed (m/s)'),
    'max_angular_speed': ('1.0', 'Maximum angular speed (rad/s)'),
    'lost_timeout': ('2.0', 'Stop after not seeing the person for this (s)'),
}


def generate_launch_description():
    gazebo_share = get_package_share_directory('deepmind_bot_gazebo')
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
            'yolo_python',
            default_value=VENV_PYTHON if os.path.exists(VENV_PYTHON) else '',
            description='Python that runs YOLO (empty: the installed default)'),
    ]

    # World, robot and controllers. 'gui' reaches gazebo_ros through this.
    simulation = IncludeLaunchDescription(
        AnyLaunchDescriptionSource(os.path.join(
            gazebo_share, 'launch', 'main_human_following.launch.xml')))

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
            follower_share, 'rviz', 'human_following.rviz')],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('rviz')))

    return LaunchDescription(
        arguments + [simulation, pose_estimation, follower, rviz])
