import sys
if sys.prefix == '/usr':
    sys.real_prefix = sys.prefix
    sys.prefix = sys.exec_prefix = '/home/ayush/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/install/advanced_perception'
