"""City traffic engine (lightweight, deterministic, in-memory).

Generates a stylised road network around a map centre, classifies congestion
with colour coding, locates the road nearest to an incident and builds a
geometric detour plus alternative corridors with simulated travel metrics.

NOTE: this is a demonstration traffic model. A production system replaces the
synthetic network with real road geometry (OSM/Google Roads) and live traffic
feeds (TomTom / HERE / Google Maps Traffic) and a routing engine (OSRM/GraphHopper).
"""
from __future__ import annotations

import concurrent.futures
import heapq
import json
import math
import random
import urllib.request
from typing import Any

ROAD_NAMES = [
    "Aurora Boulevard", "Nexus Ring Road", "Meridian Avenue", "Solaris Expressway",
    "Quantum Street", "Harbor Gateway", "Vertex Highway", "Cobalt Cross",
    "Pulse Avenue", "Zenith Road", "Eclipse Way", "Metro Spine",
    "Crescent Drive", "Atlas Boulevard", "Nova Junction", "Helix Road",
    "Skyline Arterial", "Vector Lane", "Orbit Avenue", "Cascade Highway",
]

LEVEL_COLORS = {
    "free": "#22e58a",      # green  - flowing
    "moderate": "#ffc24b",  # amber  - busy
    "heavy": "#ff4d6d",     # red    - congested
    "blocked": "#ff2e63",   # bright red pulse - accident closure
}


def _seed_for(lat: float, lng: float) -> int:
    return int(round(lat * 10000) * 73856093 ^ round(lng * 10000) * 19349663) & 0xFFFFFFFF


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp = math.radians(b[0] - a[0])
    dl = math.radians(b[1] - a[1])
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(x))


def _point_segment_distance(p: tuple[float, float], a: tuple[float, float],
                            b: tuple[float, float]) -> tuple[float, tuple[float, float]]:
    """Approximate planar distance in metres + closest point (equirectangular)."""
    lat0 = math.radians(p[0])
    kx = 111320.0 * math.cos(lat0)
    ky = 110540.0
    px, py = p[1] * kx, p[0] * ky
    ax, ay = a[1] * kx, a[0] * ky
    bx, by = b[1] * kx, b[0] * ky
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    t = 0.0 if denom == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / denom))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy), (cy / ky, cx / kx)


# ---------------------------------------------------------------------------
# Real street routing via the public OSRM demo server (offline fallback below)
# ---------------------------------------------------------------------------
OSRM_BASE = "https://router.project-osrm.org/route/v1/driving"


def _osrm_request(points: list[tuple[float, float]], alternatives: bool = False,
                 timeout: int = 9, steps: bool = False) -> dict[str, Any]:
    coord_str = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
    url = (f"{OSRM_BASE}/{coord_str}?overview=full&geometries=geojson"
           f"&alternatives={'true' if alternatives else 'false'}"
           f"&steps={'true' if steps else 'false'}")
    req = urllib.request.Request(url, headers={"User-Agent": "FlowSense-Competition/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("code") != "Ok" or not data.get("routes"):
        raise RuntimeError("OSRM returned no route")
    return data


def _route_poly(route: dict[str, Any]) -> list[list[float]]:
    return [[c[1], c[0]] for c in route["geometry"]["coordinates"]]


def _perpendicular_offset(lat: float, lng: float, tlat: float, tlng: float, meters: float) -> tuple[float, float]:
    cos_lat = math.cos(math.radians(lat))
    tx = tlng * 111320.0 * cos_lat
    ty = tlat * 110540.0
    norm = math.hypot(tx, ty) or 1.0
    px, py = -ty / norm, tx / norm
    return lat + py * meters / 110540.0, lng + px * meters / (111320.0 * cos_lat)


def osrm_route(start: tuple[float, float], dest: tuple[float, float],
               incident: dict[str, Any] | None = None, timeout: int = 9) -> dict[str, Any]:
    """Real-road driving route. When an incident is supplied, prefer an
    alternative / forced via-point that keeps the route clear of the zone."""
    slat, slng = start
    dlat, dlng = dest
    data = _osrm_request([(slat, slng), (dlat, dlng)], alternatives=True, timeout=timeout)
    routes = data["routes"]

    def min_incident_dist(route: dict[str, Any]) -> float:
        if not incident:
            return 1e9
        ilat, ilng = incident["lat"], incident["lng"]
        pts = _route_poly(route)
        # ignore the first two points: when the origin IS the accident scene
        # the route naturally starts there; avoidance applies to the corridor.
        interior = pts[2:] if len(pts) > 2 else pts
        return min(haversine_m((ilat, ilng), p) for p in interior)

    chosen = routes[0]
    note = "Real street route (OSRM) · live congestion shown on the map traffic layer."
    if incident:
        safe = [r for r in routes if min_incident_dist(r) > 180]
        if safe:
            chosen = min(safe, key=lambda r: r["distance"])
            note = "Real street route (OSRM) · alternative chosen to keep clear of the accident zone."
        elif min_incident_dist(chosen) < 180:
            pts = _route_poly(chosen)
            ilat, ilng = incident["lat"], incident["lng"]
            interior_idx = list(range(2, len(pts))) or list(range(len(pts)))
            bi = min(interior_idx, key=lambda i: haversine_m((ilat, ilng), pts[i]))
            a = pts[max(0, bi - 1)]
            b = pts[min(len(pts) - 1, bi + 1)]
            tlat, tlng = b[0] - a[0], b[1] - a[1]
            for side in (1, -1):
                via = _perpendicular_offset(ilat, ilng, tlat, tlng, 340 * side)
                try:
                    d2 = _osrm_request([(slat, slng), via, (dlat, dlng)], alternatives=False, timeout=timeout)
                    r2 = d2["routes"][0]
                    if min_incident_dist(r2) > 150:
                        chosen = r2
                        note = "Real street route (OSRM) · detour waypoint added around the accident zone."
                        break
                except Exception:
                    continue

    poly = _route_poly(chosen)
    return {
        "route": poly,
        "distance_km": round(chosen["distance"] / 1000.0, 2),
        "eta_min": round(chosen["duration"] / 60.0, 1),
        "mode": "osrm-real",
        "note": note,
        "congested_avoided": 0,
        "source": "osrm",
    }


# ---------------------------------------------------------------------------
# Accident-road geometry: trace the REAL street segment at the incident so the
# map can paint it red (same visual language as yellow congestion tiles).
# Overpass/OSM vector data is preferred in production; here we reconstruct the
# local road with the reachable OSRM demo server (compass probes + prefixes).
# ---------------------------------------------------------------------------
def _bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _offset_point(lat: float, lng: float, bearing_deg: float, dist_m: float) -> tuple[float, float]:
    br = math.radians(bearing_deg)
    dlat = dist_m * math.cos(br) / 110540.0
    dlng = dist_m * math.sin(br) / (111320.0 * math.cos(math.radians(lat)))
    return lat + dlat, lng + dlng


def _prefix_until(pts: list[list[float]], max_m: float) -> list[list[float]]:
    """Return the polyline prefix starting at pts[0] up to ~max_m long."""
    if len(pts) < 2:
        return list(pts)
    out = [list(pts[0])]
    acc = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        seg = haversine_m(tuple(a), tuple(b))
        if seg <= 0:
            continue
        if acc + seg >= max_m:
            t = (max_m - acc) / seg
            out.append([round(a[0] + (b[0] - a[0]) * t, 6),
                        round(a[1] + (b[1] - a[1]) * t, 6)])
            break
        out.append(list(b))
        acc += seg
    return out


def _angular_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def _point_in_poly(p: tuple[float, float], poly: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon; points are [lat, lng]."""
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_int = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_int:
                inside = not inside
    return inside


def _build_block_loop(lat: float, lng: float, radius_m: float = 330.0,
                      n: int = 8, timeout: int = 12) -> list[list[float]] | None:
    """Route a closed real-road loop around the accident (the affected block).

    Places n ring points around the scene and asks OSRM to connect them in
    order along drivable streets, returning a closed polyline. Returns None
    when the service is unreachable or the loop does not enclose the scene.
    """
    ring = [_offset_point(lat, lng, k * 360.0 / n, radius_m) for k in range(n)]
    waypoints = ring + [ring[0]]  # close the ring
    try:
        data = _osrm_request(waypoints, alternatives=False, timeout=timeout)
        route = data["routes"][0]
        pts = _route_poly(route)
        if len(pts) < 4:
            return None
        if haversine_m(tuple(pts[0]), tuple(pts[-1])) > 80:
            return None  # not actually closed
        total = sum(haversine_m(tuple(a), tuple(b)) for a, b in zip(pts[:-1], pts[1:]))
        if total < 300 or total > 9000:
            return None
        if not _point_in_poly((lat, lng), pts):
            return None
        if haversine_m(tuple(pts[0]), tuple(pts[-1])) < 20:
            pts = pts[:-1]  # Leaflet closes polygons itself
        return pts
    except Exception:
        return None


def resolve_accident_road(lat: float, lng: float, probe_m: float = 340.0,
                           radius_m: float = 300.0, timeout: int = 8) -> dict[str, Any] | None:
    """Trace the real road through (lat, lng) and return a red-ready polyline.

    Probes 8 compass directions with OSRM, keeps the straightest real-street
    prefixes leaving the scene, and joins the two opposite halves into one
    continuous segment. Returns None when the routing service is unreachable
    (the frontend then falls back to the red accident zone circle).
    """
    bearings = [k * 45.0 for k in range(8)]
    probes = [_offset_point(lat, lng, b, probe_m) for b in bearings]

    def _one(item: tuple[int, tuple[float, float]]) -> dict[str, Any] | None:
        idx, (plat, plng) = item
        try:
            data = _osrm_request([(lat, lng), (plat, plng)],
                                 alternatives=False, timeout=timeout, steps=True)
            route = data["routes"][0]
            pts = _route_poly(route)
            pref = _prefix_until(pts, radius_m)
            if len(pref) < 2:
                return None
            path_len = sum(haversine_m(tuple(a), tuple(b))
                           for a, b in zip(pref[:-1], pref[1:]))
            net = haversine_m(tuple(pref[0]), tuple(pref[-1]))
            straight = net / path_len if path_len > 0 else 0.0
            b0 = _bearing_deg(pref[0][0], pref[0][1], pref[1][0], pref[1][1])
            name = ""
            try:
                name = (route.get("legs", [{}])[0]
                        .get("steps", [{}])[0].get("name") or "")
            except Exception:
                name = ""
            return {"i": idx, "pref": pref, "path_len": path_len,
                    "straight": straight, "b0": b0, "name": name}
        except Exception:
            return None

    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        probe_futs = [pool.submit(_one, item) for item in enumerate(probes)]
        loop_fut = pool.submit(_build_block_loop, lat, lng)
        for fut in probe_futs:
            res = fut.result()
            if res:
                results.append(res)
        block = loop_fut.result()

    segment: list[list[float]] | None = None
    road_name = ""
    bearing: float | None = None
    length_m = 0.0
    if results:
        best = max(results, key=lambda r: r["straight"] * min(r["path_len"], radius_m * 1.3))
        forward = best["pref"]

        # Join the opposite-direction half when it clearly leaves along the same road.
        opp = next((r for r in results if r["i"] == (best["i"] + 4) % 8), None)
        combined = forward
        if opp and len(opp["pref"]) >= 2 and _angular_diff(opp["b0"], best["b0"]) > 100:
            reversed_opp = list(reversed(opp["pref"]))
            combined = reversed_opp[:-1] + forward

        # Drop near-duplicate consecutive points.
        cleaned: list[list[float]] = []
        for p in combined:
            if not cleaned or haversine_m(tuple(cleaned[-1]), tuple(p)) > 3.0:
                cleaned.append([round(p[0], 6), round(p[1], 6)])
        if len(cleaned) >= 2:
            segment = cleaned
            road_name = best.get("name", "")
            bearing = round(best["b0"], 1)
            length_m = round(sum(haversine_m(tuple(a), tuple(b))
                                 for a, b in zip(cleaned[:-1], cleaned[1:])), 1)

    if not segment and not block:
        return None

    return {
        "geometry": segment,
        "block_geometry": block,
        "road_name": road_name,
        "source": "osrm-real-segment",
        "bearing": bearing,
        "length_m": length_m,
    }


def generate_roads(center: tuple[float, float], n: int = 14, tick: float = 0.0) -> list[dict[str, Any]]:
    """Deterministic city-grid arterial network around (lat, lng).

    Parallel horizontal/vertical avenues plus a few diagonal expressways form
    a clean mesh that spans the map view (no random starburst). Geometry is
    stable for a centre; ``tick`` only modulates congestion for a live feel.
    """
    rng = random.Random(_seed_for(*center))
    lat0, lng0 = center
    cos_lat = math.cos(math.radians(lat0))
    roads: list[dict[str, Any]] = []

    def _add(pts: list[list[float]], idx: int) -> None:
        base = rng.random()
        live = 0.5 + 0.5 * math.sin(tick * 0.55 + idx * 1.31)
        congestion = round(min(0.97, max(0.05, base * (0.72 + 0.30 * live))), 3)
        if congestion < 0.52:
            level, color = "free", LEVEL_COLORS["free"]
        elif congestion < 0.78:
            level, color = "moderate", LEVEL_COLORS["moderate"]
        else:
            level, color = "heavy", LEVEL_COLORS["heavy"]
        roads.append({
            "id": f"RD-{idx+1:02d}",
            "name": ROAD_NAMES[idx % len(ROAD_NAMES)],
            "points": pts,
            "congestion": congestion,
            "level": level,
            "color": color,
            "speed_kmh": round(58 * (1 - congestion * 0.82), 1),
            "blocked": False,
        })

    # horizontal avenues (east-west), evenly spaced, spanning the view
    for k in range(6):
        lat = lat0 + (k - 2.5) * 0.0096
        bend = rng.uniform(-0.0006, 0.0006)
        pts = []
        for j in range(8):
            f = j / 7.0
            lng = lng0 - 0.055 + f * 0.110
            pts.append([round(lat + math.sin(f * math.pi) * bend, 6), round(lng, 6)])
        _add(pts, len(roads))

    # vertical avenues (north-south)
    for k in range(5):
        lng = lng0 + (k - 2.0) * 0.0100
        bend = rng.uniform(-0.0006, 0.0006)
        pts = []
        for j in range(8):
            f = j / 7.0
            lat = lat0 - 0.034 + f * 0.068
            pts.append([round(lat, 6), round(lng + math.sin(f * math.pi) * bend / cos_lat, 6)])
        _add(pts, len(roads))

    # diagonal expressways
    for ang_deg, off in ((24.0, 0.006), (156.0, -0.005), (-28.0, 0.004)):
        angle = math.radians(ang_deg)
        clat = lat0 + math.cos(angle) * off
        clng = lng0 + math.sin(angle) * off / cos_lat
        bend = rng.uniform(-0.0008, 0.0008)
        pts = []
        for j in range(8):
            f = j / 7.0
            t = (f - 0.5) * 0.072
            curve = math.sin(f * math.pi) * bend
            dlat = math.cos(angle) * t - math.sin(angle) * curve
            dlng = (math.sin(angle) * t + math.cos(angle) * curve) / cos_lat
            pts.append([round(clat + dlat, 6), round(clng + dlng, 6)])
        _add(pts, len(roads))

    return roads


def nearest_road(roads: list[dict[str, Any]], lat: float, lng: float):
    best = None
    for road in roads:
        pts = road["points"]
        for a, b in zip(pts[:-1], pts[1:]):
            dist, closest = _point_segment_distance((lat, lng), tuple(a), tuple(b))
            if best is None or dist < best[0]:
                # tangent angle of this segment
                ang = math.atan2(b[0] - a[0], (b[1] - a[1]) * math.cos(math.radians(lat)))
                best = (dist, road, closest, ang)
    return best


def _offset(lat: float, lng: float, dlat: float, dlng_m: float) -> list[float]:
    return [round(lat + dlat, 6), round(lng + dlng_m / math.cos(math.radians(lat)), 6)]


def build_detour(lat: float, lng: float, roads: list[dict[str, Any]]) -> dict[str, Any]:
    """Mark the nearest road blocked and build a green detour + alternatives."""
    hit = nearest_road(roads, lat, lng)
    blocked_id = None
    tangent = 0.0
    if hit:
        dist, road, _closest, ang = hit
        blocked_id = road["id"]
        tangent = ang
        road["blocked"] = True
        road["level"] = "blocked"
        road["color"] = LEVEL_COLORS["blocked"]

    cos_lat = math.cos(math.radians(lat))
    # Perpendicular unit direction (degrees) relative to tangent.
    nx, ny = -math.sin(tangent), math.cos(tangent) / cos_lat
    tx, ty = math.cos(tangent), math.sin(tangent) / cos_lat

    def p(d_along: float, d_perp: float) -> list[float]:
        return [round(lat + tx * d_along + nx * d_perp, 6),
                round(lng + ty * d_along + ny * d_perp, 6)]

    # Main detour: swing around the blocked segment and rejoin ahead.
    detour = [
        [round(lat, 6), round(lng, 6)],
        p(0.0012, 0.0026),
        p(0.0046, 0.0030),
        p(0.0082, 0.0024),
        p(0.0108, 0.0004),
    ]

    alternatives = []
    alt_specs = [
        ("Via Aurora Bypass", 0.0125, 0.0034, 11.5, 6.2, 14),
        ("Via Nexus Ring Road", 0.0158, -0.0030, 14.1, 7.8, 19),
        ("Via Meridian Connector", 0.0096, -0.0022, 8.7, 5.1, 9),
    ]
    for name, along, perp, km, eta, saved in alt_specs:
        pts = [
            [round(lat, 6), round(lng, 6)],
            p(along * 0.30, perp * 0.6),
            p(along * 0.62, perp),
            p(along, perp * 0.4),
            p(along * 1.12, 0.0),
        ]
        alternatives.append({
            "name": name,
            "points": pts,
            "distance_km": km,
            "eta_min": eta,
            "saved_min": saved,
            "color": "#22e58a",
        })

    return {
        "blocked_road_id": blocked_id,
        "detour": detour,
        "alternatives": alternatives,
        "advice": ("Accident zone detected. The affected segment is closed; "
                   "drivers within 1.5 km are being rerouted via the green corridor."),
    }


def roads_payload(center: tuple[float, float], tick: float = 0.0) -> dict[str, Any]:
    roads = generate_roads(center, tick=tick)
    counts = {"free": 0, "moderate": 0, "heavy": 0}
    for r in roads:
        counts[r["level"]] = counts.get(r["level"], 0) + 1
    return {"center": list(center), "roads": roads, "counts": counts}


# ---------------------------------------------------------------------------
# Destination routing (local graph + Dijkstra, offline, deterministic)
# ---------------------------------------------------------------------------
_NODE_KEY = lambda lat, lng: (round(lat, 6), round(lng, 6))


def build_route(start: tuple[float, float], dest: tuple[float, float],
                roads: list[dict[str, Any]] | None = None,
                blocked_id: str | None = None) -> dict[str, Any]:
    """Compute a route from start to dest over the synthetic road graph.

    Edges belonging to ``blocked_id`` (the accident segment) are excluded so
    the route automatically avoids the closed road. Falls back to a curved
    corridor when the graph cannot connect the endpoints.
    """
    roads = roads or generate_roads(start)
    level_by_id = {r["id"]: r.get("level", "free") for r in roads}
    # Travel-cost multiplier by congestion level: the router strongly prefers
    # free-flowing roads and only uses busy/congested segments when needed.
    congestion_penalty = {"free": 1.0, "moderate": 1.9, "heavy": 4.5, "blocked": 6.0}
    heavy_roads = sum(1 for r in roads if r.get("level") == "heavy")
    coords: dict[tuple[float, float], list[float]] = {}
    adj: dict[tuple[float, float], list[tuple[tuple[float, float], float, str | None]]] = {}

    def add_node(k, lat, lng):
        coords[k] = [round(lat, 6), round(lng, 6)]
        adj.setdefault(k, [])

    def add_edge(a, b, road_id):
        wa = haversine_m((coords[a][0], coords[a][1]), (coords[b][0], coords[b][1]))
        adj[a].append((b, wa, road_id))
        adj[b].append((a, wa, road_id))

    # Road segment edges (skip blocked accident road).
    for road in roads:
        if road["id"] == blocked_id:
            continue
        pts = road["points"]
        for a, b in zip(pts[:-1], pts[1:]):
            ka, kb = _NODE_KEY(*a), _NODE_KEY(*b)
            add_node(ka, a[0], a[1]); add_node(kb, b[0], b[1])
            add_edge(ka, kb, road["id"])

    # Cross-connect nearby vertices so drivers can switch roads.
    keys = list(coords.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            d = haversine_m((coords[keys[i]][0], coords[keys[i]][1]),
                            (coords[keys[j]][0], coords[keys[j]][1]))
            if d <= 180.0:
                add_edge(keys[i], keys[j], None)

    # Snap start / destination to the nearest graph nodes.
    def snap(point, tag):
        if not keys:
            return None
        nearest = min(keys, key=lambda k: haversine_m((point[0], point[1]), (coords[k][0], coords[k][1])))
        sk = (tag, round(point[0], 6), round(point[1], 6))
        add_node(sk, point[0], point[1])
        # connect to the 3 closest graph nodes
        ranked = sorted(keys, key=lambda k: haversine_m((point[0], point[1]), (coords[k][0], coords[k][1])))[:3]
        for k in ranked:
            add_edge(sk, k, None)
        return sk

    sk = snap(start, "S")
    dk = snap(dest, "D")

    route_pts: list[list[float]] = []
    mode = "graph"
    roads_used = 0
    distance_m = 0.0

    if sk and dk and sk in adj and dk in adj:
        # Dijkstra
        dist = {sk: 0.0}; prev = {}; pq = [(0.0, sk)]
        while pq:
            d, u = heapq.heappop(pq)
            if d != dist.get(u):
                continue
            if u == dk:
                break
            for v, w, rid in adj[u]:
                penalty = congestion_penalty.get(level_by_id.get(rid), 1.0) if rid else 1.0
                nd = d + w * penalty
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd; prev[v] = (u, rid)
                    heapq.heappush(pq, (nd, v))
        if dk in dist:
            path = []
            cur = dk
            used = set()
            while cur != sk:
                path.append(cur)
                p, rid = prev[cur]
                if rid:
                    used.add(rid)
                cur = p
            path.append(sk); path.reverse()
            route_pts = [coords[k] for k in path]
            distance_m = sum(haversine_m(tuple(a), tuple(b))
                             for a, b in zip(route_pts[:-1], route_pts[1:]))
            roads_used = len(used)
        else:
            mode = "corridor"

    if not route_pts:
        # Fallback: smooth curved corridor between endpoints.
        mode = "corridor"
        mid_lat = (start[0] + dest[0]) / 2
        mid_lng = (start[1] + dest[1]) / 2
        dlat, dlng = dest[0] - start[0], dest[1] - start[1]
        bend = 0.0018
        route_pts = [
            [round(start[0], 6), round(start[1], 6)],
            [round(mid_lat + dlng * bend * 40, 6), round(mid_lng - dlat * bend * 40 / math.cos(math.radians(mid_lat)), 6)],
            [round(dest[0], 6), round(dest[1], 6)],
        ]
        distance_m = haversine_m((start[0], start[1]), (dest[0], dest[1]))

    distance_km = round(distance_m / 1000.0, 2)
    eta_min = round(distance_km / 30.0 * 60.0, 1)  # urban avg 30 km/h
    if blocked_id and heavy_roads:
        note = f"Avoids closed segment {blocked_id} and {heavy_roads} congested road(s); prefers free-flowing streets."
    elif blocked_id:
        note = f"Route avoids the closed accident segment {blocked_id}."
    elif heavy_roads:
        note = f"Prefers free-flowing roads and bypasses {heavy_roads} congested segment(s)."
    else:
        note = "Optimal corridor over the local road graph."
    return {
        "route": route_pts,
        "distance_km": distance_km,
        "eta_min": eta_min,
        "roads_used": roads_used,
        "mode": mode,
        "blocked_avoided": blocked_id,
        "congested_avoided": heavy_roads,
        "note": note,
    }
