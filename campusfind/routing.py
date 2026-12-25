"""Multi-modal (outdoor + indoor + multi-floor) graph pathfinding for Campusfind."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Iterable

from .db import Building, Location, NavEdge, NavNode
from .seed import haversine_m

WALKING_SPEED_MPS = 1.25
VERTICAL_FLOOR_PENALTY_SEC = 10.0


@dataclass
class RouteResult:
    """Structured result of a campus navigation query."""

    ok: bool
    error: str | None = None
    payload: dict | None = None


def _bearing_compass(lat1: float, lng1: float, lat2: float, lng2: float) -> tuple[float, str]:
    """Compute bearing in degrees (0-360) and 8-point compass direction."""
    dlat = lat2 - lat1
    dlng = (lng2 - lng1) * math.cos(math.radians((lat1 + lat2) / 2.0))
    angle = (math.degrees(math.atan2(dlng, dlat)) + 360.0) % 360.0
    dirs = ["North", "Northeast", "East", "Southeast", "South", "Southwest", "West", "Northwest"]
    idx = int((angle + 22.5) // 45) % 8
    return angle, dirs[idx]


def _floor_label(floor: int) -> str:
    return "Ground Floor" if floor == 0 else f"Floor {floor}"


def _build_adjacency(
    nodes_by_id: dict[str, NavNode],
    edges: Iterable[NavEdge],
    accessible_only: bool,
    ignore_blocked: bool = False,
) -> dict[str, list[tuple[str, NavEdge]]]:
    """Build undirected adjacency list filtered by accessibility and block status."""
    adj: dict[str, list[tuple[str, NavEdge]]] = {nid: [] for nid in nodes_by_id}
    for edge in edges:
        if not ignore_blocked and edge.is_blocked:
            continue
        if accessible_only and not edge.is_accessible:
            continue
        u_node = nodes_by_id.get(edge.from_node_id)
        v_node = nodes_by_id.get(edge.to_node_id)
        if not u_node or not v_node:
            continue
        if accessible_only and (
            (u_node.node_type == "room_door" and not u_node.is_accessible)
            or (v_node.node_type == "room_door" and not v_node.is_accessible)
        ):
            continue
        adj[edge.from_node_id].append((edge.to_node_id, edge))
        adj[edge.to_node_id].append((edge.from_node_id, edge))
    return adj


def _dijkstra(
    start_id: str,
    goal_id: str,
    adj: dict[str, list[tuple[str, NavEdge]]],
) -> tuple[list[str], list[NavEdge], float] | None:
    """Run Dijkstra shortest path returning (node_ids, edges, total_distance_m)."""
    if start_id == goal_id:
        return [start_id], [], 0.0

    dist: dict[str, float] = {start_id: 0.0}
    prev_node: dict[str, str] = {}
    prev_edge: dict[str, NavEdge] = {}
    heap: list[tuple[float, str]] = [(0.0, start_id)]

    while heap:
        cur_d, u = heapq.heappop(heap)
        if cur_d > dist.get(u, float("inf")):
            continue
        if u == goal_id:
            break
        for v, edge in adj.get(u, ()):
            nd = cur_d + float(edge.distance_m)
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev_node[v] = u
                prev_edge[v] = edge
                heapq.heappush(heap, (nd, v))

    if goal_id not in dist:
        return None

    path_nodes = [goal_id]
    path_edges: list[NavEdge] = []
    cur = goal_id
    while cur != start_id:
        path_edges.append(prev_edge[cur])
        cur = prev_node[cur]
        path_nodes.append(cur)
    path_nodes.reverse()
    path_edges.reverse()
    return path_nodes, path_edges, round(dist[goal_id], 1)


def _node_snapshot(node: NavNode) -> dict:
    return {
        "id": node.id,
        "label": node.label,
        "building_id": node.building_id,
        "floor": node.floor,
        "node_type": node.node_type,
        "lat": node.lat,
        "lng": node.lng,
        "indoor_x": node.indoor_x,
        "indoor_y": node.indoor_y,
    }


def _generate_steps_and_segments(
    path_nodes: list[NavNode],
    path_edges: list[NavEdge],
    buildings_by_id: dict[str, Building],
    start_label: str,
    end_label: str,
    end_location: Location | None,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    """Convert raw graph path into readable turn-by-turn steps and map polylines."""
    outdoor_points: list[dict] = []
    indoor_segments_map: dict[tuple[str, int], list[dict]] = {}
    indoor_order: list[tuple[str, int]] = []

    for node in path_nodes:
        if node.building_id is None and node.lat is not None and node.lng is not None:
            outdoor_points.append(
                {
                    "node_id": node.id,
                    "label": node.label,
                    "lat": node.lat,
                    "lng": node.lng,
                    "node_type": node.node_type,
                }
            )
        elif node.node_type == "entrance" and node.lat is not None and node.lng is not None:
            # Connect outdoor polyline cleanly up to the building entrance door
            outdoor_points.append(
                {
                    "node_id": node.id,
                    "label": node.label,
                    "lat": node.lat,
                    "lng": node.lng,
                    "node_type": node.node_type,
                }
            )

        if node.building_id is not None and node.indoor_x is not None and node.indoor_y is not None:
            key = (node.building_id, node.floor)
            if key not in indoor_segments_map:
                indoor_segments_map[key] = []
                indoor_order.append(key)
            indoor_segments_map[key].append(
                {
                    "node_id": node.id,
                    "label": node.label,
                    "x": node.indoor_x,
                    "y": node.indoor_y,
                    "node_type": node.node_type,
                }
            )

    indoor_segments = []
    for bldg_id, floor in indoor_order:
        bldg = buildings_by_id.get(bldg_id)
        indoor_segments.append(
            {
                "building_id": bldg_id,
                "building_name": bldg.short_name if bldg else bldg_id,
                "floor": floor,
                "floor_label": _floor_label(floor),
                "points": indoor_segments_map[(bldg_id, floor)],
            }
        )

    steps: list[dict] = []
    uses_stairs = False
    uses_elevator = False
    floors_crossed = 0

    i = 0
    step_num = 1
    while i < len(path_edges):
        edge = path_edges[i]
        u = path_nodes[i]
        v = path_nodes[i + 1]

        # 1. Vertical floor transitions (stairs or elevator)
        if edge.edge_type in ("stairs", "elevator"):
            etype = edge.edge_type
            if etype == "stairs":
                uses_stairs = True
            else:
                uses_elevator = True

            start_floor = u.floor
            bldg_id = u.building_id or v.building_id
            bldg = buildings_by_id.get(bldg_id) if bldg_id else None
            bldg_name = bldg.short_name if bldg else "Building"
            seg_dist = 0.0
            seg_nodes = [u.id]
            j = i
            while j < len(path_edges) and path_edges[j].edge_type == etype:
                seg_dist += float(path_edges[j].distance_m)
                seg_nodes.append(path_nodes[j + 1].id)
                j += 1
            end_floor = path_nodes[j].floor
            floor_diff = abs(end_floor - start_floor)
            floors_crossed += floor_diff
            direction = "up" if end_floor > start_floor else "down"
            if etype == "elevator":
                title = f"Take the Lift {direction} to {_floor_label(end_floor)}"
                detail = f"Go to {bldg_name}, take the Lift from {_floor_label(start_floor)} to {_floor_label(end_floor)}."
                icon = "elevator"
            else:
                verb = "Climb" if direction == "up" else "Walk down"
                lift_hint = f" (or take the Lift to {_floor_label(end_floor)})" if (bldg and bldg.has_elevator) else ""
                title = f"{verb} Staircase to {_floor_label(end_floor)}"
                detail = f"Inside {bldg_name}: take the staircase {direction} {floor_diff} floor{'s' if floor_diff != 1 else ''} to {_floor_label(end_floor)}{lift_hint}."
                icon = "stairs"
            steps.append(
                {
                    "index": step_num,
                    "phase": "vertical",
                    "icon": icon,
                    "title": title,
                    "detail": detail,
                    "distance_m": round(seg_dist, 1),
                    "building_id": bldg_id,
                    "floor": end_floor,
                    "node_ids": seg_nodes,
                }
            )
            step_num += 1
            i = j
            continue

        # 2. Building entrance / exit transitions
        if edge.edge_type == "entrance":
            entering = u.building_id is None and v.building_id is not None
            bldg_id = v.building_id if entering else u.building_id
            bldg = buildings_by_id.get(bldg_id) if bldg_id else None
            bldg_name = bldg.short_name if bldg else "Building"
            if entering:
                title = f"Enter {bldg_name}"
                detail = f"Use {v.label} into {bldg_name} (Ground Floor)."
                icon = "enter"
            else:
                title = f"Exit {bldg_name}"
                detail = f"Exit {bldg_name} via {u.label} onto {v.label}."
                icon = "exit"
            steps.append(
                {
                    "index": step_num,
                    "phase": "entrance",
                    "icon": icon,
                    "title": title,
                    "detail": detail,
                    "distance_m": round(float(edge.distance_m), 1),
                    "building_id": bldg_id,
                    "floor": 0,
                    "node_ids": [u.id, v.id],
                }
            )
            step_num += 1
            i += 1
            continue

        # 3. Outdoor walkway run (group until entrance or sharp turn > 48 deg)
        if edge.edge_type == "walkway":
            seg_dist = 0.0
            seg_nodes = [u.id]
            start_out = u
            j = i
            prev_bearing = None
            while j < len(path_edges) and path_edges[j].edge_type == "walkway":
                nu = path_nodes[j]
                nv = path_nodes[j + 1]
                if nu.lat is not None and nv.lat is not None:
                    b_deg, _ = _bearing_compass(nu.lat, nu.lng, nv.lat, nv.lng)
                    if prev_bearing is not None:
                        diff = abs((b_deg - prev_bearing + 180) % 360 - 180)
                        if diff > 48 and seg_dist >= 12.0:
                            break
                    prev_bearing = b_deg
                seg_dist += float(path_edges[j].distance_m)
                seg_nodes.append(nv.id)
                j += 1
            end_out = path_nodes[j]
            compass = ""
            if start_out.lat is not None and end_out.lat is not None:
                _, compass = _bearing_compass(start_out.lat, start_out.lng, end_out.lat, end_out.lng)
            dir_text = f"Head {compass} " if compass else "Walk "
            title = f"Walk to {end_out.label}"
            detail = f"{dir_text}from {start_out.label} toward {end_out.label}."
            steps.append(
                {
                    "index": step_num,
                    "phase": "outdoor",
                    "icon": "walk",
                    "title": title,
                    "detail": detail,
                    "distance_m": round(seg_dist, 1),
                    "building_id": None,
                    "floor": 0,
                    "node_ids": seg_nodes,
                }
            )
            step_num += 1
            i = j
            continue

        # 4. Indoor corridor run on the same building + floor
        if edge.edge_type == "corridor":
            bldg_id = u.building_id or v.building_id
            floor = u.floor
            bldg = buildings_by_id.get(bldg_id) if bldg_id else None
            bldg_name = bldg.short_name if bldg else "Building"
            seg_dist = 0.0
            seg_nodes = [u.id]
            j = i
            while (
                j < len(path_edges)
                and path_edges[j].edge_type == "corridor"
                and (path_nodes[j + 1].building_id == bldg_id)
                and (path_nodes[j + 1].floor == floor)
            ):
                seg_dist += float(path_edges[j].distance_m)
                seg_nodes.append(path_nodes[j + 1].id)
                j += 1
            end_in = path_nodes[j]
            if end_in.node_type == "room_door":
                title = f"Proceed to {end_in.label.replace(' Door', '')}"
                detail = f"Follow the {_floor_label(floor)} corridor in {bldg_name} directly to {end_in.label.replace(' Door', '')}."
            else:
                title = f"Walk along {_floor_label(floor)} Corridor"
                detail = f"In {bldg_name} ({_floor_label(floor)}), continue along corridor to {end_in.label}."
            steps.append(
                {
                    "index": step_num,
                    "phase": "indoor",
                    "icon": "corridor",
                    "title": title,
                    "detail": detail,
                    "distance_m": round(seg_dist, 1),
                    "building_id": bldg_id,
                    "floor": floor,
                    "node_ids": seg_nodes,
                }
            )
            step_num += 1
            i = j
            continue

        # Fallback generic edge
        steps.append(
            {
                "index": step_num,
                "phase": "indoor" if u.building_id else "outdoor",
                "icon": "walk",
                "title": f"Continue to {v.label}",
                "detail": edge.note or f"Move from {u.label} to {v.label}.",
                "distance_m": round(float(edge.distance_m), 1),
                "building_id": v.building_id,
                "floor": v.floor,
                "node_ids": [u.id, v.id],
            }
        )
        step_num += 1
        i += 1

    # Final arrival step
    last_node = path_nodes[-1]
    dest_bldg = buildings_by_id.get(last_node.building_id) if last_node.building_id else None
    where_txt = (
        f"{dest_bldg.short_name}, {_floor_label(last_node.floor)}"
        if dest_bldg
        else "Outdoor Campus"
    )
    room_suffix = f" ({end_location.room_code})" if end_location and end_location.room_code else ""
    steps.append(
        {
            "index": step_num,
            "phase": "arrival",
            "icon": "pin",
            "title": f"Arrive at {end_label}{room_suffix}",
            "detail": f"Destination reached at {where_txt}.",
            "distance_m": 0.0,
            "building_id": last_node.building_id,
            "floor": last_node.floor,
            "node_ids": [last_node.id],
        }
    )

    meta = {
        "floors_crossed": floors_crossed,
        "uses_stairs": uses_stairs,
        "uses_elevator": uses_elevator,
    }

    if (
        end_location is not None
        and end_location.lat is not None
        and end_location.lng is not None
        and not (abs(end_location.lat) < 0.001 and abs(end_location.lng) < 0.001)
    ):
        last_out = outdoor_points[-1] if outdoor_points else None
        if (
            last_out is None
            or abs(last_out["lat"] - end_location.lat) > 1e-6
            or abs(last_out["lng"] - end_location.lng) > 1e-6
        ):
            outdoor_points.append(
                {
                    "node_id": last_node.id,
                    "label": end_label,
                    "lat": end_location.lat,
                    "lng": end_location.lng,
                    "node_type": "destination",
                }
            )

    return steps, outdoor_points, indoor_segments, meta


def compute_route(
    from_location_id: str | None = None,
    to_location_id: str | None = None,
    from_node_id: str | None = None,
    to_node_id: str | None = None,
    accessible_only: bool = False,
    from_lat: float | None = None,
    from_lng: float | None = None,
) -> RouteResult:
    """Resolve endpoints and calculate an optimal campus + indoor route."""
    from .db import db

    from_loc = db.session.get(Location, from_location_id) if from_location_id else None
    to_loc = db.session.get(Location, to_location_id) if to_location_id else None

    gps_snap = None
    if from_lat is not None and from_lng is not None and not from_node_id and not from_loc:
        gps_snap = find_nearest_outdoor_node(float(from_lat), float(from_lng))
        if gps_snap.get("nearest_node"):
            from_node_id = gps_snap["nearest_node"]["id"]

    start_nid = from_node_id or (from_loc.node_id if from_loc else None)
    end_nid = to_node_id or (to_loc.node_id if to_loc else None)

    if not start_nid or not end_nid:
        return RouteResult(ok=False, error="Both a valid starting point and destination are required.")

    all_nodes = NavNode.query.all()
    nodes_by_id = {n.id: n for n in all_nodes}
    if start_nid not in nodes_by_id or end_nid not in nodes_by_id:
        return RouteResult(ok=False, error="Selected navigation node could not be found in campus graph.")

    all_edges = NavEdge.query.all()
    buildings_by_id = {b.id: b for b in Building.query.all()}

    adj = _build_adjacency(nodes_by_id, all_edges, accessible_only=accessible_only, ignore_blocked=False)
    solved = _dijkstra(start_nid, end_nid, adj)

    if solved is None:
        # Diagnose why routing failed so the user gets clear actionable feedback
        if accessible_only:
            non_acc_adj = _build_adjacency(nodes_by_id, all_edges, accessible_only=False, ignore_blocked=False)
            if _dijkstra(start_nid, end_nid, non_acc_adj) is not None:
                return RouteResult(
                    ok=False,
                    error="No step-free (elevator-only) path is currently open for this destination — an elevator may be under maintenance or absent. Switch off 'Step-Free Route' to see staircase directions.",
                )
        unblocked_adj = _build_adjacency(nodes_by_id, all_edges, accessible_only=accessible_only, ignore_blocked=True)
        if _dijkstra(start_nid, end_nid, unblocked_adj) is not None:
            return RouteResult(
                ok=False,
                error="All connecting walkways or indoor corridors to this destination are currently closed/blocked by Campus Admin.",
            )
        return RouteResult(ok=False, error="No connected route found between the selected locations.")

    path_node_ids, path_edges, total_dist_m = solved
    path_nodes = [nodes_by_id[nid] for nid in path_node_ids]

    start_label = from_loc.name if from_loc else nodes_by_id[start_nid].label
    end_label = to_loc.name if to_loc else nodes_by_id[end_nid].label

    steps, outdoor_points, indoor_segments, meta = _generate_steps_and_segments(
        path_nodes, path_edges, buildings_by_id, start_label, end_label, to_loc
    )

    # Prepend live GPS point or origin room coordinates if available
    if from_lat is not None and from_lng is not None:
        try:
            g_lat, g_lng = float(from_lat), float(from_lng)
            sn = nodes_by_id[start_nid]
            approach_m = haversine_m(g_lat, g_lng, sn.lat, sn.lng) if (sn.lat and sn.lng) else 0.0
            if approach_m <= 2500.0:
                outdoor_points.insert(
                    0,
                    {
                        "node_id": "live-gps",
                        "label": "Your Live GPS Location",
                        "lat": g_lat,
                        "lng": g_lng,
                        "node_type": "gps",
                    },
                )
                total_dist_m = round(total_dist_m + approach_m, 1)
                steps.insert(
                    0,
                    {
                        "index": 0,
                        "phase": "outdoor",
                        "icon": "walk",
                        "title": f"Walk from Your Live GPS to {sn.label}",
                        "detail": f"Head {round(approach_m, 1)} m from your GPS position to enter the campus path at {sn.label}.",
                        "distance_m": round(approach_m, 1),
                        "building_id": None,
                        "floor": 0,
                        "node_ids": ["live-gps", sn.id],
                    },
                )
                for idx, st in enumerate(steps, start=1):
                    st["index"] = idx
                start_label = "My Live GPS Location"
        except (TypeError, ValueError):
            pass
    elif (
        from_loc is not None
        and from_loc.lat is not None
        and from_loc.lng is not None
        and not (abs(from_loc.lat) < 0.001 and abs(from_loc.lng) < 0.001)
    ):
        first_out = outdoor_points[0] if outdoor_points else None
        if (
            first_out is None
            or abs(first_out["lat"] - from_loc.lat) > 1e-6
            or abs(first_out["lng"] - from_loc.lng) > 1e-6
        ):
            outdoor_points.insert(
                0,
                {
                    "node_id": path_nodes[0].id,
                    "label": start_label,
                    "lat": from_loc.lat,
                    "lng": from_loc.lng,
                    "node_type": "origin",
                },
            )

    warnings: list[str] = []
    if gps_snap and not gps_snap.get("on_campus"):
        warnings.append("Live GPS is outside Bibwewadi campus — campus route starts at Main Gate. Use 'Open in Google Maps' for turn-by-turn directions to campus.")
    if from_loc and from_loc.status != "Open":
        warnings.append(f"Origin '{from_loc.name}' is currently marked {from_loc.status}.")
    if to_loc and to_loc.status != "Open":
        warnings.append(f"Destination '{to_loc.name}' is currently marked {to_loc.status}.")
    for b_seg in indoor_segments:
        b = buildings_by_id.get(b_seg["building_id"])
        if b and b.status != "Open":
            msg = f"{b.short_name} is currently marked {b.status}."
            if msg not in warnings:
                warnings.append(msg)

    floor_instruction = None
    if to_loc and to_loc.building_id and to_loc.floor > 0:
        dest_b = buildings_by_id.get(to_loc.building_id)
        if dest_b:
            if meta["uses_elevator"] or accessible_only:
                via = "Lift"
            elif dest_b.has_elevator:
                via = "Lift or Stairs"
            else:
                via = "Stairs"
            floor_instruction = f"Go to {dest_b.short_name}, take the {via} to {_floor_label(to_loc.floor)}"

    est_seconds = max(15, round((total_dist_m / WALKING_SPEED_MPS) + meta["floors_crossed"] * VERTICAL_FLOOR_PENALTY_SEC))
    est_minutes = max(1, round(est_seconds / 60.0))

    return RouteResult(
        ok=True,
        payload={
            "from": {
                "location_id": from_loc.id if from_loc else None,
                "node_id": start_nid,
                "label": start_label,
                "location": from_loc.to_dict() if from_loc else None,
            },
            "to": {
                "location_id": to_loc.id if to_loc else None,
                "node_id": end_nid,
                "label": end_label,
                "location": to_loc.to_dict() if to_loc else None,
            },
            "summary": {
                "total_distance_m": total_dist_m,
                "estimated_seconds": est_seconds,
                "estimated_minutes": est_minutes,
                "accessible_only": accessible_only,
                "floors_crossed": meta["floors_crossed"],
                "uses_stairs": meta["uses_stairs"],
                "uses_elevator": meta["uses_elevator"],
                "floor_instruction": floor_instruction,
                "warnings": warnings,
            },
            "outdoor_path": outdoor_points,
            "indoor_segments": indoor_segments,
            "steps": steps,
            "node_ids": path_node_ids,
        },
    )


def find_nearest_outdoor_node(lat: float, lng: float) -> dict:
    """Snap GPS coordinates to the nearest VIT Pune outdoor navigation node."""
    outdoor_nodes = NavNode.query.filter(
        NavNode.building_id.is_(None),
        NavNode.lat.isnot(None),
        NavNode.lng.isnot(None),
    ).all()

    best_node: NavNode | None = None
    best_dist = float("inf")
    for n in outdoor_nodes:
        d = haversine_m(lat, lng, n.lat, n.lng)
        if d < best_dist:
            best_dist = d
            best_node = n

    if best_node is None:
        return {"on_campus": False, "distance_m": None, "nearest_node": None, "nearest_location": None}

    on_campus = best_dist <= 350.0
    nearest_loc = Location.query.filter_by(node_id=best_node.id).first()
    if not on_campus:
        # Fallback recommendation for off-campus users: Main Gate
        gate_node = NavNode.query.filter_by(id="out-gate-main").first() or best_node
        gate_loc = Location.query.filter_by(id="loc-main-gate").first()
        return {
            "on_campus": False,
            "distance_m": round(best_dist, 1),
            "nearest_node": _node_snapshot(gate_node),
            "nearest_location": gate_loc.to_dict() if gate_loc else None,
        }

    return {
        "on_campus": True,
        "distance_m": round(best_dist, 1),
        "nearest_node": _node_snapshot(best_node),
        "nearest_location": nearest_loc.to_dict() if nearest_loc else None,
    }


def find_nearest_by_category(
    category: str,
    from_location_id: str | None = None,
    from_node_id: str | None = None,
    accessible_only: bool = False,
) -> RouteResult:
    """Find and compute route to the closest open location in a given category."""
    candidates = Location.query.filter(
        Location.category == category,
        Location.status == "Open",
    ).all()
    if not candidates:
        return RouteResult(ok=False, error=f"No open '{category}' locations found on campus.")

    best_result: RouteResult | None = None
    best_dist = float("inf")
    for cand in candidates:
        if from_location_id and cand.id == from_location_id:
            continue
        res = compute_route(
            from_location_id=from_location_id,
            from_node_id=from_node_id,
            to_location_id=cand.id,
            accessible_only=accessible_only,
        )
        if res.ok and res.payload:
            d = res.payload["summary"]["total_distance_m"]
            if d < best_dist:
                best_dist = d
                best_result = res

    if best_result is None:
        return RouteResult(ok=False, error=f"No reachable '{category}' location found with current path filters.")
    return best_result
