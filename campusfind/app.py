"""Flask application factory and REST APIs for Campusfind (VIT Pune)."""

from __future__ import annotations

import os
import re
import tempfile
from functools import wraps
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash

from .db import (
    AdminUser,
    Building,
    Location,
    NavEdge,
    NavNode,
    Notice,
    RouteLog,
    SavedPlace,
    ScheduleEntry,
    SearchLog,
    db,
)
from .routing import compute_route, find_nearest_by_category, find_nearest_outdoor_node
from .seed import haversine_m, seed_database

BASE_DIR = Path(__file__).resolve().parent.parent


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned or "loc"


def _score_location(loc: Location, query: str, building_name_map: dict[str, str]) -> int:
    """Rank search relevance across room codes, names, aliases, departments, and buildings."""
    q = query.strip().lower()
    if not q:
        return 1

    code = (loc.room_code or "").lower()
    name = (loc.name or "").lower()
    aliases = (loc.aliases or "").lower()
    dept = (loc.department or "").lower()
    cat = (loc.category or "").lower()
    desc = (loc.description or "").lower()
    bname = building_name_map.get(loc.building_id or "", "").lower()

    score = 0
    if code == q:
        score += 200
    elif code.startswith(q):
        score += 130
    elif q in code:
        score += 90

    if name == q:
        score += 180
    elif name.startswith(q):
        score += 120
    elif q in name:
        score += 80

    if q in aliases:
        score += 75
    if q in dept:
        score += 55
    if q in bname:
        score += 45
    if q in cat:
        score += 40
    if q in desc:
        score += 20

    # Tokenized multi-word matching (e.g. "bldg 1 lab" or "nvidia gpu")
    tokens = [t for t in re.split(r"\s+", q) if t]
    if len(tokens) > 1:
        haystack = f"{code} {name} {aliases} {dept} {bname} {cat} {desc}"
        if all(tok in haystack for tok in tokens):
            score += 70

    return score


def _resolve_database_uri(default_db_path: Path) -> str:
    """Resolve database URI from environment, normalizing postgres:// for SQLAlchemy."""
    raw = (
        os.environ.get("CAMPUSFIND_DATABASE_URI")
        or os.environ.get("DATABASE_URL")
        or f"sqlite:///{default_db_path.as_posix()}"
    )
    if raw.startswith("postgres://"):
        raw = "postgresql://" + raw[len("postgres://") :]
    return raw


def _default_instance_path() -> Path:
    """Use /tmp on read-only serverless runtimes like Vercel, else local instance/."""
    if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
        return Path(tempfile.gettempdir()) / "campusfind_instance"
    return BASE_DIR / "instance"


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Campusfind Flask web application."""
    runtime_instance = _default_instance_path()
    try:
        os.makedirs(runtime_instance, exist_ok=True)
    except OSError:
        runtime_instance = Path(tempfile.gettempdir()) / "campusfind_instance"
        os.makedirs(runtime_instance, exist_ok=True)

    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
        instance_path=str(runtime_instance),
    )
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    default_db_path = Path(app.instance_path) / "campusfind.db"

    app.config.from_mapping(
        SECRET_KEY=(
            os.environ.get("CAMPUSFIND_SECRET_KEY")
            or os.environ.get("SECRET_KEY")
            or "campusfind-vit-pune-dev-secret-2026"
        ),
        SQLALCHEMY_DATABASE_URI=_resolve_database_uri(default_db_path),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    with app.app_context():
        db.create_all()
        try:
            seed_database()
        except IntegrityError:
            db.session.rollback()

    def admin_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            admin_id = session.get("admin_id")
            if not admin_id or db.session.get(AdminUser, admin_id) is None:
                return jsonify({"ok": False, "error": "Admin authentication required."}), 401
            return fn(*args, **kwargs)

        return wrapper

    # ------------------------------------------------------------------
    # Pages & Health
    # ------------------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "project": "Campusfind", "campus": "VIT Pune Bibwewadi"})

    @app.get("/robots.txt")
    def robots_txt():
        base = request.url_root.rstrip("/")
        body = f"User-agent: *\nAllow: /\nDisallow: /api/admin/\nSitemap: {base}/sitemap.xml\n"
        return Response(body, mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap_xml():
        base = request.url_root.rstrip("/")
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{base}/</loc><changefreq>weekly</changefreq><priority>1.0</priority></url>\n"
            "</urlset>\n"
        )
        return Response(xml, mimetype="application/xml")

    # ------------------------------------------------------------------
    # Public Campus Data, Map, Indoor Floorplans, Search & Routing
    # ------------------------------------------------------------------
    @app.get("/api/bootstrap")
    def api_bootstrap():
        buildings = [b.to_dict() for b in Building.query.order_by(Building.code).all()]
        locations = [loc.to_dict() for loc in Location.query.order_by(Location.name).all()]
        outdoor_nodes = [
            n.to_dict()
            for n in NavNode.query.filter(NavNode.building_id.is_(None)).all()
        ]
        # Include outdoor edges + building entrance links for map visualization & closures
        outdoor_node_ids = {n["id"] for n in outdoor_nodes}
        entrance_nodes = [n.to_dict() for n in NavNode.query.filter_by(node_type="entrance").all()]
        map_node_ids = outdoor_node_ids | {n["id"] for n in entrance_nodes}
        outdoor_edges = [
            e.to_dict()
            for e in NavEdge.query.all()
            if e.from_node_id in map_node_ids and e.to_node_id in map_node_ids
        ]
        notices = [
            n.to_dict()
            for n in Notice.query.filter_by(active=True).order_by(Notice.created_at.desc()).all()
        ]

        categories = sorted({loc["category"] for loc in locations})
        admin_id = session.get("admin_id")
        admin_user = db.session.get(AdminUser, admin_id) if admin_id else None

        return jsonify(
            {
                "campus": {
                    "name": "Vishwakarma Institute of Technology, Pune",
                    "short_name": "VIT Pune",
                    "address": "Survey No. 666, Upper Indiranagar, Bibwewadi, Pune 411037",
                    "center": {"lat": 18.4638, "lng": 73.8680},
                },
                "buildings": buildings,
                "locations": locations,
                "categories": categories,
                "outdoor_nodes": outdoor_nodes + entrance_nodes,
                "outdoor_edges": outdoor_edges,
                "notices": notices,
                "admin": {
                    "authenticated": admin_user is not None,
                    "email": admin_user.email if admin_user else None,
                    "name": admin_user.name if admin_user else None,
                },
            }
        )

    @app.get("/api/buildings")
    def api_buildings():
        buildings = [b.to_dict() for b in Building.query.order_by(Building.code).all()]
        return jsonify({"ok": True, "buildings": buildings})

    @app.get("/api/buildings/<building_id>/floorplan")
    def api_building_floorplan(building_id: str):
        building = db.session.get(Building, building_id)
        if building is None:
            return jsonify({"ok": False, "error": "Building not found."}), 404

        floor = request.args.get("floor", default=0, type=int)
        if floor < 0 or floor >= building.floors:
            floor = 0

        rooms = [
            loc.to_dict()
            for loc in Location.query.filter_by(building_id=building_id, floor=floor)
            .order_by(Location.room_code, Location.name)
            .all()
        ]
        all_building_rooms = [
            loc.to_dict()
            for loc in Location.query.filter_by(building_id=building_id)
            .order_by(Location.floor, Location.room_code, Location.name)
            .all()
        ]
        floor_nodes = [
            n.to_dict()
            for n in NavNode.query.filter_by(building_id=building_id, floor=floor).all()
        ]
        floor_node_ids = {n["id"] for n in floor_nodes}
        floor_edges = [
            e.to_dict()
            for e in NavEdge.query.all()
            if e.from_node_id in floor_node_ids and e.to_node_id in floor_node_ids
        ]

        # Check vertical connector status (stairs / elevator) for this building on this floor
        bldg_node_ids = {n.id for n in NavNode.query.filter_by(building_id=building_id).all()}
        vertical_edges = [
            e.to_dict()
            for e in NavEdge.query.filter(NavEdge.edge_type.in_(["stairs", "elevator"])).all()
            if e.from_node_id in bldg_node_ids and e.to_node_id in bldg_node_ids
        ]

        return jsonify(
            {
                "ok": True,
                "building": building.to_dict(),
                "floor": floor,
                "floor_label": "Ground Floor" if floor == 0 else f"Floor {floor}",
                "rooms": rooms,
                "all_rooms": all_building_rooms,
                "nodes": floor_nodes,
                "edges": floor_edges,
                "vertical_edges": vertical_edges,
            }
        )

    @app.get("/api/search")
    def api_search():
        q = (request.args.get("q") or "").strip()
        category = (request.args.get("category") or "All").strip()
        building_id = (request.args.get("building_id") or "").strip()
        floor_param = request.args.get("floor", default=None, type=int)
        accessible_only = request.args.get("accessible", default="0") in ("1", "true", "yes")
        open_only = request.args.get("open_only", default="0") in ("1", "true", "yes")
        should_log = request.args.get("log", default="0") in ("1", "true", "yes")

        buildings = Building.query.all()
        building_name_map = {b.id: f"{b.name} {b.short_name} {b.code}" for b in buildings}

        query_set = Location.query
        if category and category != "All":
            query_set = query_set.filter(Location.category == category)
        if building_id:
            query_set = query_set.filter(Location.building_id == building_id)
        if floor_param is not None:
            query_set = query_set.filter(Location.floor == floor_param)
        if accessible_only:
            query_set = query_set.filter(Location.is_accessible.is_(True))
        if open_only:
            query_set = query_set.filter(Location.status == "Open")

        candidates = query_set.all()
        scored: list[tuple[int, Location]] = []
        for loc in candidates:
            s = _score_location(loc, q, building_name_map)
            if not q or s > 0:
                scored.append((s, loc))

        scored.sort(key=lambda item: (-item[0], item[1].name))
        results = [item[1].to_dict() for item in scored[:80]]

        # Also return matching buildings when searching
        matching_buildings = []
        if q:
            ql = q.lower()
            for b in buildings:
                if (
                    ql in b.name.lower()
                    or ql in b.short_name.lower()
                    or ql in b.code.lower()
                    or ql in b.departments.lower()
                ):
                    matching_buildings.append(b.to_dict())

        if should_log and q:
            top_id = results[0]["id"] if results else None
            db.session.add(SearchLog(query=q[:160], selected_location_id=top_id, category=category[:48]))
            db.session.commit()

        return jsonify(
            {
                "ok": True,
                "query": q,
                "count": len(results),
                "results": results,
                "buildings": matching_buildings,
            }
        )

    @app.post("/api/search/log")
    def api_search_log():
        data = request.get_json(silent=True) or {}
        q = (data.get("query") or "").strip()
        selected_id = data.get("selected_location_id")
        category = (data.get("category") or "All").strip()
        if q:
            db.session.add(
                SearchLog(
                    query=q[:160],
                    selected_location_id=selected_id,
                    category=category[:48],
                )
            )
            db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/route")
    def api_route():
        data = request.get_json(silent=True) or {}
        from_location_id = data.get("from_location_id")
        to_location_id = data.get("to_location_id")
        from_node_id = data.get("from_node_id")
        to_node_id = data.get("to_node_id")
        accessible_only = bool(data.get("accessible_only", False))
        from_lat = data.get("from_lat")
        from_lng = data.get("from_lng")

        res = compute_route(
            from_location_id=from_location_id,
            to_location_id=to_location_id,
            from_node_id=from_node_id,
            to_node_id=to_node_id,
            accessible_only=accessible_only,
            from_lat=float(from_lat) if from_lat is not None else None,
            from_lng=float(from_lng) if from_lng is not None else None,
        )
        if not res.ok:
            return jsonify({"ok": False, "error": res.error}), 400

        payload = res.payload
        db.session.add(
            RouteLog(
                from_location_id=from_location_id or (from_node_id or "unknown"),
                to_location_id=to_location_id or (to_node_id or "unknown"),
                accessible_only=accessible_only,
                total_distance_m=payload["summary"]["total_distance_m"],
            )
        )
        db.session.commit()
        return jsonify({"ok": True, "route": payload})

    @app.post("/api/route/nearest")
    def api_route_nearest():
        data = request.get_json(silent=True) or {}
        category = (data.get("category") or "").strip()
        from_location_id = data.get("from_location_id")
        from_node_id = data.get("from_node_id")
        accessible_only = bool(data.get("accessible_only", False))

        if not category:
            return jsonify({"ok": False, "error": "Category is required."}), 400

        res = find_nearest_by_category(
            category=category,
            from_location_id=from_location_id,
            from_node_id=from_node_id,
            accessible_only=accessible_only,
        )
        if not res.ok:
            return jsonify({"ok": False, "error": res.error}), 400

        payload = res.payload
        db.session.add(
            RouteLog(
                from_location_id=from_location_id or (from_node_id or "unknown"),
                to_location_id=payload["to"]["location_id"] or payload["to"]["node_id"],
                accessible_only=accessible_only,
                total_distance_m=payload["summary"]["total_distance_m"],
            )
        )
        db.session.commit()
        return jsonify({"ok": True, "route": payload})

    @app.post("/api/locate")
    def api_locate():
        data = request.get_json(silent=True) or {}
        lat = data.get("lat")
        lng = data.get("lng")
        if lat is None or lng is None:
            return jsonify({"ok": False, "error": "Latitude and longitude are required."}), 400
        try:
            snap = find_nearest_outdoor_node(float(lat), float(lng))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Invalid coordinate values."}), 400
        return jsonify({"ok": True, **snap})

    @app.get("/api/notices")
    def api_notices():
        active_only = request.args.get("active", default="1") in ("1", "true", "yes")
        q = Notice.query
        if active_only:
            q = q.filter_by(active=True)
        notices = [n.to_dict() for n in q.order_by(Notice.created_at.desc()).all()]
        return jsonify({"ok": True, "notices": notices})

    # ------------------------------------------------------------------
    # Student / Individual Dashboard APIs
    # ------------------------------------------------------------------
    @app.get("/api/dashboard")
    def api_dashboard():
        profile_id = (request.args.get("profile_id") or "default").strip() or "default"
        saved_places = [
            s.to_dict()
            for s in SavedPlace.query.filter_by(profile_id=profile_id)
            .order_by(SavedPlace.created_at.desc())
            .all()
        ]
        schedule = [
            sc.to_dict()
            for sc in ScheduleEntry.query.filter_by(profile_id=profile_id)
            .order_by(ScheduleEntry.id.asc())
            .all()
        ]
        notices = [
            n.to_dict()
            for n in Notice.query.filter_by(active=True)
            .order_by(Notice.created_at.desc())
            .all()
        ]
        buildings_count = Building.query.count()
        locations_count = Location.query.count()
        accessible_buildings = Building.query.filter_by(is_accessible=True).count()
        blocked_edges = NavEdge.query.filter_by(is_blocked=True).count()

        # Popular quick spots
        popular_ids = [
            "loc-main-gate",
            "loc-lib-reading",
            "loc-canteen-hall",
            "loc-nvidia-lab",
            "loc-tnp",
            "loc-aud-main",
            "loc-student-section",
            "loc-boat-club",
        ]
        popular = [
            loc.to_dict()
            for loc in Location.query.filter(Location.id.in_(popular_ids)).all()
        ]

        return jsonify(
            {
                "ok": True,
                "profile_id": profile_id,
                "saved_places": saved_places,
                "schedule": schedule,
                "notices": notices,
                "popular_locations": popular,
                "stats": {
                    "buildings": buildings_count,
                    "locations": locations_count,
                    "accessible_buildings": accessible_buildings,
                    "active_notices": len(notices),
                    "blocked_paths": blocked_edges,
                },
            }
        )

    @app.post("/api/saved-places")
    def api_add_saved_place():
        data = request.get_json(silent=True) or {}
        profile_id = (data.get("profile_id") or "default").strip() or "default"
        location_id = (data.get("location_id") or "").strip()
        custom_label = (data.get("custom_label") or "").strip()[:64]

        loc = db.session.get(Location, location_id)
        if loc is None:
            return jsonify({"ok": False, "error": "Location not found."}), 404

        existing = SavedPlace.query.filter_by(profile_id=profile_id, location_id=location_id).first()
        if existing:
            if custom_label:
                existing.custom_label = custom_label
                db.session.commit()
            return jsonify({"ok": True, "saved_place": existing.to_dict(), "already_saved": True})

        item = SavedPlace(
            profile_id=profile_id,
            location_id=location_id,
            custom_label=custom_label or loc.name[:64],
        )
        db.session.add(item)
        db.session.commit()
        return jsonify({"ok": True, "saved_place": item.to_dict()}), 201

    @app.delete("/api/saved-places/<int:saved_id>")
    def api_delete_saved_place(saved_id: int):
        item = db.session.get(SavedPlace, saved_id)
        if item is None:
            return jsonify({"ok": False, "error": "Saved place not found."}), 404
        db.session.delete(item)
        db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/schedule")
    def api_add_schedule():
        data = request.get_json(silent=True) or {}
        profile_id = (data.get("profile_id") or "default").strip() or "default"
        day_of_week = (data.get("day_of_week") or "Today").strip()[:16]
        time_slot = (data.get("time_slot") or "").strip()[:32]
        course_name = (data.get("course_name") or "").strip()[:120]
        location_id = (data.get("location_id") or "").strip()

        if not time_slot or not course_name or not location_id:
            return jsonify({"ok": False, "error": "Time slot, course name, and location are required."}), 400
        if db.session.get(Location, location_id) is None:
            return jsonify({"ok": False, "error": "Selected location does not exist."}), 404

        entry = ScheduleEntry(
            profile_id=profile_id,
            day_of_week=day_of_week,
            time_slot=time_slot,
            course_name=course_name,
            location_id=location_id,
        )
        db.session.add(entry)
        db.session.commit()
        return jsonify({"ok": True, "entry": entry.to_dict()}), 201

    @app.delete("/api/schedule/<int:entry_id>")
    def api_delete_schedule(entry_id: int):
        entry = db.session.get(ScheduleEntry, entry_id)
        if entry is None:
            return jsonify({"ok": False, "error": "Schedule entry not found."}), 404
        db.session.delete(entry)
        db.session.commit()
        return jsonify({"ok": True})

    # ------------------------------------------------------------------
    # Admin Authentication & Management APIs
    # ------------------------------------------------------------------
    @app.post("/api/admin/login")
    def api_admin_login():
        data = request.get_json(silent=True) or {}
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        user = AdminUser.query.filter(func.lower(AdminUser.email) == email).first()
        if not user or not check_password_hash(user.password_hash, password):
            return jsonify({"ok": False, "error": "Invalid admin email or password."}), 401

        session["admin_id"] = user.id
        return jsonify(
            {
                "ok": True,
                "admin": {"id": user.id, "email": user.email, "name": user.name},
            }
        )

    @app.post("/api/admin/logout")
    def api_admin_logout():
        session.pop("admin_id", None)
        return jsonify({"ok": True})

    @app.get("/api/admin/session")
    def api_admin_session():
        admin_id = session.get("admin_id")
        user = db.session.get(AdminUser, admin_id) if admin_id else None
        return jsonify(
            {
                "authenticated": user is not None,
                "admin": {"id": user.id, "email": user.email, "name": user.name} if user else None,
            }
        )

    @app.get("/api/admin/overview")
    @admin_required
    def api_admin_overview():
        nodes_map = {n.id: n for n in NavNode.query.all()}
        locs_map = {loc.id: loc.name for loc in Location.query.all()}

        # Top searched queries
        top_searches_rows = (
            db.session.query(SearchLog.query, func.count(SearchLog.id).label("cnt"))
            .group_by(SearchLog.query)
            .order_by(func.count(SearchLog.id).desc())
            .limit(8)
            .all()
        )
        top_searches = [{"query": row[0], "count": row[1]} for row in top_searches_rows]

        # Top routed destinations
        top_dest_rows = (
            db.session.query(RouteLog.to_location_id, func.count(RouteLog.id).label("cnt"))
            .group_by(RouteLog.to_location_id)
            .order_by(func.count(RouteLog.id).desc())
            .limit(8)
            .all()
        )
        top_destinations = [
            {
                "location_id": row[0],
                "name": locs_map.get(row[0], row[0]),
                "count": row[1],
            }
            for row in top_dest_rows
        ]

        recent_searches = [
            {
                "id": s.id,
                "query": s.query,
                "category": s.category,
                "selected_location_id": s.selected_location_id,
                "selected_name": locs_map.get(s.selected_location_id, ""),
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in db.session.query(SearchLog).order_by(SearchLog.id.desc()).limit(12).all()
        ]
        recent_routes = [
            {
                "id": r.id,
                "from_name": locs_map.get(r.from_location_id, r.from_location_id),
                "to_name": locs_map.get(r.to_location_id, r.to_location_id),
                "accessible_only": r.accessible_only,
                "total_distance_m": r.total_distance_m,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in RouteLog.query.order_by(RouteLog.id.desc()).limit(12).all()
        ]

        edges_payload = []
        for e in NavEdge.query.order_by(NavEdge.id.asc()).all():
            u = nodes_map.get(e.from_node_id)
            v = nodes_map.get(e.to_node_id)
            if not u or not v:
                continue
            # Present outdoor walkways, entrances, elevators, and stairs for admin closure controls
            if e.edge_type in ("walkway", "entrance", "elevator", "stairs"):
                edges_payload.append(
                    {
                        **e.to_dict(),
                        "from_label": u.label,
                        "to_label": v.label,
                        "building_id": u.building_id or v.building_id,
                    }
                )

        total_routes = RouteLog.query.count()
        accessible_routes = RouteLog.query.filter_by(accessible_only=True).count()

        return jsonify(
            {
                "ok": True,
                "kpis": {
                    "buildings": Building.query.count(),
                    "locations": Location.query.count(),
                    "nodes": len(nodes_map),
                    "edges": NavEdge.query.count(),
                    "blocked_edges": NavEdge.query.filter_by(is_blocked=True).count(),
                    "active_notices": Notice.query.filter_by(active=True).count(),
                    "total_searches": db.session.query(SearchLog).count(),
                    "total_routes": total_routes,
                    "accessible_routes": accessible_routes,
                },
                "top_searches": top_searches,
                "top_destinations": top_destinations,
                "recent_searches": recent_searches,
                "recent_routes": recent_routes,
                "edges": edges_payload,
                "notices": [n.to_dict() for n in Notice.query.order_by(Notice.id.desc()).all()],
            }
        )

    @app.patch("/api/admin/buildings/<building_id>")
    @admin_required
    def api_admin_update_building(building_id: str):
        b = db.session.get(Building, building_id)
        if b is None:
            return jsonify({"ok": False, "error": "Building not found."}), 404

        data = request.get_json(silent=True) or {}
        if "status" in data and data["status"] in ("Open", "Restricted", "Maintenance", "Closed"):
            b.status = data["status"]
        if "open_hours" in data:
            b.open_hours = str(data["open_hours"]).strip()[:64]
        if "description" in data:
            b.description = str(data["description"]).strip()
        if "has_elevator" in data:
            b.has_elevator = bool(data["has_elevator"])
        if "is_accessible" in data:
            b.is_accessible = bool(data["is_accessible"])

        db.session.commit()
        return jsonify({"ok": True, "building": b.to_dict()})

    @app.post("/api/admin/locations")
    @admin_required
    def api_admin_create_location():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()[:160]
        if not name:
            return jsonify({"ok": False, "error": "Location name is required."}), 400

        building_id = (data.get("building_id") or "").strip() or None
        bldg = db.session.get(Building, building_id) if building_id else None
        if building_id and bldg is None:
            return jsonify({"ok": False, "error": "Selected building not found."}), 404

        floor = int(data.get("floor", 0) or 0)
        if bldg and (floor < 0 or floor >= bldg.floors):
            return jsonify({"ok": False, "error": f"Floor must be between 0 and {bldg.floors - 1}."}), 400

        base_slug = _slugify(f"{data.get('room_code', '')}-{name}")[:48]
        loc_id = f"loc-{base_slug}"
        suffix = 1
        while db.session.get(Location, loc_id) is not None:
            suffix += 1
            loc_id = f"loc-{base_slug[:42]}-{suffix}"

        node_id = f"node-{loc_id}"
        is_accessible = bool(data.get("is_accessible", True))

        if bldg:
            # Place neatly along floorplan if coordinates not specified
            existing_count = Location.query.filter_by(building_id=bldg.id, floor=floor).count()
            ix = float(data.get("indoor_x") or (120 + (existing_count % 3) * 260))
            iy = float(data.get("indoor_y") or (75 if existing_count % 2 == 0 else 390))
            iw = float(data.get("indoor_w") or 220)
            ih = float(data.get("indoor_h") or 140)
            lat = bldg.lat
            lng = bldg.lng
            door_x = ix + iw / 2.0
            door_y = iy + ih if iy < 310 else iy

            nav_node = NavNode(
                id=node_id,
                label=f"{name} Door",
                building_id=bldg.id,
                floor=floor,
                node_type="room_door",
                lat=lat,
                lng=lng,
                indoor_x=door_x,
                indoor_y=door_y,
                is_accessible=is_accessible,
            )
            db.session.add(nav_node)
            # Attach to closest corridor node on that floor
            corridor_suffix = "cw" if door_x < 350 else ("ce" if door_x > 650 else "cm")
            spine_id = f"{bldg.id}-f{floor}-{corridor_suffix}"
            if db.session.get(NavNode, spine_id) is None:
                spine_id = f"{bldg.id}-f{floor}-cm"
            if db.session.get(NavNode, spine_id) is not None:
                db.session.add(
                    NavEdge(
                        from_node_id=spine_id,
                        to_node_id=node_id,
                        distance_m=5.0,
                        edge_type="corridor",
                        is_accessible=is_accessible,
                        is_blocked=False,
                        note=f"Corridor access to {name}",
                    )
                )
        else:
            lat = float(data.get("lat") or 18.4638)
            lng = float(data.get("lng") or 73.8680)
            ix = iy = iw = ih = None
            nav_node = NavNode(
                id=node_id,
                label=name,
                building_id=None,
                floor=0,
                node_type="outdoor_walkway",
                lat=lat,
                lng=lng,
                is_accessible=is_accessible,
            )
            db.session.add(nav_node)
            # Attach to nearest existing outdoor walkway node
            outdoor_nodes = NavNode.query.filter(
                NavNode.building_id.is_(None), NavNode.lat.isnot(None), NavNode.lng.isnot(None)
            ).all()
            if outdoor_nodes:
                nearest = min(outdoor_nodes, key=lambda n: haversine_m(lat, lng, n.lat, n.lng))
                dist_m = max(4.0, haversine_m(lat, lng, nearest.lat, nearest.lng))
                db.session.add(
                    NavEdge(
                        from_node_id=nearest.id,
                        to_node_id=node_id,
                        distance_m=dist_m,
                        edge_type="walkway",
                        is_accessible=is_accessible,
                        is_blocked=False,
                        note=f"Walkway to {name}",
                    )
                )

        loc = Location(
            id=loc_id,
            building_id=building_id,
            name=name,
            room_code=str(data.get("room_code") or "").strip()[:32],
            aliases=str(data.get("aliases") or "").strip(),
            category=str(data.get("category") or "Classroom").strip()[:48],
            floor=floor if bldg else 0,
            lat=lat,
            lng=lng,
            indoor_x=ix,
            indoor_y=iy,
            indoor_w=iw,
            indoor_h=ih,
            description=str(data.get("description") or "").strip(),
            department=str(data.get("department") or "").strip()[:120],
            capacity=int(data["capacity"]) if data.get("capacity") not in (None, "") else None,
            open_hours=str(data.get("open_hours") or "08:00 AM – 06:30 PM").strip()[:64],
            is_accessible=is_accessible,
            status=str(data.get("status") or "Open").strip()[:32],
            node_id=node_id,
        )
        db.session.add(loc)
        db.session.commit()
        return jsonify({"ok": True, "location": loc.to_dict()}), 201

    @app.patch("/api/admin/locations/<location_id>")
    @admin_required
    def api_admin_update_location(location_id: str):
        loc = db.session.get(Location, location_id)
        if loc is None:
            return jsonify({"ok": False, "error": "Location not found."}), 404

        data = request.get_json(silent=True) or {}
        for field in ("name", "room_code", "aliases", "category", "description", "department", "open_hours", "status"):
            if field in data and data[field] is not None:
                setattr(loc, field, str(data[field]).strip())
        if "capacity" in data:
            loc.capacity = int(data["capacity"]) if data["capacity"] not in (None, "") else None
        if "is_accessible" in data:
            loc.is_accessible = bool(data["is_accessible"])
            if loc.node_id:
                node = db.session.get(NavNode, loc.node_id)
                if node:
                    node.is_accessible = loc.is_accessible

        db.session.commit()
        return jsonify({"ok": True, "location": loc.to_dict()})

    @app.delete("/api/admin/locations/<location_id>")
    @admin_required
    def api_admin_delete_location(location_id: str):
        loc = db.session.get(Location, location_id)
        if loc is None:
            return jsonify({"ok": False, "error": "Location not found."}), 404

        SavedPlace.query.filter_by(location_id=location_id).delete()
        ScheduleEntry.query.filter_by(location_id=location_id).delete()
        Notice.query.filter_by(location_id=location_id).update({"location_id": None})

        old_node_id = loc.node_id
        db.session.delete(loc)
        db.session.flush()

        # Remove dedicated room door node & attached edges if unused by other locations
        if old_node_id and old_node_id.startswith("node-loc-"):
            if Location.query.filter_by(node_id=old_node_id).first() is None:
                NavEdge.query.filter(
                    (NavEdge.from_node_id == old_node_id) | (NavEdge.to_node_id == old_node_id)
                ).delete()
                node = db.session.get(NavNode, old_node_id)
                if node:
                    db.session.delete(node)

        db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/admin/edges/<int:edge_id>/toggle")
    @admin_required
    def api_admin_toggle_edge(edge_id: int):
        edge = db.session.get(NavEdge, edge_id)
        if edge is None:
            return jsonify({"ok": False, "error": "Navigation edge not found."}), 404

        data = request.get_json(silent=True) or {}
        if "is_blocked" in data:
            edge.is_blocked = bool(data["is_blocked"])
        else:
            edge.is_blocked = not edge.is_blocked

        if "note" in data:
            edge.note = str(data["note"]).strip()[:200]

        db.session.commit()
        return jsonify({"ok": True, "edge": edge.to_dict()})

    @app.post("/api/admin/notices")
    @admin_required
    def api_admin_create_notice():
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "").strip()[:160]
        body = (data.get("body") or "").strip()
        category = (data.get("category") or "Academic").strip()[:32]
        location_id = (data.get("location_id") or "").strip() or None

        if not title or not body:
            return jsonify({"ok": False, "error": "Notice title and body are required."}), 400
        if location_id and db.session.get(Location, location_id) is None:
            return jsonify({"ok": False, "error": "Linked location not found."}), 404

        notice = Notice(
            title=title,
            body=body,
            category=category,
            location_id=location_id,
            active=bool(data.get("active", True)),
        )
        db.session.add(notice)
        db.session.commit()
        return jsonify({"ok": True, "notice": notice.to_dict()}), 201

    @app.patch("/api/admin/notices/<int:notice_id>")
    @admin_required
    def api_admin_update_notice(notice_id: int):
        notice = db.session.get(Notice, notice_id)
        if notice is None:
            return jsonify({"ok": False, "error": "Notice not found."}), 404
        data = request.get_json(silent=True) or {}
        if "title" in data:
            notice.title = str(data["title"]).strip()[:160]
        if "body" in data:
            notice.body = str(data["body"]).strip()
        if "category" in data:
            notice.category = str(data["category"]).strip()[:32]
        if "active" in data:
            notice.active = bool(data["active"])
        if "location_id" in data:
            loc_id = (data["location_id"] or "").strip() or None
            notice.location_id = loc_id
        db.session.commit()
        return jsonify({"ok": True, "notice": notice.to_dict()})

    @app.delete("/api/admin/notices/<int:notice_id>")
    @admin_required
    def api_admin_delete_notice(notice_id: int):
        notice = db.session.get(Notice, notice_id)
        if notice is None:
            return jsonify({"ok": False, "error": "Notice not found."}), 404
        db.session.delete(notice)
        db.session.commit()
        return jsonify({"ok": True})

    @app.post("/api/admin/reset-demo")
    @admin_required
    def api_admin_reset_demo():
        seed_database(force=True)
        # Re-establish admin session after re-seed
        admin = AdminUser.query.filter_by(email="admin@vit.edu").first()
        if admin:
            session["admin_id"] = admin.id
        return jsonify({"ok": True})

    return app
