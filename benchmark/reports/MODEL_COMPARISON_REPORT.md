# Human Pose Model Benchmark — Comparison Report

**Project:** Vision-Based Human Following Robot (simulation-first ROS 2 project)  
**Benchmark date:** 30 November 2026  
**Hardware:** NVIDIA GeForce GTX 1650 Laptop GPU (4 GB VRAM)  
**Software reported:** Ubuntu 22.04, Python 3.10, PyTorch 2.10.0+cu128, Ultralytics 8.4.220  
**Dataset:** 248 extracted RGB frames, 640 × 480 pixels; inference size 640.

## Executive summary

Seven pretrained pose-estimation variants were benchmarked on the same 248 extracted frames. **YOLO11n-Pose is the provisional deployment candidate** because it achieved the highest measured throughput (106.86 FPS), lowest average latency (9.36 ms), and lowest P95 latency (11.80 ms) in this offline image benchmark.

This is a systems-performance choice, **not a demonstrated accuracy winner**. No ground-truth keypoint annotations were used, so pose accuracy, precision, recall, and mAP were not measured. The final model still requires visual validation and testing in the live ROS 2 + Gazebo pipeline.

## Results

| Model | Avg latency (ms) | Median (ms) | P95 (ms) | FPS | People counted | Mean keypoint confidence | Peak GPU memory (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| YOLOv8n-Pose | 11.40 | 11.48 | 13.24 | 87.74 | 175 | 0.6970 | 27.88 |
| YOLOv8s-Pose | 21.80 | 21.50 | 24.41 | 45.87 | 161 | 0.7144 | 71.35 |
| YOLOv8m-Pose | 45.70 | 45.37 | 48.67 | 21.88 | 161 | 0.7202 | 147.60 |
| **YOLO11n-Pose** | **9.36** | **8.99** | **11.80** | **106.86** | 169 | 0.6955 | 60.85 |
| YOLO11s-Pose | 15.48 | 15.64 | 15.92 | 64.13 | 162 | 0.6991 | 101.58 |
| YOLO11m-Pose | 36.19 | 36.23 | 36.69 | 27.63 | 164 | 0.7098 | 172.33 |
| YOLO11l-Pose | 44.66 | 44.69 | 45.19 | 22.39 | 163 | 0.7078 | 201.82 |

## Graphs

### Throughput
![FPS comparison](../figures/fps_comparison.png)

### Average latency
![Latency comparison](../figures/latency_comparison.png)

### Mean keypoint confidence
![Confidence comparison](../figures/confidence_comparison.png)

### Peak GPU memory
![GPU memory comparison](../figures/gpu_memory_comparison.png)

## Interpretation

- **YOLO11n-Pose is the fastest measured variant:** 106.86 FPS and 9.36 ms average latency. Its measured throughput is about 22% higher than YOLOv8n-Pose.
- **YOLO11s-Pose is the secondary candidate:** 64.13 FPS and 15.48 ms average latency; retain it if visual testing shows a robustness advantage.
- Larger variants were slower on this laptop GPU: YOLO11m 27.63 FPS, YOLO11l 22.39 FPS, YOLOv8m 21.88 FPS.
- Mean keypoint confidence is model-reported confidence, **not an accuracy score**.
- `total_people_detected` is the sum of per-frame detections, not unique people and not recall.

## Selection

**Selected provisional model: `yolo11n-pose.pt` (YOLO11n-Pose).** It offers the best observed inference speed/latency on the GTX 1650, which is valuable for keeping the perception loop responsive while reserving compute for depth processing, tracking, ROS 2, and Gazebo.

**Fallback for evaluation:** `yolo11s-pose.pt`. Reconsider the selection if YOLO11n misses important poses or is unstable under occlusion, low light, or distant-person conditions.

## Methodology

- 248 JPEG frames were extracted from the Gazebo RGB camera stream; inspected sample dimensions were 640 × 480.
- Ultralytics `YOLO` inference used `imgsz=640`, GPU device 0 when CUDA was available, and `conf=0.25`.
- 10 warm-up predictions were run before measurement.
- Frames were processed individually (batch size 1); CUDA synchronization was used before and after timed inference.
- Average, median, and P95 latency were calculated; FPS = `1000 / average_latency_ms`.
- Peak GPU memory used PyTorch `torch.cuda.max_memory_allocated()` after resetting peak stats following warm-up.

## Limitations

1. Offline per-image inference only; this is not end-to-end ROS 2 node latency or live camera FPS.
2. No ground-truth keypoint annotations: pose mAP, precision, recall, and localization error are unavailable.
3. Confidence values are not calibrated accuracy metrics.
4. Detection totals are summed across frames and do not identify unique people.
5. RGB-depth synchronization, ROS transport, tracking, visualization, and robot-control latency are not included.
6. GPU memory is PyTorch peak allocated memory, not total system VRAM; Gazebo and desktop processes also consume GPU memory.
7. Runs happened at different times. A publication-grade comparison should rerun all models in alternating order under identical controlled conditions.
8. The YOLOv8n summary was reconstructed from the terminal output after the results directory was reused. Keep the terminal logs and raw CSVs as provenance.

## Next validation

1. Create side-by-side annotated outputs for YOLOv8n, YOLO11n, and YOLO11s on identical frames.
2. Inspect low light, partial occlusion, distant people, motion blur, and image-edge cases.
3. For quantitative accuracy, annotate a representative subset with keypoints and calculate OKS-based pose mAP.
4. Test YOLO11n in the ROS 2 node with RGB-depth synchronization; record output rate, dropped frames, depth validity, and target-position stability.
5. Validate the full human-following pipeline while navigation and collision avoidance are active in Gazebo.

## Reproducibility

See [`results/combined_model_summary.csv`](../results/combined_model_summary.csv). Large `.pt` checkpoints should generally not be committed; document their source and keep binaries outside version control unless needed.

## References

- [Ultralytics YOLO11 documentation](https://docs.ultralytics.com/models/yolo11)
- [Ultralytics pose task documentation](https://docs.ultralytics.com/tasks/pose)
