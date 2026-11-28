"""City traffic engine (lightweight, deterministic, in-memory).

Generates a stylised road network around a map centre, classifies congestion
with colour coding, locates the road nearest to an incident and builds a
geometric detour plus alternative corridors with simulated travel metrics.

NOTE: this is a demonstration traffic model. A production system replaces the
synthetic network with real road geometry (OSM/Google Roads) and live traffic
feeds (TomTom / HERE / Google Maps Traffic) and a routing engine (OSRM/GraphHopper).
"""
from __future__ import annotations

import heapq
import math
import random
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


def generate_roads(center: tuple[float, float], n: int = 16) -> list[dict[str, Any]]:
    """Deterministic stylised road network around (lat, lng)."""
    rng = random.Random(_seed_for(*center))
    lat0, lng0 = center
    cos_lat = math.cos(math.radians(lat0))
    roads: list[dict[str, Any]] = []

    for i in range(n):
        angle = rng.uniform(0, 2 * math.pi)
        off_r = rng.uniform(0.0035, 0.017)
        clat = lat0 + math.cos(angle) * off_r
        clng = lng0 + math.sin(angle) * off_r / cos_lat
        length = rng.uniform(0.007, 0.017)
        pts: list[list[float]] = []
        for k in range(4):
            t = (k / 3.0 - 0.5) * length
            jitter = rng.uniform(-0.0011, 0.0011)
            dlat = math.cos(angle) * t - math.sin(angle) * jitter
            dlng = (math.sin(angle) * t + math.cos(angle) * jitter) / cos_lat
            pts.append([round(clat + dlat, 6), round(clng + dlng, 6)])

        congestion = round(rng.random(), 3)
        if congestion < 0.34:
            level, color = "free", LEVEL_COLORS["free"]
        elif congestion < 0.68:
            level, color = "moderate", LEVEL_COLORS["moderate"]
        else:
            level, color = "heavy", LEVEL_COLORS["heavy"]
        speed = round(58 * (1 - congestion * 0.82), 1)

        roads.append({
            "id": f"RD-{i+1:02d}",
            "name": ROAD_NAMES[i % len(ROAD_NAMES)],
            "points": pts,
            "congestion": congestion,
            "level": level,
            "color": color,
            "speed_kmh": speed,
            "blocked": False,
        })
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


def roads_payload(center: tuple[float, float]) -> dict[str, Any]:
    roads = generate_roads(center)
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
