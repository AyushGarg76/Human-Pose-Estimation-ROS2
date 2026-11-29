import cv2
import torch
import time
import csv
import numpy as np

from pathlib import Path
from ultralytics import YOLO

# Paths
IMAGE_DIR = Path("benchmark/images")
MODEL_PATH = Path("yolo11l-pose.pt")
RESULT_DIR = Path("benchmark/results")

RESULT_DIR.mkdir(parents=True, exist_ok=True)

# Device
DEVICE = 0 if torch.cuda.is_available() else "cpu"

print("=" * 50)
print("YOLO11l-Pose Benchmark")
print("=" * 50)

print("GPU:", torch.cuda.get_device_name(0)
      if torch.cuda.is_available() else "CPU")

# Load model
model = YOLO(str(MODEL_PATH))

images = sorted(IMAGE_DIR.glob("*.jpg"))

print("Total images:", len(images))

# Warmup
print("\nWarming up model...")

for img_path in images[:10]:
    model.predict(
        str(img_path),
        imgsz=640,
        device=DEVICE,
        verbose=False
    )

if torch.cuda.is_available():
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()

print("Warmup complete.")

# Benchmark
latencies = []
rows = []

total_people = 0
confidence_values = []

print("\nRunning benchmark...")

for index, img_path in enumerate(images):

    if torch.cuda.is_available():
        torch.cuda.synchronize()

    start = time.perf_counter()

    results = model.predict(
        str(img_path),
        imgsz=640,
        device=DEVICE,
        conf=0.25,
        verbose=False
    )

    if torch.cuda.is_available():
        torch.cuda.synchronize()

    latency = (time.perf_counter() - start) * 1000

    latencies.append(latency)

    keypoints = results[0].keypoints

    if keypoints is not None and keypoints.data.shape[0] > 0:

        people = keypoints.data.shape[0]
        total_people += people

        if keypoints.conf is not None:
            confidence = float(keypoints.conf.mean().item())
            confidence_values.append(confidence)

    else:
        people = 0
        confidence = 0.0

    rows.append({
        "image": img_path.name,
        "latency_ms": latency,
        "people_detected": people,
        "mean_keypoint_confidence": confidence
    })

    if (index + 1) % 25 == 0:
        print(f"Processed {index + 1}/{len(images)}")

# Metrics
latencies = np.array(latencies)

mean_latency = np.mean(latencies)
median_latency = np.median(latencies)
p95_latency = np.percentile(latencies, 95)

fps = 1000 / mean_latency

gpu_memory = (
    torch.cuda.max_memory_allocated() / (1024 ** 2)
    if torch.cuda.is_available() else 0
)

# Save individual results
with open(RESULT_DIR / "yolo11l_frames.csv", "w", newline="") as f:

    writer = csv.DictWriter(f, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

# Save summary
summary = {
    "model": "YOLO11l-Pose",
    "images": len(images),
    "average_latency_ms": mean_latency,
    "median_latency_ms": median_latency,
    "p95_latency_ms": p95_latency,
    "fps": fps,
    "total_people_detected": total_people,
    "average_keypoint_confidence": (
        np.mean(confidence_values) if confidence_values else 0
    ),
    "peak_gpu_memory_MB": gpu_memory
}

with open(RESULT_DIR / "yolo11l_summary.csv", "w", newline="") as f:

    writer = csv.DictWriter(f, fieldnames=summary.keys())
    writer.writeheader()
    writer.writerow(summary)

print("\n" + "=" * 50)
print("BENCHMARK RESULTS")
print("=" * 50)

for key, value in summary.items():
    print(f"{key}: {value}")

print("\nResults saved in:", RESULT_DIR)
