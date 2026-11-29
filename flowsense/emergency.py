"""Emergency response orchestration: hospital verification, ambulance and
police dispatch, live unit movement, driver broadcast and the event feed.

All state is in-memory and thread-safe for the Flask dev server. The frontend
polls /api/state once per second; unit positions and ETA are computed from the
elapsed simulation clock so vehicles visibly move on map 2.
"""
from __future__ import annotations

import math
import threading
import time
import uuid
from typing import Any

from . import config, traffic


def _now_hms() -> str:
    return time.strftime("%H:%M:%S")


def _route_between(a: tuple[float, float], b: tuple[float, float],
                   bend: float = 0.0016) -> list[list[float]]:
    """A slightly curved 3-point route between two coordinates."""
    mid_lat = (a[0] + b[0]) / 2
    mid_lng = (a[1] + b[1]) / 2
    dlat, dlng = b[0] - a[0], b[1] - a[1]
    mid = [round(mid_lat + dlng * bend * 40, 6),
           round(mid_lng - dlat * bend * 40 / math.cos(math.radians(mid_lat)), 6)]
    return [[round(a[0], 6), round(a[1], 6)], mid, [round(b[0], 6), round(b[1], 6)]]


def _polyline_length_m(pts: list[list[float]]) -> float:
    total = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        total += traffic.haversine_m(tuple(a), tuple(b))
    return total


def _point_along(pts: list[list[float]], progress: float) -> list[float]:
    """Interpolate a point at fraction progress (0..1) along a polyline."""
    if len(pts) == 1:
        return pts[0]
    seg_lens = [traffic.haversine_m(tuple(a), tuple(b)) for a, b in zip(pts[:-1], pts[1:])]
    total = sum(seg_lens) or 1.0
    target = max(0.0, min(1.0, progress)) * total
    walked = 0.0
    for i, seg in enumerate(seg_lens):
        if walked + seg >= target:
            t = 0.0 if seg == 0 else (target - walked) / seg
            return [round(pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t, 6),
                    round(pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t, 6)]
        walked += seg
    return pts[-1]


class EmergencyManager:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.incidents: dict[str, dict[str, Any]] = {}
        self.units: dict[str, dict[str, Any]] = {}
        self.feed: list[dict[str, str]] = []
        self.city_roads = traffic.generate_roads(config.CITY_CENTER)
        self._seed_feed()

    # ------------------------------------------------------------------ feed
    def _log(self, kind: str, text: str, incident_id: str | None = None) -> None:
        with self.lock:
            self.feed.insert(0, {"time": _now_hms(), "kind": kind, "text": text,
                                 "incident": incident_id or ""})
            self.feed = self.feed[:60]

    def _seed_feed(self) -> None:
        self.feed = [
            {"time": _now_hms(), "kind": "system", "text": "FlowSense command link established", "incident": ""},
            {"time": _now_hms(), "kind": "vision", "text": "YOLOv4-tiny vision pipeline standby", "incident": ""},
            {"time": _now_hms(), "kind": "map", "text": "Tactical map online · live road layer", "incident": ""},
        ]

    # -------------------------------------------------------------- incidents
    def create_incident(self, lat: float, lng: float, analysis: dict[str, Any],
                        video_name: str | None = None, video_url: str | None = None,
                        demo: bool = False) -> dict[str, Any]:
        # Resolve the real street segment at the scene (network call) outside
        # the state lock so /api/state polling is not blocked.
        road_info = None
        try:
            road_info = traffic.resolve_accident_road(lat, lng)
        except Exception:
            road_info = None
        with self.lock:
            iid = "FS-" + str(int(time.time()))[-6:] + uuid.uuid4().hex[:2].upper()
            roads = traffic.generate_roads((lat, lng))
            detour = traffic.build_detour(lat, lng, roads)
            severity = analysis.get("severity", "moderate")
            inc = {
                "id": iid,
                "time": _now_hms(),
                "ts": time.time(),
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "video_name": video_name,
                "video_url": video_url,
                "analysis": analysis,
                "status": "detected",
                "severity": severity,
                "roads": roads,
                "detour": detour,
                "hospital": {"verified": False, "severity": None, "notes": "", "at": None},
                "police": {"verified": False, "status": "awaiting", "notes": "", "at": None},
                "ambulance_id": None,
                "police_id": None,
                "notified": 0,
                "rerouted": 0,
                "closed": False,
                "green_wave": False,
                "demo": demo,
                "road_geometry": (road_info or {}).get("geometry"),
                "block_geometry": (road_info or {}).get("block_geometry"),
                "road_name": (road_info or {}).get("road_name", ""),
                "road_source": (road_info or {}).get("source"),
                "road_length_m": (road_info or {}).get("length_m"),
            }
            self.incidents[iid] = inc
            self._log("alert", f"Accident {iid} detected near {lat:.4f}, {lng:.4f} · confidence {analysis.get('confidence')}", iid)
            self._log("route", "Detour corridor generated · nearby drivers being advised", iid)
            return inc

    def simulate_incident(self, lat: float | None = None, lng: float | None = None) -> dict[str, Any]:
        lat = lat if lat is not None else config.CITY_CENTER[0] + 0.0042
        lng = lng if lng is not None else config.CITY_CENTER[1] - 0.0031
        series = [round(0.08 + 0.55 * math.exp(-((i - 15) ** 2) / 12) + 0.05 * math.sin(i), 3)
                  for i in range(24)]
        analysis = {
            "engine": "Demo simulation · pre-trained vision pipeline",
            "model_loaded": True,
            "accident_detected": True,
            "accident_reasons": ["demo collision proxy"],
            "accident_time_s": 11.2,
            "accident_frame": "/static/img/accident-alert.jpg",
            "frames_sampled": 24,
            "duration_s": 18.4,
            "vehicle_count": 7,
            "peak_motion": 0.71,
            "max_overlap": 0.34,
            "impact_time_s": 11.2,
            "confidence": 0.91,
            "severity": "critical",
            "series": series,
            "evidence": ["/static/img/accident-alert.jpg"],
            "analyzed_at": _now_hms(),
        }
        return self.create_incident(lat, lng, analysis, video_name="demo-cctv-clip.mp4", demo=True)

    def get_incident(self, iid: str) -> dict[str, Any] | None:
        return self.incidents.get(iid)

    # ------------------------------------------------------------- dispatch
    def verify_hospital(self, iid: str, severity: str, notes: str, dispatch: bool) -> dict[str, Any]:
        with self.lock:
            inc = self.incidents.get(iid)
            if not inc:
                raise KeyError(iid)
            inc["hospital"] = {"verified": True, "severity": severity,
                               "notes": notes or "Footage reviewed by emergency clinician.",
                               "at": _now_hms()}
            inc["severity"] = severity
            self._log("hospital", f"Hospital verified footage · severity {severity.upper()}", iid)

            if dispatch:
                # Hospital Verification Room dispatches the AMBULANCE ONLY.
                # Police is a separate room dispatched via /police/verify.
                if not inc["ambulance_id"]:
                    # Ambulance from hospital trauma centre.
                    h_lat = inc["lat"] + config.HOSPITAL_OFFSET[0]
                    h_lng = inc["lng"] + config.HOSPITAL_OFFSET[1]
                    amb_route = _route_between((h_lat, h_lng), (inc["lat"], inc["lng"]))
                    amb = self._make_unit("ambulance", "A-14", "Mercedes Sprinter · ICU",
                                          (h_lat, h_lng), (inc["lat"], inc["lng"]),
                                          amb_route, config.AMBULANCE_SPEED_KMH, iid)
                    inc["ambulance_id"] = amb["id"]
                    self._log("ambulance", "Ambulance A-14 dispatched · ETA ~3 min", iid)
                inc["status"] = "dispatched"
            return inc

    def verify_police(self, iid: str, notes: str = "", dispatch: bool = True) -> dict[str, Any]:
        """Police Station verification: dispatch P-07 or stand by (no unit)."""
        with self.lock:
            inc = self.incidents.get(iid)
            if not inc:
                raise KeyError(iid)
            if dispatch:
                self._dispatch_police(inc)
                inc["status"] = "dispatched"
                inc["notified"] = inc.get("notified") or 1284
                inc["rerouted"] = inc.get("rerouted") or 1190
                inc["police"] = {"verified": True, "status": "dispatched",
                                 "notes": notes or "Footage verified by traffic control.",
                                 "at": _now_hms()}
                self._log("police", "Police P-07 dispatched from Central Precinct · closure initiated", iid)
                self._log("broadcast", "1,284 drivers notified · 1,190 rerouted via green corridor", iid)
            else:
                inc["police"] = {"verified": True, "status": "standby",
                                 "notes": notes or "No police unit required at this time.",
                                 "at": _now_hms()}
                self._log("police", "Police Station standing by · no unit dispatched", iid)
            return inc

    def _make_unit(self, kind: str, uid: str, label: str, start: tuple[float, float],
                   target: tuple[float, float], route: list[list[float]],
                   speed_kmh: float, incident_id: str) -> dict[str, Any]:
        length_km = _polyline_length_m(route) / 1000.0
        real_seconds = max(18.0, (length_km / speed_kmh) * 3600.0 / config.SIM_TIME_SCALE)
        unit = {
            "id": uid, "kind": kind, "label": label,
            "incident_id": incident_id,
            "start": list(start), "target": list(target), "route": route,
            "started_at": time.time(), "duration_s": real_seconds,
            "progress": 0.0, "lat": start[0], "lng": start[1],
            "eta_s": real_seconds, "status": "enroute",
        }
        self.units[uid] = unit
        return unit

    def _dispatch_police(self, inc: dict[str, Any]) -> dict[str, Any] | None:
        """Create the P-07 traffic patrol unit if not already dispatched."""
        if inc.get("police_id"):
            return self.units.get(inc["police_id"])
        p_lat = inc["lat"] + config.POLICE_OFFSET[0]
        p_lng = inc["lng"] + config.POLICE_OFFSET[1]
        pol_route = _route_between((p_lat, p_lng), (inc["lat"], inc["lng"]), bend=-0.0014)
        pol = self._make_unit("police", "P-07", "Traffic Patrol · Unit 7",
                              (p_lat, p_lng), (inc["lat"], inc["lng"]),
                              pol_route, config.POLICE_SPEED_KMH, inc["id"])
        inc["police_id"] = pol["id"]
        inc["closed"] = True
        inc["police"] = {"verified": True, "status": "dispatched",
                         "notes": inc.get("police", {}).get("notes", ""), "at": _now_hms()}
        return pol

    def set_ambulance_status(self, iid: str, status: str) -> dict[str, Any]:
        with self.lock:
            inc = self.incidents.get(iid)
            if not inc or not inc["ambulance_id"]:
                raise KeyError(iid)
            unit = self.units[inc["ambulance_id"]]
            unit["status"] = status
            if status == "onscene":
                unit["progress"] = 1.0
                unit["lat"], unit["lng"] = unit["target"]
                inc["status"] = "onscene"
                self._log("ambulance", "A-14 arrived on scene · patient assessment", iid)
            elif status == "transport":
                # Re-route the unit from the scene to the trauma centre and
                # restart the simulation clock so the marker visibly moves.
                h_lat = inc["lat"] + config.HOSPITAL_OFFSET[0]
                h_lng = inc["lng"] + config.HOSPITAL_OFFSET[1]
                hospital_route = _route_between((inc["lat"], inc["lng"]), (h_lat, h_lng))
                length_km = _polyline_length_m(hospital_route) / 1000.0
                unit["route"] = hospital_route
                unit["start"] = [inc["lat"], inc["lng"]]
                unit["target"] = [h_lat, h_lng]
                unit["started_at"] = time.time()
                unit["duration_s"] = max(18.0, (length_km / config.AMBULANCE_SPEED_KMH)
                                         * 3600.0 / config.SIM_TIME_SCALE)
                unit["progress"] = 0.0
                unit["eta_s"] = unit["duration_s"]
                unit["status"] = "transport"
                unit["arrival_status"] = "at_hospital"
                unit["phase"] = "to_hospital"
                inc["status"] = "transport"
                self._log("ambulance", "A-14 transporting patient to City General Trauma Center", iid)
            elif status == "resolved":
                inc["status"] = "resolved"
                inc["closed"] = False
                self._log("ambulance", "Incident resolved · road reopened · units standing down", iid)
            return inc

    def set_police(self, iid: str, closed: bool | None = None, green: bool | None = None) -> dict[str, Any]:
        with self.lock:
            inc = self.incidents.get(iid)
            if not inc:
                raise KeyError(iid)
            if closed is not None:
                inc["closed"] = closed
                self._log("police", "Affected segment " + ("CLOSED" if closed else "REOPENED"), iid)
            if green is not None:
                inc["green_wave"] = green
                self._log("police", "Green-wave signal corridor " + ("ACTIVE" if green else "OFF"), iid)
            return inc

    def broadcast(self, iid: str) -> dict[str, Any]:
        with self.lock:
            inc = self.incidents.get(iid)
            if not inc:
                raise KeyError(iid)
            inc["notified"] += 1284
            inc["rerouted"] += 1190
            self._log("broadcast", f"Driver advisory pushed · {inc['notified']:,} notified · {inc['rerouted']:,} rerouted", iid)
            return inc

    # ------------------------------------------------------------------ tick
    def tick(self) -> None:
        with self.lock:
            now = time.time()
            for unit in self.units.values():
                if unit["status"] in ("enroute", "transport"):
                    p = min(1.0, (now - unit["started_at"]) / unit["duration_s"])
                    unit["progress"] = p
                    unit["lat"], unit["lng"] = _point_along(unit["route"], p)
                    unit["eta_s"] = max(0.0, unit["duration_s"] * (1 - p))
                    if p >= 1.0:
                        final_status = unit.get("arrival_status") or "onscene"
                        unit["status"] = final_status
                        unit["lat"], unit["lng"] = unit["target"]
                        unit["eta_s"] = 0.0
                        inc = self.incidents.get(unit["incident_id"])
                        if final_status == "at_hospital":
                            self._log("ambulance",
                                      f"{unit['id']} arrived at City General Trauma Center · patient handed over",
                                      unit["incident_id"])
                            if inc:
                                inc["status"] = "at_hospital"
                        elif inc and inc["status"] == "dispatched":
                            inc["status"] = "onscene"
                            self._log(unit["kind"], f"{unit['id']} arrived on scene", unit["incident_id"])

    # -------------------------------------------------------------- snapshot
    def snapshot(self) -> dict[str, Any]:
        self.tick()
        with self.lock:
            incidents = sorted(self.incidents.values(), key=lambda x: x["ts"], reverse=True)
            avg_speed = round(sum(r["speed_kmh"] for r in self.city_roads) / len(self.city_roads), 1)
            return {
                "incidents": incidents,
                "units": list(self.units.values()),
                "feed": self.feed[:40],
                "stats": {
                    "active_incidents": sum(1 for i in incidents if i["status"] != "resolved"),
                    "alerts_dispatched": len(self.units),
                    "vehicles_tracked": 1284,
                    "avg_speed_kmh": avg_speed,
                },
                "server_time": _now_hms(),
            }


# Module-level singleton.
manager = EmergencyManager()
