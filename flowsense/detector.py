"""Pre-trained vision analysis for accident detection.

Primary engine
--------------
YOLOv4-tiny (COCO, 80 classes) loaded through OpenCV DNN — a real pre-trained
object detector. It localises cars / motorcycles / buses / trucks in sampled
CCTV frames. An accident event is then inferred from vehicle motion, sudden
stop and vehicle-to-vehicle overlap (collision proxy).

Fallback engine
---------------
If OpenCV or the model weights are unavailable, a local frame-difference
motion heuristic keeps the system fully runnable for demonstration. It is
clearly labelled in the API response and dashboard.

The accident inference layer is a rule-based event model on top of the
detector; production deployments replace it with a trained collision classifier
or a YOLOv8 + DeepSORT tracking pipeline.
"""
from __future__ import annotations

import os
import math
import time
import threading
from typing import Any

import numpy as np

from . import config


def _iou(a: list[float], b: list[float]) -> float:
    """Intersection-over-union of two [x1, y1, x2, y2] boxes."""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _imwrite_unicode(path: str, img: np.ndarray) -> bool:
    """cv2.imwrite fails on non-ASCII Windows paths; encode + tofile instead."""
    try:
        import cv2  # local import: cv2 is an optional dependency at boot
        ext = os.path.splitext(path)[1] or ".jpg"
        ok, buf = cv2.imencode(ext, img, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if ok:
            buf.tofile(path)
        return bool(ok)
    except Exception:
        return False


class VisionDetector:
    """Thread-safe lazy loader + video analysis."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._net = None
        self._out_names: list[str] = []
        self._cv2 = None
        self.model_loaded = False
        self.engine_name = "motion-heuristic"
        self._load_attempted = False

    # ------------------------------------------------------------------ load
    def _ensure_cv2(self):
        if self._cv2 is None:
            import cv2  # lazy import so the server boots without cv2
            self._cv2 = cv2
        return self._cv2

    def _load_model(self) -> None:
        if self._load_attempted:
            return
        self._load_attempted = True
        try:
            cv2 = self._ensure_cv2()
            if os.path.exists(config.YOLO_CFG) and os.path.exists(config.YOLO_WEIGHTS):
                net = cv2.dnn.readNetFromDarknet(config.YOLO_CFG, config.YOLO_WEIGHTS)
                try:
                    net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
                    net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
                except Exception:
                    pass
                self._out_names = net.getUnconnectedOutLayersNames()
                self._net = net
                self.model_loaded = True
                self.engine_name = "YOLOv4-tiny · OpenCV DNN · COCO pre-trained"
            else:
                self.engine_name = "motion-heuristic (run download_model.py for YOLOv4-tiny)"
        except Exception as exc:  # pragma: no cover - environment dependent
            self.model_loaded = False
            self.engine_name = f"motion-heuristic (model load failed: {exc.__class__.__name__})"

    # ------------------------------------------------------------- detection
    def _detect_vehicles(self, frame: np.ndarray) -> tuple[list[dict], np.ndarray]:
        """Run YOLOv4-tiny on one frame. Returns (vehicles, annotated_frame)."""
        cv2 = self._cv2
        h, w = frame.shape[:2]
        blob = cv2.dnn.blobFromImage(frame, 1 / 255.0, (416, 416), swapRB=True, crop=False)
        self._net.setInput(blob)
        outputs = self._net.forward(self._out_names)

        boxes, confs, class_ids = [], [], []
        for out in outputs:
            for det in out:
                scores = det[5:]
                cid = int(np.argmax(scores))
                conf = float(scores[cid])
                if conf < 0.30 or cid not in config.VEHICLE_CLASSES:
                    continue
                cx, cy, bw, bh = det[0] * w, det[1] * h, det[2] * w, det[3] * h
                x1, y1 = int(cx - bw / 2), int(cy - bh / 2)
                x2, y2 = int(cx + bw / 2), int(cy + bh / 2)
                boxes.append([x1, y1, x2, y2])
                confs.append(conf)
                class_ids.append(cid)

        vehicles: list[dict] = []
        if boxes:
            idxs = cv2.dnn.NMSBoxes(boxes, confs, 0.30, 0.45)
            idxs = np.array(idxs).flatten() if len(idxs) else []
            for i in idxs:
                x1, y1, x2, y2 = boxes[i]
                vehicles.append({
                    "box": [int(x1), int(y1), int(x2), int(y2)],
                    "conf": round(confs[i], 3),
                    "class": config.VEHICLE_CLASSES[class_ids[i]],
                })
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 230, 180), 2)
                label = f"{config.VEHICLE_CLASSES[class_ids[i]]} {confs[i]:.2f}"
                cv2.putText(frame, label, (x1, max(18, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 230, 180), 2)
        return vehicles, frame

    @staticmethod
    def _max_overlap(vehicles: list[dict]) -> float:
        best = 0.0
        for i in range(len(vehicles)):
            for j in range(i + 1, len(vehicles)):
                best = max(best, _iou(vehicles[i]["box"], vehicles[j]["box"]))
        return round(best, 3)

    # ------------------------------------------------------------ main entry
    def analyze_video(self, video_path: str, incident_id: str,
                      sample_frames: int = 24) -> dict[str, Any]:
        """Analyse a video file and return a structured accident analysis."""
        with self._lock:
            self._load_model()
            cv2 = self._ensure_cv2()

            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                raise RuntimeError("Could not open video file (unsupported codec or corrupt file).")

            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            duration_s = round(total / fps, 1) if total else 0.0

            # Choose evenly spaced frame indices.
            if total > 0:
                indices = [int(i * max(1, total - 1) / (sample_frames - 1))
                           for i in range(sample_frames)]
            else:
                indices = list(range(sample_frames))

            series: list[float] = []
            vehicle_counts: list[int] = []
            overlaps: list[float] = []
            prev_gray = None
            peak_motion = 0.0
            peak_idx = 0
            peak_frame = None
            best_signal = -1.0
            best_impact_frame = None
            best_impact_idx = 0
            top_candidates: list[tuple[float, object]] = []
            sampled = 0

            for n, idx in enumerate(indices):
                if total > 0:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                ok, frame = cap.read()
                if not ok:
                    continue
                sampled += 1
                h, w = frame.shape[:2]

                # Motion energy (frame difference on a small grayscale canvas).
                small = cv2.resize(frame, (320, 180))
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                motion = 0.0
                if prev_gray is not None:
                    diff = cv2.absdiff(gray, prev_gray)
                    motion = float(np.mean(diff)) / 60.0  # 0..~1
                prev_gray = gray

                vehicles: list[dict] = []
                annotated = frame
                if self._net is not None:
                    try:
                        vehicles, annotated = self._detect_vehicles(frame.copy())
                    except Exception:
                        vehicles = []

                overlap = self._max_overlap(vehicles) if vehicles else 0.0
                series.append(round(min(1.0, motion), 4))
                vehicle_counts.append(len(vehicles))
                overlaps.append(overlap)

                if motion > peak_motion:
                    peak_motion = motion
                    peak_idx = n
                    peak_frame = annotated.copy()

                # Collision-impact signal: vehicle overlap dominates, motion spike helps.
                signal = (overlap * 2.0 + motion * 0.8) if vehicles else motion
                if signal > best_signal:
                    best_signal = signal
                    best_impact_idx = n
                    best_impact_frame = annotated.copy()

                # Keep the strongest candidate frames for the evidence gallery.
                if overlap > 0.22 or motion > 0.55:
                    top_candidates.append((signal, annotated.copy()))
                    top_candidates.sort(key=lambda t: t[0], reverse=True)
                    top_candidates = top_candidates[:4]

            cap.release()

            if not series:
                raise RuntimeError("No readable frames could be sampled from the video.")

            peak_motion = round(min(1.0, peak_motion), 4)
            max_overlap = round(max(overlaps or [0.0]), 3)
            max_vehicles = max(vehicle_counts or [0])
            impact_time = round((best_impact_idx / max(1, len(series) - 1)) * duration_s, 1)

            # ---- Conservative accident decision -----------------------------
            # A real collision needs a strong vehicle overlap (collision proxy)
            # or a very abrupt impact spike with nearby vehicles. Ordinary traffic
            # motion alone must NOT raise an alert.
            reasons: list[str] = []
            accident = False
            if self._net is not None:
                if max_overlap >= 0.38:
                    accident = True
                    reasons.append(f"vehicle overlap {max_overlap:.2f} (collision proxy)")
                elif peak_motion >= 0.70 and max_vehicles >= 2 and max_overlap >= 0.20:
                    accident = True
                    reasons.append("abrupt impact motion with overlapping vehicles")
            else:
                # Motion-only fallback (no YOLO): require an extreme spike.
                if peak_motion >= 0.82:
                    accident = True
                    reasons.append("extreme motion spike (heuristic fallback)")

            density = min(1.0, max_vehicles / 6.0)
            if accident:
                confidence = round(min(0.97, 0.74 + 0.18 * min(1.0, max_overlap / 0.6)
                                       + 0.06 * min(1.0, peak_motion)), 3)
                if max_overlap >= 0.50 or confidence >= 0.90:
                    severity = "critical"
                elif confidence >= 0.80:
                    severity = "severe"
                else:
                    severity = "moderate"
            else:
                # Low, honest confidence for normal clips.
                confidence = round(min(0.45, 0.10 + 0.22 * peak_motion
                                       + 0.10 * max_overlap + 0.04 * density), 3)
                severity = "none"

            # ---- Evidence: save frames ONLY when an accident is detected ----
            evidence: list[str] = []
            accident_frame = None
            if accident and best_impact_frame is not None:
                primary = f"{incident_id}_accident.jpg"
                if _imwrite_unicode(os.path.join(config.EVIDENCE_DIR, primary), best_impact_frame):
                    accident_frame = f"/uploads/evidence/{primary}"
                    evidence.append(accident_frame)
                k = 0
                for _sig, frame in top_candidates:
                    if k >= 3:
                        break
                    fname = f"{incident_id}_ev{k+1}.jpg"
                    if _imwrite_unicode(os.path.join(config.EVIDENCE_DIR, fname), frame):
                        url = f"/uploads/evidence/{fname}"
                        if url not in evidence:
                            evidence.append(url)
                            k += 1

            return {
                "engine": self.engine_name,
                "model_loaded": self.model_loaded,
                "accident_detected": accident,
                "accident_reasons": reasons,
                "accident_time_s": impact_time if accident else None,
                "accident_frame": accident_frame,
                "frames_sampled": sampled,
                "duration_s": duration_s,
                "vehicle_count": max_vehicles,
                "peak_motion": peak_motion,
                "max_overlap": max_overlap,
                "impact_time_s": impact_time,
                "confidence": confidence,
                "severity": severity,
                "series": series,
                "evidence": evidence,
                "analyzed_at": time.strftime("%H:%M:%S"),
            }


# Module-level singleton used by the Flask app.
detector = VisionDetector()
