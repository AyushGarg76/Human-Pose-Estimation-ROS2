"""
Follow a person using YOLO pose keypoints and a depth image.

PoseResult has no bounding box, so one is built from the confident keypoints.
Its centre gives the bearing to the person (RGB camera) and the pixel at which
to read their distance (depth camera).

The LiDAR, which cannot see Gazebo actors, stops the robot from driving
forward into obstacles. It cannot see behind the robot, so by default the
robot does not back away from a person who is too close; it only turns.

The topic names below do not all exist in the simulation;
human_following_full.launch.py remaps them to the ones that do. Use the same
remappings when starting this node on its own.
"""

from collections import deque
import math
import signal

from cv_bridge import CvBridge
from custom_msgs.msg import PoseResult
from geometry_msgs.msg import Twist
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import CameraInfo, Image, LaserScan

# Keypoints needed before a detection counts as a person.
MIN_KEYPOINTS = 3
KNEES = (13, 14)  # COCO keypoint ids.
# Without a visible knee, a detection must span this fraction of the image
# height: a real person's knees only leave the view when they are close. This
# rejects portraits; YOLO is confident that the gallery's Mona Lisa is a person.
MIN_SPAN_WITHOUT_KNEES = 0.4
# Half-size in pixels of the depth patch read around the person's centre.
PATCH_RADIUS = 5
# Fraction of the patch that must hold real readings to measure a distance.
MIN_VALID_FRACTION = 0.2
# Readings this close to the depth limit (m) are "nothing in range".
RANGE_MARGIN = 0.02
# Largest time difference (s) between a detection and its depth image.
MAX_DEPTH_AGE = 0.2
# Ignore detections older than this (s). YOLO's first one is, as it warms up.
MAX_DETECTION_AGE = 0.5
# Do not drive forward if the last laser scan is older than this (s).
MAX_SCAN_AGE = 0.5
# Half-width (m) of the path that must be clear. Wider than the robot because
# the gallery bench's seat sticks out 9 cm beyond the part the LiDAR sees.
PATH_HALF_WIDTH = 0.4
# Forward speed allowed per metre of free space before the stop distance.
OBSTACLE_GAIN = 1.5
# A frame's detections arrive one message per person; wait this long (s) for
# all of them before choosing whom to follow.
GROUP_DELAY = 0.05
CONTROL_PERIOD = 0.05


def stamp_to_sec(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


def clamp(value, limit):
    return max(-limit, min(limit, value))


def bounding_box(keypoints, min_confidence, image_height):
    """Return (x_min, y_min, x_max, y_max), or None if not a real person."""
    # YOLO reports keypoints it could not locate at (0, 0).
    visible = [k for k in keypoints
               if k.confidence >= min_confidence and (k.x > 0 or k.y > 0)]
    if len(visible) < MIN_KEYPOINTS:
        return None
    xs = [k.x for k in visible]
    ys = [k.y for k in visible]
    if (not any(k.id in KNEES for k in visible)
            and max(ys) - min(ys) < MIN_SPAN_WITHOUT_KNEES * image_height):
        return None
    return min(xs), min(ys), max(xs), max(ys)


def free_path(scan):
    """Return the distance (m) from the LiDAR to the nearest thing ahead."""
    ranges = np.asarray(scan.ranges)
    angles = scan.angle_min + np.arange(len(ranges)) * scan.angle_increment
    hit = np.isfinite(ranges) & (ranges >= scan.range_min)
    x = ranges[hit] * np.cos(angles[hit])
    y = ranges[hit] * np.sin(angles[hit])
    ahead = x[(x > 0.0) & (np.abs(y) < PATH_HALF_WIDTH)]
    return float(ahead.min()) if ahead.size else math.inf


def rgb_to_depth_pixel(u, v, rgb_k, depth_k, rotated):
    """
    Map an RGB pixel to the depth pixel that looks in the same direction.

    The cameras share a position but not a field of view, and the robot's
    depth camera is also rolled by 90 degrees: image-down in RGB is image-left
    in depth. rgb_k and depth_k are the row-major 3x3 CameraInfo matrices.
    """
    x = (u - rgb_k[2]) / rgb_k[0]
    y = (v - rgb_k[5]) / rgb_k[4]
    if rotated:
        x, y = -y, x
    return (int(round(depth_k[0] * x + depth_k[2])),
            int(round(depth_k[4] * y + depth_k[5])))


def read_depth(depth, u, v, max_range):
    """
    Return the distance (m) around pixel (u, v), or None if unknown.

    Returns max_range if the person is too far away to measure: Gazebo fills
    such pixels with the far clip distance rather than with inf.
    """
    height, width = depth.shape[:2]
    if not (0 <= u < width and 0 <= v < height):
        return None
    patch = depth[max(0, v - PATCH_RADIUS):v + PATCH_RADIUS + 1,
                  max(0, u - PATCH_RADIUS):u + PATCH_RADIUS + 1]
    far = patch >= max_range - RANGE_MARGIN  # Also true for +inf.
    valid = np.isfinite(patch) & (patch > 0.0) & ~far
    if valid.mean() >= MIN_VALID_FRACTION:
        return float(np.median(patch[valid]))
    if far.mean() > 0.5:
        return max_range
    return None


class FollowerNode(Node):

    def __init__(self):
        super().__init__('human_follower')

        def param(name, default):
            return self.declare_parameter(name, default).value

        self.follow_distance = param('follow_distance', 1.5)
        self.max_linear_speed = param('max_linear_speed', 0.5)
        # Reversing is blind. In the gallery it ends with the robot hitting the
        # bench, after which the simulated drive spins out of control.
        self.max_reverse_speed = param('max_reverse_speed', 0.0)
        self.max_angular_speed = param('max_angular_speed', 1.0)
        self.lost_timeout = param('lost_timeout', 2.0)
        self.kp_linear = param('kp_linear', 1.0)
        self.kp_angular = param('kp_angular', 1.5)
        self.min_confidence = param('min_keypoint_confidence', 0.35)
        # Without a new detection, stop driving (but not turning) after this.
        self.drive_timeout = param('drive_timeout', 0.5)
        # Stop this far (m) from obstacles, measured from the LiDAR at the
        # front of the robot. 0 turns obstacle stopping off.
        self.obstacle_stop_distance = param('obstacle_stop_distance', 0.4)
        # Must match the far clip of the depth camera in sensors.xacro.
        self.depth_max_range = param('depth_max_range', 2.0)
        self.depth_rotated = param('depth_rotated', True)

        if self.follow_distance >= self.depth_max_range - RANGE_MARGIN:
            self.get_logger().error(
                f'follow_distance ({self.follow_distance} m) must be below '
                f'the depth camera range ({self.depth_max_range} m): '
                'the robot cannot hold that distance.')

        self.bridge = CvBridge()
        self.rgb_k = None
        self.image_height = None
        self.depth_k = None
        self.scan = None
        self.scan_time = None
        self.depth_images = deque(maxlen=20)
        self.group = []  # Bounding boxes from the newest frame.
        self.group_stamp = None
        self.group_time = None
        self.target_u = None  # Last image column of the followed person.
        self.last_seen = None
        self.command = Twist()

        self.cmd_pub = self.create_publisher(
            Twist, '/deepmind_robot1/cmd_vel', 10)
        self.create_subscription(
            PoseResult, '/yolov8_pose_results', self.pose_callback, 10)
        self.create_subscription(
            Image, '/deepmind_robot1/depth/image_raw',
            self.depth_images.append, qos_profile_sensor_data)
        self.create_subscription(
            CameraInfo, '/deepmind_robot1/camera_info',
            self.rgb_info_callback, qos_profile_sensor_data)
        self.create_subscription(
            CameraInfo, '/deepmind_robot1/depth/camera_info',
            self.depth_info_callback, qos_profile_sensor_data)
        self.create_subscription(
            LaserScan, '/deepmind_robot1/laser_scan',
            self.scan_callback, qos_profile_sensor_data)
        self.create_timer(CONTROL_PERIOD, self.control_callback)

        self.get_logger().info(
            f'Following at {self.follow_distance} m; waiting for a person')

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def rgb_info_callback(self, msg):
        self.rgb_k = msg.k
        self.image_height = msg.height

    def depth_info_callback(self, msg):
        self.depth_k = msg.k

    def scan_callback(self, msg):
        self.scan = msg
        self.scan_time = self.now()

    def pose_callback(self, msg):
        if self.rgb_k is None:
            return
        stamp = stamp_to_sec(msg.header.stamp)
        age = self.now() - stamp
        if age > MAX_DETECTION_AGE:
            self.get_logger().warn(
                f'Ignoring a detection that is {age:.2f} s old '
                '(is use_sim_time set?)', throttle_duration_sec=5.0)
            return
        if stamp != self.group_stamp:
            self.process_group()
            self.group_stamp = stamp
            self.group_time = self.now()
        box = bounding_box(
            msg.keypoints, self.min_confidence, self.image_height)
        if box is not None:
            self.group.append(box)

    def process_group(self):
        """Choose a person from the collected frame and update the command."""
        boxes, self.group = self.group, []
        if not boxes:
            return

        if self.target_u is None:
            # No current target: take the largest (usually nearest) person.
            box = max(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        else:
            box = min(boxes,
                      key=lambda b: abs((b[0] + b[2]) / 2 - self.target_u))
        u = (box[0] + box[2]) / 2
        v = (box[1] + box[3]) / 2

        if self.target_u is None:
            self.get_logger().info('Person found, following')
        self.target_u = u
        self.last_seen = self.now()

        # Positive when the person is to the left, like angular.z.
        bearing = math.atan2(self.rgb_k[2] - u, self.rgb_k[0])
        distance = self.measure_distance(u, v)

        command = Twist()
        command.angular.z = clamp(
            self.kp_angular * bearing, self.max_angular_speed)
        # With no distance (e.g. outside the narrower depth view), only turn.
        if distance is not None:
            speed = self.kp_linear * (distance - self.follow_distance)
            command.linear.x = max(
                -self.max_reverse_speed, min(self.max_linear_speed, speed))
        self.command = command

        text = 'unknown' if distance is None else f'{distance:.2f} m'
        self.get_logger().info(
            f'bearing {math.degrees(bearing):+.0f} deg, distance {text} -> '
            f'linear {command.linear.x:+.2f}, angular {command.angular.z:+.2f}',
            throttle_duration_sec=1.0)

    def measure_distance(self, u, v):
        if self.depth_k is None or not self.depth_images:
            return None
        # YOLO takes time, so use the depth image from when the frame was
        # taken rather than the newest one.
        msg = min(self.depth_images, key=lambda m: abs(
            stamp_to_sec(m.header.stamp) - self.group_stamp))
        age = abs(stamp_to_sec(msg.header.stamp) - self.group_stamp)
        if age > MAX_DEPTH_AGE:
            self.get_logger().warn(
                f'No depth image matches the detection ({age:.2f} s apart)',
                throttle_duration_sec=5.0)
            return None

        depth = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
        if msg.encoding == '16UC1':  # Millimetres.
            depth = depth.astype(np.float32) / 1000.0
        depth_u, depth_v = rgb_to_depth_pixel(
            u, v, self.rgb_k, self.depth_k, self.depth_rotated)
        return read_depth(depth, depth_u, depth_v, self.depth_max_range)

    def control_callback(self):
        now = self.now()
        if self.group and now - self.group_time >= GROUP_DELAY:
            self.process_group()

        if self.last_seen is None:
            return  # Nobody seen yet: leave cmd_vel free, e.g. for teleop.

        unseen = now - self.last_seen
        if unseen > self.lost_timeout:
            if self.target_u is not None:
                self.get_logger().info('Person lost, stopping')
            self.target_u = None
            self.command = Twist()
        elif unseen > self.drive_timeout:
            # Keep turning to where the person went, but do not drive blind.
            self.command.linear.x = 0.0

        safe = Twist()
        safe.angular.z = self.command.angular.z
        safe.linear.x = min(self.command.linear.x, self.forward_limit(now))
        self.cmd_pub.publish(safe)

    def forward_limit(self, now):
        """Return the highest safe forward speed (m/s) given the LiDAR."""
        if self.obstacle_stop_distance <= 0.0:
            return self.max_linear_speed
        if self.scan is None or now - self.scan_time > MAX_SCAN_AGE:
            self.get_logger().warn('No recent laser scan, not driving forward',
                                   throttle_duration_sec=5.0)
            return 0.0
        gap = free_path(self.scan) - self.obstacle_stop_distance
        if gap <= 0.0 < self.command.linear.x:
            self.get_logger().info('Obstacle ahead, not driving forward',
                                   throttle_duration_sec=2.0)
        return max(0.0, OBSTACLE_GAIN * gap)


def interrupt_once(signum, frame):
    """Stop the node, ignoring repeats that could block the stop command."""
    # Ctrl+C on a launch file can signal this process twice.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    raise KeyboardInterrupt


def main(args=None):
    # Gazebo keeps applying the last command, so a stop must be sent on exit.
    # rclpy's own signal handlers would close the publisher before that.
    rclpy.init(args=args, signal_handler_options=SignalHandlerOptions.NO)
    node = FollowerNode()
    signal.signal(signal.SIGINT, interrupt_once)
    signal.signal(signal.SIGTERM, interrupt_once)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.cmd_pub.publish(Twist())
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
