"""FlowSense AI — Flask application entry point.

Run:
    pip install -r requirements.txt
    python download_model.py        # optional, enables real YOLOv4-tiny
    python app.py
Then open http://127.0.0.1:8000

The dashboard is a single-page sci-fi command centre:
  * Top row  : Map 1 — pick a position + upload a CCTV clip for AI analysis
               Map 2 — live city roads, accident zones, detours and moving units
  * Bottom   : Hospital / Ambulance / Police rooms with verify-and-send-help,
               ETA countdown and driver broadcast.
"""
from __future__ import annotations

import os
import time
import uuid

from flask import Flask, jsonify, render_template, request, send_from_directory

from flowsense import config, __team__
from flowsense.detector import detector
from flowsense.emergency import manager
from flowsense import traffic

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024

# Pre-load the pre-trained vision model so /api/health reports the active engine.
detector._load_model()


# --------------------------------------------------------------------------- pages
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/public")
def public_map():
    """Public-facing Map 2-only live traffic interface."""
    return render_template("public.html")


# --------------------------------------------------------------------------- health
@app.route("/api/health")
def health():
    return jsonify({
        "ok": True,
        "service": "FlowSense AI Command Center",
        "team": __team__,
        "vision_engine": detector.engine_name,
        "model_loaded": detector.model_loaded,
        "server_time": time.strftime("%H:%M:%S"),
    })


# --------------------------------------------------------------------------- traffic
@app.route("/api/roads")
def roads():
    try:
        lat = float(request.args.get("lat", config.CITY_CENTER[0]))
        lng = float(request.args.get("lng", config.CITY_CENTER[1]))
    except ValueError:
        lat, lng = config.CITY_CENTER
    try:
        tick = float(request.args.get("tick", 0.0))
    except ValueError:
        tick = 0.0
    return jsonify(traffic.roads_payload((lat, lng), tick))


# --------------------------------------------------------------------------- test clips
@app.route("/api/test-videos")
def test_videos():
    items = []
    if os.path.isdir(config.TEST_VIDEO_DIR):
        for fn in sorted(os.listdir(config.TEST_VIDEO_DIR)):
            if os.path.splitext(fn)[1].lower() in config.ALLOWED_EXT:
                p = os.path.join(config.TEST_VIDEO_DIR, fn)
                items.append({"name": fn, "size_mb": round(os.path.getsize(p) / 1048576, 1)})
    return jsonify({"ok": True, "videos": items})


@app.route("/test-videos/<path:filename>")
def serve_test_video(filename: str):
    return send_from_directory(config.TEST_VIDEO_DIR, filename)


# --------------------------------------------------------------------------- destination routing
@app.route("/api/route", methods=["POST"])
def route():
    data = request.get_json(silent=True) or {}

    def _num(key):
        try:
            return float(data.get(key))
        except (TypeError, ValueError):
            return None

    slat, slng = _num("start_lat"), _num("start_lng")
    dlat, dlng = _num("dest_lat"), _num("dest_lng")

    inc = None
    iid = data.get("incident_id")
    if iid:
        inc = manager.get_incident(iid)
    if inc:
        roads = inc["roads"]
        blocked = inc["detour"].get("blocked_road_id")
        if slat is None or slng is None:
            slat, slng = inc["lat"], inc["lng"]
    else:
        center = (slat or config.CITY_CENTER[0], slng or config.CITY_CENTER[1])
        roads = traffic.generate_roads(center)
        blocked = None

    if None in (slat, slng, dlat, dlng):
        return jsonify({"ok": False, "error": "start_lat/start_lng/dest_lat/dest_lng required"}), 400

    try:
        result = traffic.osrm_route((slat, slng), (dlat, dlng), inc)
    except Exception:
        # offline / OSRM unreachable: deterministic congestion-aware graph fallback
        result = traffic.build_route((slat, slng), (dlat, dlng), roads, blocked)
        result["note"] = (result.get("note", "") + " · offline demo graph fallback").strip(" ·")
    return jsonify({"ok": True, "route": result})


# --------------------------------------------------------------------------- analysis
@app.route("/api/analyze", methods=["POST"])
def analyze():
    upload = request.files.get("video")
    if upload is None or not upload.filename:
        return jsonify({"ok": False, "error": "No video file uploaded."}), 400

    ext = os.path.splitext(upload.filename)[1].lower()
    if ext not in config.ALLOWED_EXT:
        return jsonify({"ok": False, "error": f"Unsupported format {ext}. Use MP4/WebM/MOV/MKV/AVI."}), 400

    try:
        lat = float(request.form.get("lat", config.CITY_CENTER[0]))
        lng = float(request.form.get("lng", config.CITY_CENTER[1]))
    except ValueError:
        lat, lng = config.CITY_CENTER

    iid = "FS-" + str(int(time.time()))[-6:] + uuid.uuid4().hex[:2].upper()
    saved_name = f"{iid}{ext}"
    save_path = os.path.join(config.UPLOAD_DIR, saved_name)
    upload.save(save_path)

    try:
        analysis = detector.analyze_video(save_path, iid)
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Video analysis failed: {exc}"}), 500

    # Conservative gate: no collision detected -> do NOT create an incident.
    if not analysis.get("accident_detected"):
        return jsonify({
            "ok": True,
            "accident": False,
            "incident": None,
            "analysis": analysis,
            "message": "No accident detected in this clip.",
        })

    incident = manager.create_incident(
        lat, lng, analysis,
        video_name=upload.filename,
        video_url=f"/uploads/{saved_name}",
    )
    return jsonify({"ok": True, "accident": True, "incident": incident})


@app.route("/api/incident/simulate", methods=["POST"])
def simulate():
    data = request.get_json(silent=True) or {}
    try:
        lat = float(data["lat"]) if data.get("lat") is not None else None
        lng = float(data["lng"]) if data.get("lng") is not None else None
    except (TypeError, ValueError):
        lat = lng = None
    incident = manager.simulate_incident(lat=lat, lng=lng)
    return jsonify({"ok": True, "incident": incident})


# --------------------------------------------------------------------------- state
@app.route("/api/state")
def state():
    return jsonify({"ok": True, **manager.snapshot()})


# --------------------------------------------------------------------------- dispatch
@app.route("/api/incident/<iid>/verify", methods=["POST"])
def verify(iid: str):
    data = request.get_json(silent=True) or {}
    try:
        inc = manager.verify_hospital(
            iid,
            severity=data.get("severity", "moderate"),
            notes=data.get("notes", ""),
            dispatch=bool(data.get("dispatch", True)),
        )
    except KeyError:
        return jsonify({"ok": False, "error": "Incident not found."}), 404
    return jsonify({"ok": True, "incident": inc})


@app.route("/api/incident/<iid>/ambulance", methods=["POST"])
def ambulance(iid: str):
    data = request.get_json(silent=True) or {}
    status = data.get("status", "onscene")
    try:
        inc = manager.set_ambulance_status(iid, status)
    except KeyError:
        return jsonify({"ok": False, "error": "Incident or ambulance not found."}), 404
    return jsonify({"ok": True, "incident": inc})


@app.route("/api/incident/<iid>/police/verify", methods=["POST"])
def police_verify(iid: str):
    data = request.get_json(silent=True) or {}
    try:
        inc = manager.verify_police(
            iid,
            notes=data.get("notes", ""),
            dispatch=bool(data.get("dispatch", True)),
        )
    except KeyError:
        return jsonify({"ok": False, "error": "Incident not found."}), 404
    return jsonify({"ok": True, "incident": inc})


@app.route("/api/incident/<iid>/police", methods=["POST"])
def police(iid: str):
    data = request.get_json(silent=True) or {}
    try:
        inc = manager.set_police(
            iid,
            closed=data.get("closed") if "closed" in data else None,
            green=data.get("green") if "green" in data else None,
        )
    except KeyError:
        return jsonify({"ok": False, "error": "Incident not found."}), 404
    return jsonify({"ok": True, "incident": inc})


@app.route("/api/incident/<iid>/broadcast", methods=["POST"])
def broadcast(iid: str):
    try:
        inc = manager.broadcast(iid)
    except KeyError:
        return jsonify({"ok": False, "error": "Incident not found."}), 404
    return jsonify({"ok": True, "incident": inc})


# --------------------------------------------------------------------------- files
@app.route("/uploads/<path:filename>")
def uploads(filename: str):
    return send_from_directory(config.UPLOAD_DIR, filename)


if __name__ == "__main__":
    print("=" * 64)
    print("  FlowSense AI — Traffic Management & Accident Alert System")
    print("  Team DevDynamos · Command Center")
    print(f"  Vision engine: {detector.engine_name}")
    print("  Open: http://127.0.0.1:8000")
    print("=" * 64)
    app.run(host="127.0.0.1", port=8000, threaded=True, debug=False)
