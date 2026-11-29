## Pose Model Benchmark (GTX 1650)

Seven pretrained pose models were benchmarked on 248 Gazebo RGB frames (640 × 480), with inference size 640. This measures offline per-image inference performance, not ground-truth pose accuracy.

| Model | Avg. latency | FPS | P95 latency | Mean keypoint confidence |
|---|---:|---:|---:|---:|
| YOLOv8n-Pose | 11.40 ms | 87.74 | 13.24 ms | 0.6970 |
| YOLOv8s-Pose | 21.80 ms | 45.87 | 24.41 ms | 0.7144 |
| YOLOv8m-Pose | 45.70 ms | 21.88 | 48.67 ms | 0.7202 |
| **YOLO11n-Pose** | **9.36 ms** | **106.86** | **11.80 ms** | 0.6955 |
| YOLO11s-Pose | 15.48 ms | 64.13 | 15.92 ms | 0.6991 |
| YOLO11m-Pose | 36.19 ms | 27.63 | 36.69 ms | 0.7098 |
| YOLO11l-Pose | 44.66 ms | 22.39 | 45.19 ms | 0.7078 |

**Provisional selection: YOLO11n-Pose (`yolo11n-pose.pt`)** — highest measured throughput and lowest latency on the GTX 1650. YOLO11s-Pose is retained as a fallback for visual robustness testing.

> Mean keypoint confidence is not a ground-truth accuracy metric. No precision, recall, or pose mAP was measured because the 248-frame set was not annotated. Validate the selected model in the live ROS 2 + Gazebo pipeline before treating this as a final accuracy decision.

Full report: [`benchmark/reports/MODEL_COMPARISON_REPORT.md`](benchmark/reports/MODEL_COMPARISON_REPORT.md)

Figures:
- ![FPS](benchmark/figures/fps_comparison.png)
- ![Latency](benchmark/figures/latency_comparison.png)
- ![Confidence](benchmark/figures/confidence_comparison.png)
- ![GPU memory](benchmark/figures/gpu_memory_comparison.png)

Summary data: [`benchmark/results/combined_model_summary.csv`](benchmark/results/combined_model_summary.csv)

See [Ultralytics pose metrics](https://docs.ultralytics.com/tasks/pose) for ground-truth pose evaluation.
