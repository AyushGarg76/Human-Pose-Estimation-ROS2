"""
Launch human following with SLAM Toolbox and Nav2.

Starts Gazebo, the robot, SLAM, Nav2, YOLO, the Nav2 follower and RViz.
"""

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

# name: (default, type, description)
FOLLOWER_PARAMETERS = {
    'use_nav2': ('true', bool, 'false: always use direct control'),
    'follow_distance': (
        '1.5', float, 'Distance to keep (m); must be below 2.0'),
    'close_distance': (
        '1.0', float, 'Use direct control when closer than this (m)'),
    'goal_update_rate': ('3.0', float, 'Nav2 goal updates per second (2-5)'),
    'max_linear_speed': (
        '0.5', float, 'Maximum linear speed in direct control (m/s)'),
    'max_angular_speed': (
        '1.0', float, 'Maximum angular speed in direct control (rad/s)'),
    'lost_timeout': (
        '2.0', float, 'The person is lost after being unseen for this (s)'),
}


def generate_launch_description():
    gazebo_share = get_package_share_directory('deepmind_bot_gazebo')
    navigation_share = get_package_share_directory('deepmind_bot_navigation')
    behavior_tree = os.path.join(
        navigation_share, 'config', 'human_following_bt.xml')

    arguments = [
        DeclareLaunchArgument(name, default_value=default, description=text)
        for name, (default, _, text) in FOLLOWER_PARAMETERS.items()
    ]
    arguments += [
        DeclareLaunchArgument(
            'nav2_params_file',
            default_value=os.path.join(
                navigation_share, 'config',
                'nav2_human_following_params.yaml'),
            description='Nav2 parameters'),
        DeclareLaunchArgument(
            'rviz', default_value='true', description='Start RViz'),
        DeclareLaunchArgument(
            'gui', default_value='true', description='Show the Gazebo window'),
        DeclareLaunchArgument(
            'yolo_python',
            default_value=VENV_PYTHON if os.path.exists(VENV_PYTHON) else '',
            description='Python that runs YOLO (empty: the installed default)'),
    ]
    nav2_params = LaunchConfiguration('nav2_params_file')

    # World, robot and controllers. 'gui' reaches gazebo_ros through this.
    simulation = IncludeLaunchDescription(
        AnyLaunchDescriptionSource(os.path.join(
            gazebo_share, 'launch', 'main_human_following.launch.xml')))

    slam = IncludeLaunchDescription(
        AnyLaunchDescriptionSource(os.path.join(
            navigation_share, 'launch', 'slam_human_following.launch.py')))

    # Nav2's velocities go through the follower, which is the only node that
    # publishes on /cmd_vel. That includes recovery behaviors.
    velocity_remapping = [('cmd_vel', '/cmd_vel_nav')]
    nav2 = [
        Node(
            package='nav2_controller', executable='controller_server',
            name='controller_server', output='screen',
            parameters=[nav2_params], remappings=velocity_remapping),
        Node(
            package='nav2_planner', executable='planner_server',
            name='planner_server', output='screen',
            parameters=[nav2_params]),
        Node(
            package='nav2_behaviors', executable='behavior_server',
            name='behavior_server', output='screen',
            parameters=[nav2_params], remappings=velocity_remapping),
        Node(
            package='nav2_bt_navigator', executable='bt_navigator',
            name='bt_navigator', output='screen',
            parameters=[
                nav2_params, {'default_nav_to_pose_bt_xml': behavior_tree}]),
        Node(
            package='nav2_lifecycle_manager', executable='lifecycle_manager',
            name='lifecycle_manager_navigation', output='screen',
            parameters=[nav2_params]),
    ]

    pose_estimation = Node(
        package='advanced_perception',
        executable='pose_estimation_node',
        # Choose Python here: the installed script may name one without YOLO,
        # depending on how the package was built.
        prefix=LaunchConfiguration('yolo_python'),
        output='screen')

    parameters = {
        name: ParameterValue(LaunchConfiguration(name), value_type=value_type)
        for name, (_, value_type, _) in FOLLOWER_PARAMETERS.items()
    }
    follower = Node(
        # Run as a module, because setup.py has no entry point for this node.
        executable='python3',
        arguments=['-m', 'human_follower.nav2_follower_node'],
        name='nav2_human_follower',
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
            navigation_share, 'rviz', 'human_following_nav2.rviz')],
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('rviz')))

    return LaunchDescription(
        arguments
        + [simulation, slam, *nav2, pose_estimation, follower, rviz])
