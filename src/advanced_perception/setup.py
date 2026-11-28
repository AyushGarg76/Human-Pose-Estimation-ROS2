from setuptools import find_packages, setup

package_name = 'advanced_perception'

setup(
    name=package_name,
    version='0.0.0',
    options={
        'build_scripts': {
            'executable': '/home/ayush/human_pose_estimation_ws/Human-Pose-Estimation-using-YOLOv8-and-ROS2/.venv/bin/python3'
        }
    },
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='user',
    maintainer_email='user@todo.todo',
    description='TODO: Package description',
    license='TODO: License declaration',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': ['pose_estimation_node = advanced_perception.pose_estimation:main'
        ],
    },
)
