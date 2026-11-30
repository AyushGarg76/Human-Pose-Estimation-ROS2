from glob import glob

from setuptools import find_packages, setup

package_name = 'human_follower'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/rviz', glob('rviz/*.rviz')),
        # In lib, so that 'ros2 run human_follower save_map.sh' works.
        ('lib/' + package_name, glob('scripts/*.sh')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='user',
    maintainer_email='user@todo.todo',
    description='Follows a person using YOLO pose detections and a depth camera.',
    license='TODO: License declaration',
    entry_points={
        'console_scripts': [
            'follower_node = human_follower.follower_node:main',
        ],
    },
)
