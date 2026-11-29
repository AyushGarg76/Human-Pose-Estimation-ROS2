#!/home/ayush/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/.venv/bin/python3

import os
import numpy as np
import torch

from ultralytics import YOLO

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data

from sensor_msgs.msg import Image
from cv_bridge import CvBridge

from message_filters import Subscriber, ApproximateTimeSynchronizer

from custom_msgs.msg import PoseKeypoint, PoseResult

from message_filters import Subscriber, ApproximateTimeSynchronizer
from geometry_msgs.msg import PointStamped

class PoseEstimationNode(Node):

    def __init__(self):

        super().__init__("pose_estimation_node")

        # -----------------------------------------
        # 1. Load YOLOv8 Pose Model
        # -----------------------------------------

        model_path = os.path.expanduser(
            "~/human_pose_estimation_ws/"
            "Human-Pose-Estimation-using-YOLOv8-and-ROS2/"
            "src/advanced_perception/data/yolov8n-pose.pt"
        )

        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"YOLO model not found: {model_path}"
            )

        self.model = YOLO(model_path)

        # -----------------------------------------
        # 2. GPU Configuration
        # -----------------------------------------

        self.device = 0 if torch.cuda.is_available() else "cpu"

        self.get_logger().info(
            f"YOLOv8 loaded. Device: {self.device}"
        )

        if torch.cuda.is_available():

            self.get_logger().info(
                f"GPU: {torch.cuda.get_device_name(0)}"
            )

        self.bridge = CvBridge()

        # -----------------------------------------
        # 3. COCO 17 Keypoint Names
        # -----------------------------------------

        self.keypoint_names = [
            "Nose",
            "Left Eye",
            "Right Eye",
            "Left Ear",
            "Right Ear",
            "Left Shoulder",
            "Right Shoulder",
            "Left Elbow",
            "Right Elbow",
            "Left Wrist",
            "Right Wrist",
            "Left Hip",
            "Right Hip",
            "Left Knee",
            "Right Knee",
            "Left Ankle",
            "Right Ankle"
        ]

        # -----------------------------------------
        # 4. RGB-D Camera Subscriptions
        # -----------------------------------------

        # RGB Camera Subscription

        self.rgb_sub = Subscriber(
            self,
            Image,
            "/deepmind_robot1/deepmind_robot1_camera/image_raw",
            qos_profile=qos_profile_sensor_data
        )

        # Depth Camera Subscription

        self.depth_sub = Subscriber(
            self,
            Image,
            "/deepmind_robot1_depth_sensor/depth/image_raw",
            qos_profile=qos_profile_sensor_data
        )

        # Synchronize RGB and Depth Images

        self.time_sync = ApproximateTimeSynchronizer(
            [self.rgb_sub, self.depth_sub],
            queue_size=10,
            slop=0.05
        )

        self.time_sync.registerCallback(self.rgbd_callback)

        # -----------------------------------------
        # 5. Publishers
        # -----------------------------------------

        self.pose_publisher = self.create_publisher(
            PoseResult,
            "/yolov8_pose_results",
            10
        )

        self.image_publisher = self.create_publisher(
            Image,
            "/pose_estimation_result",
            10
        )

        # -----------------------------------------
        # 6. Frame Counter
        # -----------------------------------------

        self.frame_count = 0
        self.process_every_n_frames = 2

        self.log_interval = 30

        self.keypoint_confidence_threshold = 0.35

        self.get_logger().info(
            "Human Pose Estimation Node Started"
        )

    # =============================================
    # 7. Main Camera Callback
    # =============================================

    def rgbd_callback(self, rgb_data, depth_data):

        try:

            self.frame_count += 1

            # Convert ROS image to OpenCV image

            img = self.bridge.imgmsg_to_cv2(
                rgb_data,
                desired_encoding="bgr8"
            )

            # -------------------------------------
            # YOLOv8 Pose Inference
            # -------------------------------------

            results = self.model.predict(
                source=img,
                device=self.device,
                imgsz=416,
                conf=0.35,
                verbose=False
            )

            result = results[0]

            # Draw detected skeleton and keypoints

            annotated_frame = result.plot()

            # -------------------------------------
            # Extract Keypoints
            # -------------------------------------

            if result.keypoints is not None:

                all_keypoints = (
                    result.keypoints.xy.cpu().numpy()
                )

                all_confidence = (
                    result.keypoints.conf.cpu().numpy()
                    if result.keypoints.conf is not None
                    else None
                )

                # Number of detected persons

                num_persons = len(all_keypoints)

                # ---------------------------------
                # Process Each Detected Person
                # ---------------------------------

                for person_idx, person_keypoints in enumerate(
                    all_keypoints
                ):

                    pose_result = PoseResult()

                    pose_result.header = rgb_data.header

                    if all_confidence is not None:

                        confidence = all_confidence[person_idx]

                    else:

                        confidence = np.zeros(
                            len(person_keypoints)
                        )

                    # ---------------------------------
                    # Publish All Keypoints
                    # ---------------------------------

                    for idx, kpt in enumerate(person_keypoints):

                        keypoint = PoseKeypoint()

                        keypoint.id = idx

                        keypoint.x = float(kpt[0])

                        keypoint.y = float(kpt[1])

                        keypoint.confidence = float(
                            confidence[idx]
                        )

                        pose_result.keypoints.append(keypoint)

                    # Publish pose result

                    self.pose_publisher.publish(pose_result)

                    # ---------------------------------
                    # Log All 17 Keypoints
                    # ---------------------------------

                    if self.frame_count % self.log_interval == 0:

                        self.get_logger().info(
                            f"Person {person_idx + 1}: "
                            f"Detected {len(person_keypoints)} keypoints"
                        )

                        for idx, kpt in enumerate(person_keypoints):

                            name = self.keypoint_names[idx]

                            x, y = kpt

                            conf = confidence[idx]

                            status = (
                                "DETECTED"
                                if conf >= self.keypoint_confidence_threshold
                                else "LOW CONFIDENCE"
                            )

                            self.get_logger().info(
                                f"{name}: "
                                f"X={x:.1f}, "
                                f"Y={y:.1f}, "
                                f"Confidence={conf:.3f}, "
                                f"Status={status}"
                            )

                    # ---------------------------------
                    # Calculate Joint Angles
                    # ---------------------------------

                    if len(person_keypoints) >= 17:

                        # Left elbow
                        left_elbow_angle = self.calculate_angle(
                            person_keypoints,
                            confidence,
                            5, 7, 9
                        )

                        # Right elbow
                        right_elbow_angle = self.calculate_angle(
                            person_keypoints,
                            confidence,
                            6, 8, 10
                        )

                        if self.frame_count % self.log_interval == 0:

                            if left_elbow_angle is not None:

                                self.get_logger().info(
                                    f"Left Elbow Angle: "
                                    f"{left_elbow_angle:.2f} degrees"
                                )

                            if right_elbow_angle is not None:

                                self.get_logger().info(
                                    f"Right Elbow Angle: "
                                    f"{right_elbow_angle:.2f} degrees"
                                )

                # ---------------------------------
                # Person Detection Summary
                # ---------------------------------

                if (
                    self.frame_count % self.log_interval == 0
                    and num_persons > 0
                ):

                    self.get_logger().info(
                        f"Total persons detected: {num_persons}"
                    )

            # -------------------------------------
            # Publish Annotated Camera Image
            # -------------------------------------

            img_msg = self.bridge.cv2_to_imgmsg(
                annotated_frame,
                encoding="bgr8"
            )

            img_msg.header = rgb_data.header

            self.image_publisher.publish(img_msg)

        except Exception as e:

            self.get_logger().error(
                f"Pose estimation error: {str(e)}"
            )

    # =============================================
    # 8. Joint Angle Calculation
    # =============================================

    def calculate_angle(
        self,
        keypoints,
        confidence,
        i,
        j,
        k
    ):

        # Check keypoint confidence

        if min(
            confidence[i],
            confidence[j],
            confidence[k]
        ) < self.keypoint_confidence_threshold:

            return None

        # Extract coordinates

        p1 = np.array(keypoints[i], dtype=float)

        p2 = np.array(keypoints[j], dtype=float)

        p3 = np.array(keypoints[k], dtype=float)

        # Calculate vectors

        v1 = p1 - p2

        v2 = p3 - p2

        # Calculate denominator

        denominator = (
            np.linalg.norm(v1) *
            np.linalg.norm(v2)
        )

        if denominator < 1e-6:

            return None

        # Calculate cosine

        cosine = np.dot(v1, v2) / denominator

        cosine = np.clip(cosine, -1.0, 1.0)

        # Calculate angle

        angle = np.degrees(
            np.arccos(cosine)
        )

        return angle


# =============================================
# 9. Main Function
# =============================================

def main(args=None):

    rclpy.init(args=args)

    node = PoseEstimationNode()

    try:

        rclpy.spin(node)

    except KeyboardInterrupt:

        pass

    finally:

        node.destroy_node()

        rclpy.shutdown()


if __name__ == "__main__":

    main()