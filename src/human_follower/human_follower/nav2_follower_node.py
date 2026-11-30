"""
Follow a person with Nav2, falling back to direct control.

This builds on FollowerNode, which finds the person and provides the direct
control. This node adds:

- Position: the person's position in the map frame, from the depth camera up
  to its 2 m limit and beyond that from where their ankles meet the floor.
- Goals: a Nav2 goal follow_distance behind the person, in their direction of
  motion and facing them, updated a few times a second.
- Head: the head, which carries the cameras, turns to keep the person in view
  wherever Nav2 drives, and looks around for them when they are lost. Without
  this, going to a point behind the person turns the camera away from them.
- Pictures: detections that cannot be a real person because of where they are
  are ignored. YOLO takes both of the gallery's paintings for people.
- Arbitration: Nav2 must publish its velocities on /cmd_vel_nav. This node
  passes them on or replaces them with direct control, so that the two never
  compete for the robot.

Direct control takes over when use_nav2 is false, when Nav2 is missing or
failing, when the person has no known map position (for example, without
SLAM), or when they are closer than close_distance.

Neither the LiDAR nor the costmaps can see Gazebo actors, so Nav2 may plan
through the person. Only the switch to direct control, which stops the robot
close to them, guards against that.

See human_following_nav2.launch.py for the topic remappings this node needs.
"""

from collections import deque, namedtuple, OrderedDict
from enum import Enum
import math
import signal

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import (
    Point, PoseStamped, TransformStamped, Twist)
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry, OccupancyGrid
import numpy as np
import rclpy
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.signals import SignalHandlerOptions
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from visualization_msgs.msg import Marker, MarkerArray

from human_follower.follower_node import (
    bounding_box, clamp, FollowerNode, GROUP_DELAY, RANGE_MARGIN,
    stamp_to_sec)

ANKLES = (15, 16)  # COCO keypoint ids.
ANKLE_HEIGHT = 0.1  # Height (m) of an ankle above the floor.
# The ankle estimate gets worse with distance, so ignore it beyond this (m).
MAX_FLOOR_RANGE = 7.0
# Wait up to this long (s) for a detection's transform to arrive.
MAX_TF_WAIT = 0.2
OCCUPIED = 65  # Map cells at or above this value are obstacles.
# Use direct control if the person is seen, but has had no position for this
# long (s).
POSITION_TIMEOUT = 1.5
# Direction of motion comes from the positions in this window (s).
MOTION_WINDOW = 1.2
MIN_MOTION_SAMPLES = 4
# Below this speed (m/s) the person is standing: keep their last direction.
MIN_MOTION_SPEED = 0.25
# Resend the goal once it has changed by this much (m, rad).
GOAL_MIN_SHIFT = 0.15
GOAL_MIN_TURN = 0.15
# Treat Nav2 as failed if it does not answer a goal within this time (s).
GOAL_RESPONSE_TIMEOUT = 2.0
# After a failure, use direct control for this long (s) before trying again.
NAV2_RETRY_DELAY = 3.0
# Stop if Nav2's last velocity command is older than this (s).
NAV2_COMMAND_TIMEOUT = 0.5
# How much farther than close_distance (m) to be before using Nav2 again.
CLOSE_HYSTERESIS = 0.3

HEAD_PERIOD = 0.1
HEAD_LIMIT = 2.6  # Farthest the head turns (rad); the joint allows 2.97.
HEAD_SPEED = 2.0  # rad/s
# Before anyone is found, look ahead for this long (s) and then look around.
# YOLO takes a few seconds to start, and would miss someone straight ahead.
SEARCH_DELAY = 10.0
# When looking around: how far to each side (rad), and the top speed (rad/s).
SEARCH_ANGLE = 2.2
SEARCH_SPEED = 1.0
# In direct control, only drive if the base faces the person this well (rad).
MAX_DRIVE_BEARING = 0.5

# A detected person. direction is the angle to them in the odom frame.
# distance is as in FollowerNode (the depth camera's limit if they are too far
# to measure). range (m) and position (x, y in the map frame) may be None.
Person = namedtuple('Person', 'u area direction distance range position')


class Mode(Enum):
    IDLE = 'idle'
    NAV2 = 'Nav2'
    DIRECT = 'direct control'


def rotation_matrix(q):
    """Return the 3x3 rotation matrix of a quaternion message."""
    x, y, z, w = q.x, q.y, q.z, q.w
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def yaw_of(rotation):
    """Return the heading of a frame's x-axis, given its rotation matrix."""
    return math.atan2(rotation[1, 0], rotation[0, 0])


def angle_difference(a, b):
    return math.atan2(math.sin(a - b), math.cos(a - b))


def pixel_ray(u, v, k):
    """
    Return the direction of a pixel, scaled to be 1 m deep.

    It is in the camera's body frame: x forward, y left, z up.
    """
    return np.array([1.0, -(u - k[2]) / k[0], -(v - k[5]) / k[4]])


def floor_range(u, ankle_v, k, rotation, origin):
    """
    Return the depth (m) of an ankle standing on the floor, or None.

    rotation and origin give the camera's pose in a frame whose floor is z=0.
    """
    ray = rotation @ pixel_ray(u, ankle_v, k)
    if ray[2] > -0.02:
        return None  # At or above the horizon.
    depth = (ANKLE_HEIGHT - origin[2]) / ray[2]
    return depth if 0.0 < depth <= MAX_FLOOR_RANGE else None


def estimate_velocity(history):
    """Fit (vx, vy) to (time, x, y) samples, or return None if too few."""
    if len(history) < MIN_MOTION_SAMPLES:
        return None
    data = np.array(history)
    t = data[:, 0] - data[:, 0].mean()
    spread = float(t @ t)
    if spread < 1e-3:
        return None
    return (float(t @ data[:, 1]) / spread, float(t @ data[:, 2]) / spread)


def goal_behind(person, heading, distance):
    """Return (x, y, yaw) that is distance behind a person and facing them."""
    return (person[0] - distance * math.cos(heading),
            person[1] - distance * math.sin(heading),
            heading)


class OdomTransformListener(TransformListener):
    """
    Listen to TF, but take the robot's odom -> base transform from /odom.

    Gazebo's drive plugin publishes it on both. On /tf it sometimes arrives
    almost a second late, long enough for the head to lose a person who walks
    past. On /odom it arrives on time.
    """

    def __init__(self, buffer, node, base_frame):
        self.base_frame = base_frame
        super().__init__(buffer, node)
        self.odom_sub = node.create_subscription(
            Odometry, '/odom', self.odom_callback, 100)

    def callback(self, data):
        # Adding the same transform twice makes tf2 print warnings.
        data.transforms = [t for t in data.transforms
                           if t.child_frame_id != self.base_frame]
        super().callback(data)

    def odom_callback(self, msg):
        if msg.child_frame_id != self.base_frame:
            return
        transform = TransformStamped(
            header=msg.header, child_frame_id=msg.child_frame_id)
        position = msg.pose.pose.position
        transform.transform.translation.x = position.x
        transform.transform.translation.y = position.y
        transform.transform.translation.z = position.z
        transform.transform.rotation = msg.pose.pose.orientation
        self.buffer.set_transform(transform, 'odom')


class Nav2FollowerNode(FollowerNode):

    def __init__(self):
        super().__init__()

        def param(name, default):
            return self.declare_parameter(name, default).value

        self.use_nav2 = param('use_nav2', True)
        self.close_distance = param('close_distance', 1.0)
        self.goal_rate = min(5.0, max(2.0, param('goal_update_rate', 3.0)))
        # After losing the person, let Nav2 finish going to where they were
        # for this long (s). Direct control still stops after lost_timeout.
        self.nav2_lost_timeout = param('nav2_lost_timeout', 8.0)
        self.track_with_head = param('track_with_head', True)
        # Ignore "people" this close (m) to a mapped obstacle, because they
        # are probably pictures on a wall. 0 turns this off, which a real
        # robot needs if its LiDAR sees people: they then appear in the map.
        self.wall_clearance = param('wall_clearance', 0.25)
        self.map_frame = param('map_frame', 'map')
        self.odom_frame = param('odom_frame', 'deepmind_robot1_odom')
        self.base_frame = param('base_frame', 'deepmind_robot1_base_link')
        # Not the image's frame_id: that is deepmind_robot1_head, which points
        # 90 degrees away from where the camera looks.
        self.camera_frame = param(
            'camera_frame', 'deepmind_robot1_rgb_camera_link_frame')

        self.mode = Mode.IDLE
        self.ankles = OrderedDict()  # Box centre -> row of the lowest ankle.
        self.map = None
        self.map_info = None
        self.direction = None  # Angle to the person in the odom frame.
        self.head_command = None
        self.search_phase = None
        self.search_start = None
        self.history = deque()  # (time, x, y) in the map frame.
        self.person = None  # (x, y) in the map frame.
        self.person_time = None
        self.heading = None  # Direction the person walks in, in the map frame.
        self.velocity = (0.0, 0.0)  # In the map frame; zero if standing.
        self.person_range = None  # Distance from the camera (m).
        self.too_close = False

        self.goal_active = False
        self.goal_id = 0  # Tells replies to old goals from the current one's.
        self.goal_handle = None
        self.goal_sent_time = None
        self.awaiting_response = False
        self.last_goal = None
        self.nav2_retry_time = 0.0
        self.nav2_command = Twist()
        self.nav2_command_time = None

        self.tf_buffer = Buffer()
        self.tf_listener = OdomTransformListener(
            self.tf_buffer, self, self.base_frame)
        self.nav2_client = ActionClient(
            self, NavigateToPose, 'navigate_to_pose')
        self.create_subscription(
            Twist, '/cmd_vel_nav', self.nav2_command_callback, 10)
        self.create_subscription(
            OccupancyGrid, '/map', self.map_callback,
            QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.head_pub = self.create_publisher(
            JointTrajectory,
            '/deepmind_bot_head_controller/joint_trajectory', 10)
        # For display only. Publishing on /goal_pose would start a second
        # navigation, because Nav2 listens to it as well as to the action.
        self.goal_pub = self.create_publisher(
            PoseStamped, '/human_follower/goal', 10)
        self.marker_pub = self.create_publisher(
            MarkerArray, '/human_follower/person_marker', 10)
        self.create_timer(1.0 / self.goal_rate, self.goal_callback)
        # Without Nav2, behave like FollowerNode and keep the head still.
        if self.use_nav2 and self.track_with_head:
            self.create_timer(HEAD_PERIOD, self.head_callback)

        self.get_logger().info(
            'Nav2 following is ' + ('on' if self.use_nav2 else 'off'))

    # --- Finding the person ---

    def pose_callback(self, msg):
        # FollowerNode only keeps boxes, so remember each one's ankles.
        if self.rgb_k is not None:
            box = bounding_box(
                msg.keypoints, self.min_confidence, self.image_height)
            rows = [k.y for k in msg.keypoints
                    if k.id in ANKLES and k.confidence >= self.min_confidence
                    and k.y > 0]
            if box is not None:
                centre = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
                # The lowest ankle is the one on the floor.
                key = (stamp_to_sec(msg.header.stamp), centre)
                self.ankles[key] = max(rows) if rows else None
                while len(self.ankles) > 20:
                    self.ankles.popitem(last=False)
        super().pose_callback(msg)

    def map_callback(self, msg):
        self.map = np.array(msg.data, dtype=np.int8).reshape(
            msg.info.height, msg.info.width)
        self.map_info = msg.info

    def near_wall(self, position):
        """Return whether a map position is within wall_clearance of one."""
        if self.map is None or self.wall_clearance <= 0.0:
            return False
        resolution = self.map_info.resolution
        origin = self.map_info.origin.position
        column = int((position[0] - origin.x) / resolution)
        row = int((position[1] - origin.y) / resolution)
        n = math.ceil(self.wall_clearance / resolution)
        nearby = self.map[max(0, row - n):max(0, row + n + 1),
                          max(0, column - n):max(0, column + n + 1)]
        return bool((nearby >= OCCUPIED).any())

    def lookup(self, target, source, stamp=None):
        """Return (rotation, translation) at stamp (s), or at the latest."""
        when = Time() if stamp is None else Time(
            nanoseconds=int(stamp * 1e9),
            clock_type=self.get_clock().clock_type)
        transform = self.tf_buffer.lookup_transform(
            target, source, when).transform
        t = transform.translation
        return rotation_matrix(transform.rotation), np.array([t.x, t.y, t.z])

    def observe(self, box):
        """Return the Person in a box, or None if it is not a real one."""
        u = (box[0] + box[2]) / 2
        v = (box[1] + box[3]) / 2
        area = (box[2] - box[0]) * (box[3] - box[1])
        try:
            rotation, origin = self.lookup(
                self.odom_frame, self.camera_frame, self.group_stamp)
        except TransformException as error:
            # Without this, the direction the camera was facing is unknown.
            self.get_logger().warn(f'Ignoring a detection: {error}',
                                   throttle_duration_sec=5.0)
            return None
        ray = rotation @ pixel_ray(u, self.rgb_k[5], self.rgb_k)
        direction = math.atan2(ray[1], ray[0])
        distance = self.measure_distance(u, v)

        try:
            # map -> odom changes slowly, so there is no need to wait for
            # SLAM to publish it for this exact time.
            map_rotation, map_origin = self.lookup(
                self.map_frame, self.odom_frame)
        except TransformException as error:
            self.get_logger().warn(
                f'Cannot place the person on the map: {error}',
                throttle_duration_sec=5.0)
            return Person(u, area, direction, distance, None, None)
        rotation = map_rotation @ rotation
        origin = map_rotation @ origin + map_origin

        too_far = (distance is not None
                   and distance >= self.depth_max_range - RANGE_MARGIN)
        person_range = None if too_far else distance
        ankle_v = self.ankles.get((self.group_stamp, (u, v)))
        if person_range is None and ankle_v is not None:
            person_range = floor_range(
                u, ankle_v, self.rgb_k, rotation, origin)
        if person_range is None:
            # Beyond the depth camera's range, a real person's feet are in
            # view. Without them, this is a picture or someone partly hidden.
            if too_far:
                return None
            return Person(u, area, direction, distance, None, None)

        # Only x and y matter, so use the horizon row for the height.
        ray = pixel_ray(u, self.rgb_k[5], self.rgb_k)
        point = origin + rotation @ (person_range * ray)
        position = (float(point[0]), float(point[1]))
        if self.near_wall(position):
            self.get_logger().info(
                'Ignoring a "person" on a wall at '
                f'({position[0]:.1f}, {position[1]:.1f})',
                throttle_duration_sec=5.0)
            return None
        return Person(u, area, direction, distance, person_range, position)

    def process_group(self):
        """Choose a person from the collected frame (see FollowerNode)."""
        boxes, self.group = self.group, []
        people = [p for p in map(self.observe, boxes) if p is not None]
        if self.target_u is None and self.map is not None:
            # Without a position, the picture checks cannot be made, so do not
            # start following. Looking around will soon give a better view.
            people = [p for p in people if p.position is not None]
        if not people:
            return
        if self.target_u is None:
            self.get_logger().info('Person found, following')
            person = max(people, key=lambda p: p.area)
        else:
            person = min(people, key=lambda p: abs(p.u - self.target_u))
        self.target_u = person.u
        self.last_seen = self.now()
        self.direction = person.direction
        self.person_range = person.range
        if person.position is not None:
            self.person = person.position
            self.person_time = self.last_seen
            self.update_heading(self.group_stamp)
            self.publish_markers()
        self.command = self.direct_command(person)

    def direct_command(self, person):
        """Return FollowerNode's command, allowing for the head's angle."""
        command = Twist()
        try:
            rotation, _ = self.lookup(
                self.odom_frame, self.base_frame, self.group_stamp)
        except TransformException:
            return command
        bearing = angle_difference(person.direction, yaw_of(rotation))
        command.angular.z = clamp(
            self.kp_angular * bearing, self.max_angular_speed)
        if person.distance is not None and abs(bearing) < MAX_DRIVE_BEARING:
            speed = self.kp_linear * (person.distance - self.follow_distance)
            command.linear.x = max(
                -self.max_reverse_speed, min(self.max_linear_speed, speed))
        return command

    def update_heading(self, stamp):
        self.history.append((stamp, *self.person))
        while stamp - self.history[0][0] > MOTION_WINDOW:
            self.history.popleft()
        velocity = estimate_velocity(self.history)
        if velocity is not None and math.hypot(*velocity) > MIN_MOTION_SPEED:
            self.heading = math.atan2(velocity[1], velocity[0])
            self.velocity = velocity
        else:
            self.velocity = (0.0, 0.0)

    # --- Choosing who drives ---

    def choose_mode(self, now):
        if self.last_seen is None:
            return Mode.IDLE
        unseen = now - self.last_seen
        if not self.use_nav2:
            return Mode.DIRECT
        if unseen > self.lost_timeout:
            if self.goal_active and unseen <= self.nav2_lost_timeout:
                return Mode.NAV2
            return Mode.IDLE

        if self.person_range is not None:
            limit = self.close_distance
            if self.too_close:
                limit += CLOSE_HYSTERESIS
            self.too_close = self.person_range < limit
        if (self.too_close
                or now < self.nav2_retry_time
                or not self.nav2_client.server_is_ready()
                or self.person_time is None
                or self.last_seen - self.person_time > POSITION_TIMEOUT):
            return Mode.DIRECT
        return Mode.NAV2

    def control_callback(self):
        now = self.now()
        if self.group and now - self.group_time >= GROUP_DELAY:
            ready = self.tf_buffer.can_transform(
                self.odom_frame, self.camera_frame,
                Time(nanoseconds=int(self.group_stamp * 1e9),
                     clock_type=self.get_clock().clock_type))
            if ready or now - self.group_time >= MAX_TF_WAIT:
                self.process_group()

        if (self.awaiting_response
                and now - self.goal_sent_time > GOAL_RESPONSE_TIMEOUT):
            self.nav2_failed('did not answer')

        mode = self.choose_mode(now)
        if mode != self.mode:
            self.get_logger().info(f'Switching to {mode.value}')
            self.mode = mode
            if mode != Mode.NAV2:
                self.cancel_goal()

        if (self.last_seen is not None
                and now - self.last_seen > self.lost_timeout):
            # Start afresh: whoever appears next may be somewhere else.
            self.history.clear()
            self.heading = None
            self.person_range = None
            self.too_close = False
            if mode == Mode.NAV2:
                self.target_u = None

        if mode == Mode.DIRECT:
            super().control_callback()
        elif (self.nav2_command_time is not None
                and now - self.nav2_command_time <= NAV2_COMMAND_TIMEOUT):
            # When idle, this lets goals set in RViz drive the robot.
            self.cmd_pub.publish(self.nav2_command)
        elif mode == Mode.NAV2:
            self.cmd_pub.publish(Twist())
        else:
            super().control_callback()

    def nav2_command_callback(self, msg):
        self.nav2_command = msg
        self.nav2_command_time = self.now()

    # --- Turning the head ---

    def person_direction(self, now):
        """Return the angle to where the person should be now (odom frame)."""
        if self.person_time is None or self.person_time != self.last_seen:
            return self.direction  # Last seen without a position.
        try:
            rotation, _ = self.lookup(self.odom_frame, self.map_frame)
            _, camera = self.lookup(self.map_frame, self.camera_frame)
        except TransformException:
            return self.direction
        # YOLO can miss someone walking past for a second or more.
        elapsed = now - self.person_time
        x = self.person[0] + elapsed * self.velocity[0] - camera[0]
        y = self.person[1] + elapsed * self.velocity[1] - camera[1]
        return math.atan2(y, x) + yaw_of(rotation)

    def head_callback(self):
        try:
            camera, _ = self.lookup(self.base_frame, self.camera_frame)
            base, _ = self.lookup(self.odom_frame, self.base_frame)
        except TransformException:
            return
        now = self.now()
        if self.head_command is None:
            self.head_command = yaw_of(camera)
            self.search_start = now + SEARCH_DELAY

        if self.last_seen is None and now < self.search_start:
            target = 0.0
        elif (self.last_seen is not None
                and now - self.last_seen <= self.lost_timeout):
            self.search_phase = None
            target = angle_difference(
                self.person_direction(now), yaw_of(base))
        else:
            if self.search_phase is None:
                # Start from where the head is.
                self.search_phase = math.asin(
                    clamp(self.head_command / SEARCH_ANGLE, 1.0))
            self.search_phase += HEAD_PERIOD * SEARCH_SPEED / SEARCH_ANGLE
            target = SEARCH_ANGLE * math.sin(self.search_phase)

        target = clamp(target, HEAD_LIMIT)
        self.head_command += clamp(
            target - self.head_command, HEAD_SPEED * HEAD_PERIOD)
        point = JointTrajectoryPoint(
            positions=[0.0, self.head_command],
            time_from_start=Duration(seconds=HEAD_PERIOD).to_msg())
        self.head_pub.publish(JointTrajectory(
            joint_names=['deepmind_robot1_head_joint',
                         'deepmind_robot1_head_base_joint'],
            points=[point]))

    # --- Sending goals to Nav2 ---

    def goal_callback(self):
        now = self.now()
        if (self.mode != Mode.NAV2 or self.awaiting_response
                or now - self.last_seen > self.lost_timeout):
            return
        heading = self.heading
        if heading is None:
            # They have not moved yet: stay on the robot's side of them.
            try:
                _, robot = self.lookup(self.map_frame, self.base_frame)
            except TransformException:
                return
            heading = math.atan2(
                self.person[1] - robot[1], self.person[0] - robot[0])

        goal = goal_behind(self.person, heading, self.follow_distance)
        if self.last_goal is not None:
            shift = math.hypot(
                goal[0] - self.last_goal[0], goal[1] - self.last_goal[1])
            turn = abs(angle_difference(goal[2], self.last_goal[2]))
            if shift < GOAL_MIN_SHIFT and turn < GOAL_MIN_TURN:
                return  # Already on the way there, or there.
        self.send_goal(goal, now)

    def send_goal(self, goal, now):
        pose = PoseStamped()
        pose.header.frame_id = self.map_frame
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.pose.position.x = goal[0]
        pose.pose.position.y = goal[1]
        pose.pose.orientation.z = math.sin(goal[2] / 2)
        pose.pose.orientation.w = math.cos(goal[2] / 2)
        self.goal_pub.publish(pose)

        # Nav2 replaces the running goal with this one without stopping.
        self.goal_id += 1
        goal_id = self.goal_id
        self.goal_active = True
        self.awaiting_response = True
        self.goal_sent_time = now
        self.last_goal = goal
        future = self.nav2_client.send_goal_async(
            NavigateToPose.Goal(pose=pose))
        future.add_done_callback(
            lambda done: self.goal_response(done.result(), goal_id))

    def goal_response(self, handle, goal_id):
        if goal_id != self.goal_id:
            # Cancelled before Nav2 answered. A newer goal would replace it.
            if handle.accepted and not self.goal_active:
                handle.cancel_goal_async()
            return
        self.awaiting_response = False
        if not handle.accepted:
            self.nav2_failed('rejected the goal')
            return
        self.goal_handle = handle
        handle.get_result_async().add_done_callback(
            lambda done: self.goal_result(done.result().status, goal_id))

    def goal_result(self, status, goal_id):
        if goal_id != self.goal_id:
            return  # Replaced or cancelled.
        self.goal_active = False
        self.goal_handle = None
        if status != GoalStatus.STATUS_SUCCEEDED:
            self.nav2_failed('could not reach the goal')

    def nav2_failed(self, reason):
        self.get_logger().warn(
            f'Nav2 {reason}; using direct control for {NAV2_RETRY_DELAY} s',
            throttle_duration_sec=5.0)
        self.nav2_retry_time = self.now() + NAV2_RETRY_DELAY
        self.cancel_goal()

    def cancel_goal(self):
        if self.goal_active and self.goal_handle is not None:
            self.goal_handle.cancel_goal_async()
        self.goal_id += 1
        self.goal_active = False
        self.goal_handle = None
        self.awaiting_response = False
        self.last_goal = None
        self.nav2_command_time = None

    # --- Display ---

    def publish_markers(self):
        body = Marker()
        body.header.frame_id = self.map_frame
        body.header.stamp = self.get_clock().now().to_msg()
        body.ns = 'person'
        body.type = Marker.CYLINDER
        body.pose.position.x, body.pose.position.y = self.person
        body.pose.position.z = 0.85
        body.pose.orientation.w = 1.0
        body.scale.x = body.scale.y = 0.4
        body.scale.z = 1.7
        body.color.r, body.color.g, body.color.a = 1.0, 0.5, 0.7
        body.lifetime = Duration(seconds=1.0).to_msg()
        markers = [body]

        if self.heading is not None:
            arrow = Marker()
            arrow.header = body.header
            arrow.ns = 'direction'
            arrow.type = Marker.ARROW
            arrow.pose.orientation.w = 1.0
            x, y = self.person
            arrow.points = [
                Point(x=x, y=y, z=0.1),
                Point(x=x + 0.8 * math.cos(self.heading),
                      y=y + 0.8 * math.sin(self.heading), z=0.1)]
            arrow.scale.x, arrow.scale.y, arrow.scale.z = 0.06, 0.15, 0.15
            arrow.color.g, arrow.color.a = 1.0, 1.0
            arrow.lifetime = body.lifetime
            markers.append(arrow)
        self.marker_pub.publish(MarkerArray(markers=markers))


def main(args=None):
    # A stop must be sent on exit, so rclpy must not close the publisher
    # first. The handler only sets a flag: raising an exception from it could
    # interrupt anything, including that stop.
    stop = []
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))
    node = Nav2FollowerNode()
    try:
        while not stop:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        node.cancel_goal()
        node.cmd_pub.publish(Twist())
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
