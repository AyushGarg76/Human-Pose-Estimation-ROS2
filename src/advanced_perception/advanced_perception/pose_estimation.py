#!/home/ayush/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/.venv/bin/python3

import os
import numpy as np

from ultralytics import YOLO

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data

from sensor_msgs.msg import Image
from cv_bridge import CvBridge

from custom_msgs.msg import PoseKeypoint, PoseResult


class PoseEstimationNode(Node):

    def __init__(self):
        super().__init__("pose_estimation_node")

        # YOLOv8 Pose Model
        model_path = os.path.expanduser(
            "~/human_pose_estimation_ws/"
            "Human-Pose-Estimation-using-YOLOv8-and-ROS2/"
            "src/advanced_perception/data/yolov8n-pose.pt"
        )

        self.model = YOLO(model_path)

        # Use CUDA if available
        import torch
        self.device = 0 if torch.cuda.is_available() else "cpu"

        self.get_logger().info(
            f"YOLOv8 loaded. Device: {self.device}"
        )

        self.bridge = CvBridge()

        # Camera subscription
        self.subscription = self.create_subscription(
            Image,
            "/deepmind_robot1/deepmind_robot1_camera/image_raw",
            self.callback,
            qos_profile_sensor_data
        )

        # Publishers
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

        self.get_logger().info("Human Pose Estimation Node Started")

    def callback(self, data):

        try:
            img = self.bridge.imgmsg_to_cv2(
                data,
                desired_encoding="bgr8"
            )

            results = self.model.predict(
                source=img,
                device=self.device,
                imgsz=640,
                conf=0.35,
                verbose=False
            )

            annotated_frame = results[0].plot()

            if results[0].keypoints is not None:

                all_keypoints = results[0].keypoints.xy.cpu().numpy()

                all_confidence = (
                    results[0].keypoints.conf.cpu().numpy()
                    if results[0].keypoints.conf is not None
                    else None
                )

                for person_idx, person_keypoints in enumerate(all_keypoints):

                    pose_result = PoseResult()

                    pose_result.header = data.header

                    confidence = (
                        all_confidence[person_idx]
                        if all_confidence is not None
                        else np.zeros(len(person_keypoints))
                    )

                    for idx, kpt in enumerate(person_keypoints):

                        keypoint = PoseKeypoint()

                        keypoint.id = idx
                        keypoint.x = float(kpt[0])
                        keypoint.y = float(kpt[1])
                        keypoint.confidence = float(confidence[idx])

                        pose_result.keypoints.append(keypoint)

                    self.pose_publisher.publish(pose_result)

                    # COCO keypoints:
                    # 5 = Left shoulder
                    # 7 = Left elbow
                    # 9 = Left wrist

                    if len(person_keypoints) >= 10:
                        self.calculate_angle(
                            person_keypoints,
                            confidence,
                            5, 7, 9
                        )

            # Publish annotated image even when no person is detected
            img_msg = self.bridge.cv2_to_imgmsg(
                annotated_frame,
                encoding="bgr8"
            )

            img_msg.header = data.header

            self.image_publisher.publish(img_msg)

        except Exception as e:
            self.get_logger().error(
                f"Pose estimation error: {str(e)}"
            )

    def calculate_angle(self, keypoints, confidence, i, j, k):

        # Ignore unreliable keypoints
        if min(confidence[i], confidence[j], confidence[k]) < 0.35:
            return

        p1 = np.array(keypoints[i], dtype=float)
        p2 = np.array(keypoints[j], dtype=float)
        p3 = np.array(keypoints[k], dtype=float)

        v1 = p1 - p2
        v2 = p3 - p2

        denominator = np.linalg.norm(v1) * np.linalg.norm(v2)

        if denominator < 1e-6:
            return

        cosine = np.dot(v1, v2) / denominator
        cosine = np.clip(cosine, -1.0, 1.0)

        angle = np.degrees(np.arccos(cosine))

        self.get_logger().info(
            f"Left elbow angle: {angle:.2f} degrees"
        )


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
