#!/usr/bin/env bash
# Save the SLAM map as <name>.pgm and <name>.yaml. Usage: save_map.sh [name or path] (default: gallery_map, here)
ros2 run nav2_map_server map_saver_cli -t /map -f "${1:-gallery_map}" --ros-args -p save_map_timeout:=10.0
