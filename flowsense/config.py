"""Global configuration and filesystem layout for FlowSense AI."""
from __future__ import annotations

import os

# --- Paths -----------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
EVIDENCE_DIR = os.path.join(UPLOAD_DIR, "evidence")
MODEL_DIR = os.path.join(BASE_DIR, "models")
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEST_VIDEO_DIR = os.path.join(BASE_DIR, "test_videos")

YOLO_CFG = os.path.join(MODEL_DIR, "yolov4-tiny.cfg")
YOLO_WEIGHTS = os.path.join(MODEL_DIR, "yolov4-tiny.weights")

for _d in (UPLOAD_DIR, EVIDENCE_DIR, MODEL_DIR, TEST_VIDEO_DIR):
    os.makedirs(_d, exist_ok=True)

# --- Uploads ---------------------------------------------------------------
ALLOWED_EXT = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v"}
MAX_UPLOAD_MB = 200

# --- City / map defaults ---------------------------------------------------
# Default tactical centre (Shanghai). The dashboard map can be panned and any
# position can be picked; the traffic engine regenerates roads around it.
CITY_CENTER = (31.2304, 121.4737)
MAP_ZOOM = 14

# --- Emergency services (demo stations, relative to the incident centre) ---
HOSPITAL_OFFSET = (0.0062, 0.0058)   # lat, lng
POLICE_OFFSET = (-0.0074, 0.0046)

# --- Dispatch simulation ---------------------------------------------------
AMBULANCE_SPEED_KMH = 42.0
POLICE_SPEED_KMH = 55.0
# Simulated clock acceleration: 1 real second = SIM_TIME_SCALE service seconds.
SIM_TIME_SCALE = 6.0

# --- Model download URLs (used by download_model.py) -----------------------
MODEL_URLS = {
    "cfg": "https://raw.githubusercontent.com/AlexeyAB/darknet/master/cfg/yolov4-tiny.cfg",
    "weights": "https://github.com/AlexeyAB/darknet/releases/download/darknet_yolo_v4_pre/yolov4-tiny.weights",
}

# COCO class ids used by YOLOv4-tiny for road vehicles.
VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
