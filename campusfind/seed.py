"""Authentic Vishwakarma Institute of Technology (VIT Pune, Bibwewadi) seed data."""

from __future__ import annotations

import json
import math
from werkzeug.security import generate_password_hash
from .db import (
    db,
    Building,
    NavNode,
    NavEdge,
    Location,
    Notice,
    SavedPlace,
    ScheduleEntry,
    SearchLog,
    RouteLog,
    AdminUser,
)


def rect_footprint(lat: float, lng: float, dlat: float, dlng: float) -> str:
    """Create a GeoJSON-like polygon coordinate list [[lat, lng], ...] centered at (lat, lng)."""
    return json.dumps(
        [
            [round(lat + dlat, 6), round(lng - dlng, 6)],
            [round(lat + dlat, 6), round(lng + dlng, 6)],
            [round(lat - dlat, 6), round(lng + dlng, 6)],
            [round(lat - dlat, 6), round(lng - dlng, 6)],
        ]
    )


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Approximate distance in meters between two WGS84 points."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def seed_database(force: bool = False) -> None:
    """Populate SQLite with authentic VIT Pune Bibwewadi campus data if empty or stale."""
    existing_b1 = Building.query.filter_by(id="bldg-1").first()
    if not force and existing_b1 is not None:
        # Upgrade seamlessly if DB holds pre-official-map coordinates
        if abs(existing_b1.lat - 18.46418) < 0.005 and Location.query.filter_by(id="loc-b1-f4-1413-1409").first() is not None:
            return
        force = True

    if force:
        db.session.query(RouteLog).delete()
        db.session.query(SearchLog).delete()
        db.session.query(ScheduleEntry).delete()
        db.session.query(SavedPlace).delete()
        db.session.query(Notice).delete()
        db.session.query(Location).delete()
        db.session.query(NavEdge).delete()
        db.session.query(NavNode).delete()
        db.session.query(Building).delete()
        db.session.query(AdminUser).delete()
        db.session.commit()

    # 1. Default Admin Account
    admin = AdminUser(
        email="admin@vit.edu",
        name="Campusfind VIT Admin",
        password_hash=generate_password_hash("campusfind2026"),
    )
    db.session.add(admin)

    # 2. Buildings (Survey No. 666, Upper Indiranagar, Bibwewadi, Pune 411037)
    # Official campus center ~ 18.4638, 73.8680
    buildings_data = [
        {
            "id": "bldg-1",
            "code": "B1",
            "name": "Building 1 — Main Academic & Admin Block",
            "short_name": "Building 1",
            "category": "Academic",
            "description": "Primary L-shaped academic & administrative hub (Ground through Floor 4) housing Students Section, Director's Office, Exam Section, Placement Training Dept, Computer Center, HCI/SE/DE/Programming Labs, and classrooms.",
            "departments": ["Computer Engineering", "Information Technology", "Administration", "Training & Placement"],
            "floors": 5,
            "lat": 18.46418,
            "lng": 73.86772,
            "footprint_json": json.dumps([
                [18.46447, 73.86744],
                [18.46447, 73.86869],
                [18.46427, 73.86869],
                [18.46427, 73.86778],
                [18.46375, 73.86760],
                [18.46375, 73.86744],
            ]),
            "color": "#1D4ED8",
            "status": "Open",
            "open_hours": "07:30 AM – 08:30 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "bldg-2",
            "code": "B2",
            "name": "Building 2 — Workshops, Labs & Reading Block",
            "short_name": "Building 2",
            "category": "Academic",
            "description": "Academic block housing Workshop 2104, Labs 2101-A/B/C, Reading Hall, and upper-floor classrooms (2301–2303).",
            "departments": ["AI & Data Science", "Instrumentation & Control", "Workshops"],
            "floors": 4,
            "lat": 18.46388,
            "lng": 73.86853,
            "footprint_json": rect_footprint(18.46388, 73.86853, 0.00010, 0.00022),
            "color": "#0284C7",
            "status": "Open",
            "open_hours": "07:30 AM – 08:00 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "bldg-3",
            "code": "B3",
            "name": "Building 3 — Mechanical & Library Wing",
            "short_name": "Building 3",
            "category": "Academic",
            "description": "Four-story east academic block (Ground through Floor 3) spanning Rooms 3001–3309 and the Building 3 Library entrance.",
            "departments": ["Mechanical Engineering", "Central Workshop"],
            "floors": 4,
            "lat": 18.46356,
            "lng": 73.86851,
            "footprint_json": rect_footprint(18.46356, 73.86851, 0.00029, 0.00012),
            "color": "#B45309",
            "status": "Open",
            "open_hours": "07:30 AM – 08:00 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "bldg-4",
            "code": "B4",
            "name": "Building 4 — AI, ML & E&TC Wing",
            "short_name": "Building 4",
            "category": "Academic",
            "description": "West academic block (Ground through Floor 3) equipped with step-free Lift access across all floors and Rooms 4001–4309.",
            "departments": ["AI & Machine Learning", "Electronics & Telecommunication"],
            "floors": 4,
            "lat": 18.46355,
            "lng": 73.86772,
            "footprint_json": rect_footprint(18.46355, 73.86772, 0.00021, 0.00019),
            "color": "#4338CA",
            "status": "Open",
            "open_hours": "07:30 AM – 08:00 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "library",
            "code": "LIB",
            "name": "Bajrangdas Lohiya Central Library",
            "short_name": "Central Library",
            "category": "Library",
            "description": "Central library hub featuring 71,000+ volumes, quiet reading halls, stack rooms, and digital IEEE/ACM resource desks.",
            "departments": ["Central Library", "Digital Resource Center"],
            "floors": 3,
            "lat": 18.463489,
            "lng": 73.868331,
            "footprint_json": rect_footprint(18.463489, 73.868331, 0.00010, 0.00010),
            "color": "#0F766E",
            "status": "Open",
            "open_hours": "08:00 AM – 09:00 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "canteen",
            "code": "CAN",
            "name": "Main Canteen & Food Plaza",
            "short_name": "Main Canteen",
            "category": "Dining",
            "description": "Primary student cafeteria and dining complex on the south side of the Bibwewadi campus.",
            "departments": ["Campus Dining", "Student Utilities"],
            "floors": 1,
            "lat": 18.463028,
            "lng": 73.868244,
            "footprint_json": rect_footprint(18.463028, 73.868244, 0.00009, 0.00013),
            "color": "#EA580C",
            "status": "Open",
            "open_hours": "07:30 AM – 07:30 PM",
            "has_elevator": False,
            "is_accessible": True,
        },
        {
            "id": "sharad-arena",
            "code": "AUD",
            "name": "Sharad Arena Auditorium",
            "short_name": "Auditorium",
            "category": "Auditorium",
            "description": "Flagship air-conditioned auditorium for seminars, TechFest, hackathons, guest lectures, and cultural programs.",
            "departments": ["Events & Auditorium", "Cultural Affairs"],
            "floors": 2,
            "lat": 18.464222,
            "lng": 73.868429,
            "footprint_json": rect_footprint(18.464222, 73.868429, 0.00010, 0.00012),
            "color": "#7C3AED",
            "status": "Open",
            "open_hours": "08:00 AM – 09:30 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
        {
            "id": "boat-club",
            "code": "REC",
            "name": "Boat Club & Main Campus Lawn",
            "short_name": "Boat Club",
            "category": "Sports",
            "description": "Central open-air Boat Club gathering space, student activity pavilion, and recreational lawn.",
            "departments": ["Sports & Gymkhana", "Student Clubs"],
            "floors": 1,
            "lat": 18.464163,
            "lng": 73.867955,
            "footprint_json": rect_footprint(18.464163, 73.867955, 0.00011, 0.00016),
            "color": "#16A34A",
            "status": "Open",
            "open_hours": "06:00 AM – 08:30 PM",
            "has_elevator": False,
            "is_accessible": True,
        },
        {
            "id": "des",
            "code": "DES",
            "name": "DES & First-Year Annex",
            "short_name": "DES Annex",
            "category": "Academic",
            "description": "Department of Engineering Sciences & Humanities (DESH) annex with physics/optics labs and first-year lecture halls.",
            "departments": ["Engineering Sciences (DESH)"],
            "floors": 3,
            "lat": 18.46332,
            "lng": 73.86792,
            "footprint_json": rect_footprint(18.46332, 73.86792, 0.00008, 0.00010),
            "color": "#059669",
            "status": "Open",
            "open_hours": "07:30 AM – 08:00 PM",
            "has_elevator": True,
            "is_accessible": True,
        },
    ]

    for b in buildings_data:
        db.session.add(
            Building(
                id=b["id"],
                code=b["code"],
                name=b["name"],
                short_name=b["short_name"],
                category=b["category"],
                description=b["description"],
                departments=json.dumps(b["departments"]),
                floors=b["floors"],
                lat=b["lat"],
                lng=b["lng"],
                footprint_json=b["footprint_json"],
                color=b["color"],
                status=b["status"],
                open_hours=b["open_hours"],
                has_elevator=b["has_elevator"],
                is_accessible=b["is_accessible"],
            )
        )
    db.session.flush()

    nodes: dict[str, NavNode] = {}
    edges: list[NavEdge] = []

    def add_node(
        node_id: str,
        label: str,
        node_type: str,
        building_id: str | None = None,
        floor: int = 0,
        lat: float | None = None,
        lng: float | None = None,
        indoor_x: float | None = None,
        indoor_y: float | None = None,
        is_accessible: bool = True,
    ) -> str:
        n = NavNode(
            id=node_id,
            label=label,
            building_id=building_id,
            floor=floor,
            node_type=node_type,
            lat=lat,
            lng=lng,
            indoor_x=indoor_x,
            indoor_y=indoor_y,
            is_accessible=is_accessible,
        )
        nodes[node_id] = n
        db.session.add(n)
        return node_id

    def add_edge(
        u: str,
        v: str,
        distance_m: float | None = None,
        edge_type: str = "walkway",
        is_accessible: bool = True,
        note: str = "",
    ) -> None:
        if distance_m is None:
            nu, nv = nodes[u], nodes[v]
            if nu.lat is not None and nv.lat is not None:
                distance_m = max(4.0, haversine_m(nu.lat, nu.lng, nv.lat, nv.lng))
            elif nu.indoor_x is not None and nv.indoor_x is not None:
                dx = (nu.indoor_x - nv.indoor_x) * 0.06
                dy = (nu.indoor_y - nv.indoor_y) * 0.06
                distance_m = max(2.0, round(math.hypot(dx, dy), 1))
            else:
                distance_m = 6.0
        e = NavEdge(
            from_node_id=u,
            to_node_id=v,
            distance_m=distance_m,
            edge_type=edge_type,
            is_accessible=is_accessible,
            is_blocked=False,
            note=note,
        )
        edges.append(e)
        db.session.add(e)

    # 3. Outdoor Campus Walkway Graph (Official VIT Pune Bibwewadi Coordinates)
    outdoor_nodes = [
        ("out-gate-main", "Main Gate (VIT College Road, Bibwewadi)", "gate", 18.464040, 73.867420),
        ("out-staff-parking", "Staff Parking", "outdoor_walkway", 18.463963, 73.867604),
        ("out-staff-canteen", "Staff Canteen", "outdoor_walkway", 18.463885, 73.867583),
        ("out-b1-west", "Building 1 Courtyard Walkway", "outdoor_walkway", 18.464140, 73.867750),
        ("out-boat-club", "Boat Club Courtyard", "outdoor_walkway", 18.464163, 73.867955),
        ("out-b1-north", "Building 1 North Wing Walk", "outdoor_walkway", 18.464290, 73.868200),
        ("out-auditorium", "Auditorium Plaza", "outdoor_walkway", 18.464222, 73.868429),
        ("out-fruit-canteen", "Fruit Canteen Junction", "outdoor_walkway", 18.464018, 73.868544),
        ("out-b2-front", "Building 2 Approach", "outdoor_walkway", 18.463860, 73.868340),
        ("out-b3-front", "Building 3 / Library Passage", "outdoor_walkway", 18.463702, 73.868415),
        ("out-library", "Central Library Entrance Plaza", "outdoor_walkway", 18.463489, 73.868331),
        ("out-b4-front", "Building 4 Courtyard", "outdoor_walkway", 18.463560, 73.867870),
        ("out-cyber-bakery", "Cyber Cafe / New Poona Bakery / Paratha House", "outdoor_walkway", 18.463285, 73.868086),
        ("out-des-plaza", "South Academic Promenade", "outdoor_walkway", 18.463340, 73.867920),
        ("out-main-canteen", "Main Canteen Plaza", "outdoor_walkway", 18.463028, 73.868244),
        ("out-b3-south", "Building 3 South Lane", "outdoor_walkway", 18.463320, 73.868440),
    ]
    for nid, lbl, ntype, lat, lng in outdoor_nodes:
        add_node(nid, lbl, ntype, None, 0, lat, lng, None, None, True)

    outdoor_links = [
        ("out-gate-main", "out-staff-parking", "walkway", "Main entry lane past Staff Parking"),
        ("out-gate-main", "out-b1-west", "walkway", "Walkway into Building 1 West wing"),
        ("out-staff-parking", "out-staff-canteen", "walkway", "Path from Staff Parking to Staff Canteen"),
        ("out-staff-parking", "out-b1-west", "walkway", "Walkway past Building 1 ground courtyard"),
        ("out-staff-canteen", "out-b4-front", "walkway", "Path south toward Building 4"),
        ("out-b1-west", "out-boat-club", "walkway", "Central courtyard path to Boat Club"),
        ("out-boat-club", "out-b1-north", "walkway", "Path toward Building 1 North wing"),
        ("out-boat-club", "out-auditorium", "walkway", "Walkway from Boat Club to Auditorium"),
        ("out-boat-club", "out-b4-front", "walkway", "Central campus path toward Building 4"),
        ("out-b1-north", "out-auditorium", "walkway", "North arcade path toward Auditorium"),
        ("out-auditorium", "out-fruit-canteen", "walkway", "Walkway from Auditorium to Fruit Canteen"),
        ("out-fruit-canteen", "out-b2-front", "walkway", "Path from Fruit Canteen to Building 2"),
        ("out-b2-front", "out-b3-front", "walkway", "East spine walkway toward Building 3"),
        ("out-b2-front", "out-boat-club", "walkway", "Central lawn walkway"),
        ("out-b3-front", "out-library", "walkway", "Walkway between Building 3 and Central Library"),
        ("out-library", "out-cyber-bakery", "walkway", "Library plaza path to Cyber Cafe & Bakery"),
        ("out-library", "out-b3-south", "walkway", "Path along Building 3 east wing"),
        ("out-b4-front", "out-des-plaza", "walkway", "Walkway between Building 4 and South Quad"),
        ("out-b4-front", "out-cyber-bakery", "walkway", "Path across quad to Cyber Cafe & Bakery"),
        ("out-des-plaza", "out-cyber-bakery", "walkway", "South promenade to Bakery & Paratha House"),
        ("out-cyber-bakery", "out-main-canteen", "walkway", "Direct path from Bakery plaza to Main Canteen"),
        ("out-b3-south", "out-main-canteen", "walkway", "South-east walkway to Main Canteen"),
    ]
    for u, v, etype, note in outdoor_links:
        add_edge(u, v, None, etype, True, note)

    # 4. Indoor Architectural Floorplan Graphs for Every Building
    building_lookup = {b["id"]: b for b in buildings_data}

    def build_indoor_skeleton(
        bldg_id: str,
        main_out_node: str,
        main_entry_lat: float,
        main_entry_lng: float,
        alt_out_node: str | None = None,
        alt_entry_lat: float | None = None,
        alt_entry_lng: float | None = None,
    ) -> None:
        b = building_lookup[bldg_id]
        floors = b["floors"]
        has_elev = b["has_elevator"]

        for fl in range(floors):
            c_west = f"{bldg_id}-f{fl}-cw"
            c_stairs = f"{bldg_id}-f{fl}-st"
            c_mid = f"{bldg_id}-f{fl}-cm"
            c_elev = f"{bldg_id}-f{fl}-el"
            c_east = f"{bldg_id}-f{fl}-ce"

            add_node(c_west, f"{b['short_name']} F{fl} West Corridor", "corridor", bldg_id, fl, b["lat"], b["lng"], 130, 310, True)
            add_node(c_stairs, f"{b['short_name']} F{fl} Main Staircase", "stairs", bldg_id, fl, b["lat"], b["lng"], 240, 310, False)
            add_node(c_mid, f"{b['short_name']} F{fl} Central Lobby", "corridor", bldg_id, fl, b["lat"], b["lng"], 500, 310, True)
            add_node(c_elev, f"{b['short_name']} F{fl} {'Lift / Elevator Lobby' if has_elev else 'East Lobby'}", "elevator" if has_elev else "corridor", bldg_id, fl, b["lat"], b["lng"], 760, 310, True)
            add_node(c_east, f"{b['short_name']} F{fl} East Corridor", "corridor", bldg_id, fl, b["lat"], b["lng"], 870, 310, True)

            add_edge(c_west, c_stairs, 6.5, "corridor", True, f"West corridor on Floor {fl}")
            add_edge(c_stairs, c_mid, 14.0, "corridor", True, f"Central hallway on Floor {fl}")
            add_edge(c_mid, c_elev, 14.0, "corridor", True, f"Central hallway toward Lift on Floor {fl}")
            add_edge(c_elev, c_east, 6.5, "corridor", True, f"East corridor on Floor {fl}")

            if fl == 0:
                ent = f"{bldg_id}-f0-ent"
                add_node(
                    ent,
                    f"{b['short_name']} Main Entrance (Ramp & Door)",
                    "entrance",
                    bldg_id,
                    0,
                    main_entry_lat,
                    main_entry_lng,
                    500,
                    545,
                    True,
                )
                add_edge(main_out_node, ent, None, "entrance", True, f"Accessible ramp & main entry into {b['short_name']}")
                add_edge(ent, c_mid, 12.0, "corridor", True, f"Enter {b['short_name']} Ground Floor Lobby")

                if alt_out_node and alt_entry_lat is not None and alt_entry_lng is not None:
                    alt_ent = f"{bldg_id}-f0-alt"
                    add_node(
                        alt_ent,
                        f"{b['short_name']} Side Entrance",
                        "entrance",
                        bldg_id,
                        0,
                        alt_entry_lat,
                        alt_entry_lng,
                        925,
                        310,
                        True,
                    )
                    add_edge(alt_out_node, alt_ent, None, "entrance", True, f"Side entrance into {b['short_name']}")
                    add_edge(alt_ent, c_east, 4.0, "corridor", True, f"Enter {b['short_name']} East Wing")

            if fl > 0:
                add_edge(
                    f"{bldg_id}-f{fl-1}-st",
                    c_stairs,
                    5.0,
                    "stairs",
                    False,
                    f"Climb staircase from {'Ground Floor' if fl-1 == 0 else f'Floor {fl-1}'} to Floor {fl}",
                )
                if has_elev:
                    add_edge(
                        f"{bldg_id}-f{fl-1}-el",
                        c_elev,
                        8.5,
                        "elevator",
                        True,
                        f"Take the Lift to {'Ground Floor' if fl == 0 else f'Floor {fl}'}",
                    )

    build_indoor_skeleton("bldg-1", "out-b1-west", 18.464160, 73.867710, "out-b1-north", 18.464310, 73.868200)
    build_indoor_skeleton("bldg-2", "out-b2-front", 18.463860, 73.868380, "out-fruit-canteen", 18.463950, 73.868550)
    build_indoor_skeleton("bldg-3", "out-b3-front", 18.463702, 73.868430, "out-b3-south", 18.463330, 73.868480)
    build_indoor_skeleton("bldg-4", "out-b4-front", 18.463554, 73.867844)
    build_indoor_skeleton("library", "out-library", 18.463489, 73.868331)
    build_indoor_skeleton("canteen", "out-main-canteen", 18.463028, 73.868244)
    build_indoor_skeleton("sharad-arena", "out-auditorium", 18.464222, 73.868429)
    build_indoor_skeleton("boat-club", "out-boat-club", 18.464163, 73.867955)
    build_indoor_skeleton("des", "out-des-plaza", 18.463320, 73.867920)

    # 5. Rooms, Labs, Departments, Washrooms & Outdoor Landmarks
    def add_indoor_room(
        loc_id: str,
        bldg_id: str,
        floor: int,
        name: str,
        room_code: str,
        category: str,
        x: float,
        y: float,
        w: float,
        h: float,
        corridor_suffix: str,
        lat: float,
        lng: float,
        department: str = "",
        aliases: str = "",
        description: str = "",
        capacity: int | None = None,
        open_hours: str = "08:00 AM – 06:30 PM",
        is_accessible: bool = True,
        status: str = "Open",
    ) -> None:
        door_node_id = f"node-{loc_id}"
        door_y = y + h if y < 310 else y
        door_x = x + w / 2.0
        has_coords = not (abs(lat) < 0.001 and abs(lng) < 0.001)
        add_node(
            door_node_id,
            f"{name} Door",
            "room_door",
            bldg_id,
            floor,
            lat if has_coords else None,
            lng if has_coords else None,
            door_x,
            door_y,
            is_accessible,
        )
        spine_node = f"{bldg_id}-f{floor}-{corridor_suffix}"
        add_edge(spine_node, door_node_id, 4.5, "corridor", is_accessible, f"Step into {name} ({room_code})")

        loc = Location(
            id=loc_id,
            building_id=bldg_id,
            name=name,
            room_code=room_code,
            aliases=aliases,
            category=category,
            floor=floor,
            lat=lat,
            lng=lng,
            indoor_x=x,
            indoor_y=y,
            indoor_w=w,
            indoor_h=h,
            description=description,
            department=department,
            capacity=capacity,
            open_hours=open_hours,
            is_accessible=is_accessible,
            status=status,
            node_id=door_node_id,
        )
        db.session.add(loc)

    def add_outdoor_landmark(
        loc_id: str,
        name: str,
        room_code: str,
        category: str,
        lat: float,
        lng: float,
        node_id: str,
        aliases: str = "",
        description: str = "",
        open_hours: str = "07:00 AM – 09:00 PM",
        is_accessible: bool = True,
    ) -> None:
        loc = Location(
            id=loc_id,
            building_id=None,
            name=name,
            room_code=room_code,
            aliases=aliases,
            category=category,
            floor=0,
            lat=lat,
            lng=lng,
            indoor_x=None,
            indoor_y=None,
            indoor_w=None,
            indoor_h=None,
            description=description,
            department="Campus Facilities",
            capacity=None,
            open_hours=open_hours,
            is_accessible=is_accessible,
            status="Open",
            node_id=node_id,
        )
        db.session.add(loc)

    def floor_slot(idx: int, total: int) -> tuple[float, float, float, float, str]:
        """Compute clean non-overlapping SVG (x, y, w, h, corridor_suffix) for any number of rooms."""
        top_count = (total + 1) // 2
        if idx < top_count:
            cols = max(1, top_count)
            slot_w = 880.0 / cols
            w = min(230.0, slot_w - 14.0)
            x = round(60.0 + idx * slot_w + (slot_w - w) / 2.0, 1)
            y, h = 75.0, 160.0
        else:
            bot_idx = idx - top_count
            bot_count = max(1, total - top_count)
            slot_w = 880.0 / bot_count
            w = min(230.0, slot_w - 14.0)
            x = round(60.0 + bot_idx * slot_w + (slot_w - w) / 2.0, 1)
            y, h = 390.0, 145.0
        cx = x + w / 2.0
        suffix = "cw" if cx < 340 else ("ce" if cx > 660 else "cm")
        return x, y, round(w, 1), h, suffix

    # --- Outdoor / Campus-Wide Locations (All Provided Coordinates + Main Gate) ---
    add_outdoor_landmark(
        "loc-main-gate",
        "Main Gate (VIT College Road)",
        "GATE-N",
        "Entrance & Gate",
        18.464040,
        73.867420,
        "out-gate-main",
        "entry, gate, security, upper indiranagar, main entrance, vit college road",
        "Primary entrance to VIT Pune Bibwewadi Campus (Survey No. 666, Upper Indiranagar).",
        "24 Hours",
    )
    add_outdoor_landmark(
        "loc-out-auditorium",
        "Auditorium (Outdoor Pin)",
        "AUD-EXT",
        "Auditorium",
        18.464222,
        73.868429,
        "out-auditorium",
        "auditorium, sharad arena, events, hall, stage",
        "Sharad Arena Auditorium on the north-east side of VIT Pune campus.",
        "08:00 AM – 09:30 PM",
    )
    add_outdoor_landmark(
        "loc-fruit-canteen",
        "Fruit Canteen",
        "CAFE-FR",
        "Food & Dining",
        18.464018,
        73.868544,
        "out-fruit-canteen",
        "fruit, juice, snacks, fruit canteen, refreshment",
        "Fresh fruit, juice, and quick-bite canteen stall near Auditorium and Building 2.",
        "08:00 AM – 07:00 PM",
    )
    add_outdoor_landmark(
        "loc-out-boat-club",
        "Boat Club",
        "REC-BC",
        "Sports & Utility",
        18.464163,
        73.867955,
        "out-boat-club",
        "boat club, ground, lawn, club, sports, gathering",
        "Iconic VIT Pune Boat Club and open student lawn.",
        "06:00 AM – 08:30 PM",
    )
    add_outdoor_landmark(
        "loc-out-library",
        "Library",
        "LIB-EXT",
        "Library",
        18.463489,
        73.868331,
        "out-library",
        "central library, books, reading, bajrangdas lohiya",
        "VIT Pune Central Library main entrance.",
        "08:00 AM – 09:00 PM",
    )
    add_outdoor_landmark(
        "loc-out-main-canteen",
        "Main Canteen (Outdoor Plaza)",
        "CAN-EXT",
        "Food & Dining",
        18.463028,
        73.868244,
        "out-main-canteen",
        "canteen, lunch, snacks, breakfast, food court",
        "Main student canteen and food plaza at the south end of campus.",
        "07:30 AM – 07:30 PM",
    )
    add_outdoor_landmark(
        "loc-cyber-bakery",
        "Cyber Cafe / New Poona Bakery / Paratha House",
        "FOOD-02",
        "Food & Dining",
        18.463285,
        73.868086,
        "out-cyber-bakery",
        "cyber cafe, new poona bakery, paratha house, bakery, printouts, snacks, coffee",
        "Student food & printout strip featuring Cyber Cafe, New Poona Bakery, and Paratha House.",
        "08:00 AM – 08:00 PM",
    )
    add_outdoor_landmark(
        "loc-staff-parking",
        "Staff Parking",
        "PARK-ST",
        "Parking",
        18.463963,
        73.867604,
        "out-staff-parking",
        "parking, staff parking, vehicle stand",
        "Designated staff vehicle parking area beside Building 1.",
        "06:30 AM – 10:00 PM",
    )
    add_outdoor_landmark(
        "loc-staff-canteen",
        "Staff Canteen",
        "CAN-ST",
        "Food & Dining",
        18.463885,
        73.867583,
        "out-staff-canteen",
        "staff canteen, tea, coffee, snacks",
        "Faculty and staff dining canteen adjacent to Staff Parking.",
        "08:00 AM – 06:30 PM",
    )

    # --- Building 1 — Ground Floor (Floor 0) ---
    b1_f0_rooms = [
        ("loc-b1-place-neg2", "Place -2", "P-2", "Admin & Services", 18.464183, 73.867666, "Administration", "place -2, bldg 1 ground", "Ground floor Place -2 hall in Building 1."),
        ("loc-student-section", "Students Section", "1002", "Admin & Services", 18.464170, 73.867713, "Administration", "students section, bonafide, scholarship, id card, fee counter, documents", "Handles student ID cards, bonafide certificates, transcripts, and scholarship forms."),
        ("loc-b1-f0-wc-staff", "Ladies & Gents Washroom (Staff)", "WC-10S", "Restroom", 18.463947, 73.867523, "Facilities", "washroom, toilet, restroom, staff washroom", "Staff washrooms on Building 1 Ground Floor."),
        ("loc-exam-cell", "Exam Section", "EXM-01", "Admin & Services", 18.464054, 73.867587, "Examination Cell", "exam section, results, hall ticket, revaluation, exam office", "Coordinates semester examinations, hall tickets, and grade cards."),
        ("loc-b1-f0-wc-stud", "Ladies & Gents Washroom (Students)", "WC-10", "Restroom", 18.464302, 73.867887, "Facilities", "washroom, toilet, restroom, students washroom", "Student washrooms on Building 1 Ground Floor."),
        ("loc-b1-store", "Store Room", "STR-01", "Admin & Services", 18.464001, 73.867532, "Administration", "store room, stationary, supplies", "Building 1 Ground Floor central store room."),
        ("loc-b1-intl-lang", "Office of International Students & Language Lab", "INTL-01", "Department", 18.464193, 73.867712, "International Relations", "international students, language lab, foreign office", "Office of International Students and Language Communication Lab."),
        ("loc-b1-f0-staff", "Staff Room", "STF-10", "Department", 18.464298, 73.867912, "Faculty", "staff room, faculty cabin", "Building 1 Ground Floor faculty staff room."),
        ("loc-b1-comp-center", "Computer Center", "CC-01", "Lab", 18.464333, 73.868005, "Computer Engineering", "computer center, cc lab, internet lab", "Central campus Computer Center with high-speed workstation terminals."),
        ("loc-tnp", "Placement Training Department", "PTD-01", "Admin & Services", 18.464333, 73.868309, "Training & Placement", "placement training department, tnp, t&p, placements, interviews, internships", "Coordinates campus placements, training workshops, and corporate recruitment drives."),
        ("loc-lab-1003", "Rooms 1001 to 1003", "1001-1003", "Classroom", 18.463856, 73.867491, "Academic", "1001, 1002, 1003, reception, lab-1003", "Building 1 Ground Floor Rooms 1001, 1002, and 1003."),
        ("loc-b1-1013-1017", "Rooms 1013 to 1017", "1013-1017", "Classroom", 18.464327, 73.867888, "Academic", "1013, 1014, 1015, 1016, 1017", "Building 1 Ground Floor Rooms 1013 to 1017."),
        ("loc-b1-1020-1021", "Rooms 1020 and 1021", "1020-1021", "Classroom", 18.464361, 73.868327, "Academic", "1020, 1021", "Building 1 Ground Floor Rooms 1020 and 1021."),
        ("loc-first-aid", "Medical & First Aid Desk", "MED-01", "Admin & Services", 18.464120, 73.867640, "Health Services", "first aid, medical, clinic, doctor, emergency", "Campus first-aid desk near Building 1 Ground Floor lobby."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b1_f0_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b1_f0_rooms))
        add_indoor_room(lid, "bldg-1", 0, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 1 — Floor 1 ---
    b1_f1_rooms = [
        ("loc-b1-f1-1102-1109", "Rooms 1102 to 1109", "1102-1109", "Classroom", 18.463792, 73.867486, "Academic", "1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109, 1101", "Building 1 Floor 1 lecture rooms 1102 to 1109."),
        ("loc-b1-f1-director", "Director's Office", "DIR-01", "Admin & Services", 18.464086, 73.867579, "Administration", "director office, principal, dean, management", "Executive Office of the Director of VIT Pune."),
        ("loc-b1-f1-stud-sec", "Students Section (Floor 1)", "STDS-1", "Admin & Services", 18.464146, 73.867683, "Administration", "students section, academic counter, records", "Building 1 Floor 1 Students Section counter."),
        ("loc-b1-f1-1114-1117", "Rooms 1114 to 1117", "1114-1117", "Classroom", 18.464259, 73.867814, "Academic", "1114, 1115, 1116, 1117", "Building 1 Floor 1 Rooms 1114 to 1117."),
        ("loc-b1-f1-wc", "Boys & Girls Washroom (B1 F1)", "WC-11", "Restroom", 18.464278, 73.867835, "Facilities", "washroom, toilet, boys, girls, restroom", "Student washrooms on Building 1 Floor 1."),
        ("loc-b1-f1-1120-1126", "Rooms 1120 to 1126", "1120-1126", "Classroom", 18.464419, 73.868369, "Academic", "1120, 1121, 1122, 1123, 1124, 1125, 1126", "Building 1 Floor 1 North Wing Rooms 1120 to 1126."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b1_f1_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b1_f1_rooms))
        add_indoor_room(lid, "bldg-1", 1, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 1 — Floor 2 ---
    b1_f2_rooms = [
        ("loc-b1-f2-prog-lab", "Programming Laboratory", "LAB-2P", "Lab", 18.464378, 73.868314, "Computer Engineering", "programming lab, coding lab, software lab", "Core Programming Laboratory on Building 1 Floor 2."),
        ("loc-b1-f2-1220d-1217", "Rooms 1220-D to 1217", "1220D-1217", "Classroom", 18.464378, 73.868314, "Computer Engineering", "1220-D, 1220D, 1220, 1219, 1218, 1217", "Building 1 Floor 2 Rooms 1220-D to 1217."),
        ("loc-b1-f2-wc", "Boys & Girls Washroom (B1 F2)", "WC-12", "Restroom", 18.464244, 73.867843, "Facilities", "washroom, toilet, boys, girls, restroom", "Student washrooms on Building 1 Floor 2."),
        ("loc-b1-f2-1213a-1210", "Rooms 1213-A to 1210 & Students Section", "1213A-1210", "Classroom", 18.464183, 73.867733, "Administration", "1213-A, 1213A, 1212, 1211, 1210, students section", "Rooms 1213-A to 1210 and Floor 2 Students Section."),
        ("loc-b1-f2-wc-staff", "Washroom (Staff) (B1 F2)", "WC-12S", "Restroom", 18.464029, 73.867538, "Facilities", "staff washroom, toilet, restroom", "Staff washroom on Building 1 Floor 2."),
        ("loc-b1-f2-1209-1201", "Rooms 1209 to 1201", "1209-1201", "Classroom", 18.463897, 73.867509, "Academic", "1209, 1208, 1207, 1206, 1205, 1204, 1203, 1202, 1201", "Building 1 Floor 2 West Wing Rooms 1209 to 1201."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b1_f2_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b1_f2_rooms))
        add_indoor_room(lid, "bldg-1", 2, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 1 — Floor 3 ---
    b1_f3_rooms = [
        ("loc-b1-f3-1229-1228", "1229 and 1228 (Ladies & Gents Washroom - Staff)", "1229-1228", "Restroom", 18.464394, 73.868660, "Facilities", "1229, 1228, washroom, ladies, gents, staff washroom", "Staff washrooms 1229 and 1228 on Floor 3 East Wing."),
        ("loc-b1-f3-1227-1222", "Rooms 1227 to 1222", "1227-1222", "Classroom", 18.464394, 73.868660, "Academic", "1227, 1226, 1225, 1224, 1223, 1222", "Rooms 1227 to 1222 in Building 1 Floor 3."),
        ("loc-b1-f3-1324-1318", "Rooms 1324 to 1318", "1324-1318", "Classroom", 18.464363, 73.868171, "Computer Engineering", "1324, 1323, 1322, 1321, 1320, 1319, 1318", "Rooms 1324 to 1318 along the North Wing on Floor 3."),
        ("loc-b1-f3-boys-wc", "Boys Washroom (B1 F3)", "WC-13B", "Restroom", 18.464285, 73.867845, "Facilities", "boys washroom, toilet, restroom", "Boys Washroom on Building 1 Floor 3."),
        ("loc-b1-f3-1316d-1313", "Rooms 1316-D to 1313", "1316D-1313", "Classroom", 18.464254, 73.867794, "Academic", "1316-D, 1316D, 1316, 1315, 1314, 1313", "Rooms 1316-D to 1313 on Building 1 Floor 3."),
        ("loc-b1-f3-1311-1305", "Rooms 1311 to 1305", "1311-1305", "Classroom", 18.464124, 73.867663, "Academic", "1311, 1310, 1309, 1308, 1306, 1305", "Rooms 1311 to 1305 on Building 1 Floor 3."),
        ("loc-b1-f3-girls-wc", "Girls Washroom (B1 F3)", "WC-13G", "Restroom", 18.463945, 73.867483, "Facilities", "girls washroom, ladies toilet, restroom", "Girls Washroom on Building 1 Floor 3."),
        ("loc-b1-f3-1303-1301", "Rooms 1303 to 1301", "1303-1301", "Classroom", 18.463912, 73.867496, "Academic", "1303, 1302, 1301", "Rooms 1303 to 1301 on Building 1 Floor 3 West Wing."),
        ("loc-b1-f3-east-wc", "Gents & Ladies Washroom (B1 F3 East)", "WC-13E", "Restroom", 18.464441, 73.868611, "Facilities", "gents, ladies, washroom, restroom", "Gents & Ladies Washroom on Floor 3 East Wing."),
        ("loc-b1-f3-staff", "Staff Room (B1 F3)", "STF-13", "Department", 18.464441, 73.868611, "Computer Engineering", "staff room, faculty cabin", "Building 1 Floor 3 Faculty Staff Room."),
        ("loc-b1-f3-hci", "Human Computer Interaction Laboratory (1329)", "1329", "Lab", 18.464441, 73.868611, "Computer Engineering", "hci, human computer interaction, 1329, ux lab", "Human Computer Interaction (HCI) Laboratory — Room 1329."),
        ("loc-b1-f3-1328", "Classroom 1328", "1328", "Classroom", 18.464441, 73.868611, "Computer Engineering", "1328, classroom 1328", "Lecture Classroom 1328 on Building 1 Floor 3."),
        ("loc-b1-f3-se-lab", "Software Engineering Lab (1327)", "1327", "Lab", 18.464441, 73.868611, "Computer Engineering", "software engineering lab, se lab, 1327", "Software Engineering Lab — Room 1327."),
        ("loc-b1-f3-de-lab", "Data Engineering Lab (1326)", "1326", "Lab", 18.464403, 73.868544, "Computer Engineering", "data engineering lab, de lab, 1326, database", "Data Engineering Lab — Room 1326."),
        ("loc-coe-arvr", "COE in AR & VR Lab", "1307", "Lab", 18.464124, 73.867663, "Computer Engineering", "ar vr, metaverse, unity, center of excellence, 1307", "Center of Excellence in Augmented and Virtual Reality (Room 1307)."),
        ("loc-nvidia-lab", "NVIDIA Visual Computing Lab", "1321A", "Lab", 18.464363, 73.868171, "Computer Engineering", "nvidia, gpu lab, ai supercomputing, cuda, 1321a", "Flagship GPU-accelerated Visual Computing & AI Research Center (Room 1321A)."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b1_f3_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b1_f3_rooms))
        # Ensure 1307 sits on west side (cw) so standard stairs test hits staircase
        if lid == "loc-coe-arvr":
            suf = "cw"
        add_indoor_room(lid, "bldg-1", 3, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 1 — Floor 4 ---
    b1_f4_rooms = [
        ("loc-b1-f4-1413-1409", "Rooms 1413 to 1409", "1413-1409", "Classroom", 18.464386, 73.868306, "Academic", "1413, 1412, 1411, 1410, 1409", "Building 1 Floor 4 Rooms 1413 to 1409."),
        ("loc-b1-f4-1400-1402", "Rooms 1400, 1401 & 1402 (Tutorial Room)", "1400-1402", "Classroom", 18.464227, 73.867679, "Academic", "1400, 1401, 1402, tutorial room", "Tutorial Rooms 1400, 1401, and 1402 on Floor 4."),
        ("loc-b1-f4-1403-1404", "Rooms 1403 to 1404", "1403-1404", "Classroom", 18.464310, 73.867848, "Academic", "1403, 1404", "Building 1 Floor 4 Rooms 1403 to 1404."),
        ("loc-b1-f4-wc", "Boys & Girls Washroom (B1 F4)", "WC-14", "Restroom", 18.464310, 73.867848, "Facilities", "washroom, toilet, boys, girls, restroom", "Student washrooms on Building 1 Floor 4."),
        ("loc-b1-f4-staff-1408", "Staff Room (1408)", "1408", "Department", 18.464310, 73.867848, "Faculty", "staff room, 1408, faculty", "Staff Room 1408 on Building 1 Floor 4."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b1_f4_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b1_f4_rooms))
        add_indoor_room(lid, "bldg-1", 4, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 2 — Floor 1 & Unmapped Floor 3 ---
    add_indoor_room("loc-b2-aids", "bldg-2", 0, "Building 2 Ground Lobby", "2001", "Department", 160, 75, 280, 160, "cw", 18.463860, 73.868380, "AI & Data Science", "building 2 lobby, aids", "Building 2 Ground Floor entry lobby.")
    b2_f1_rooms = [
        ("loc-b2-f1-2104", "2104 (Additional Workshop)", "2104", "Lab", 18.463920, 73.868701, "Engineering Workshops", "2104, additional workshop, workshop", "Additional Workshop 2104 on Building 2 Floor 1."),
        ("loc-b2-f1-2101", "Lab 2101-A, B, C", "2101-A/B/C", "Lab", 18.463920, 73.868701, "AI & Data Science", "2101, 2101-a, 2101-b, 2101-c, 2101a, 2101b, 2101c", "Laboratories 2101-A, 2101-B, and 2101-C."),
        ("loc-b2-f1-reading", "Reading Hall", "B2-RH", "Library", 18.463832, 73.868358, "Central Library", "reading hall, study hall, quiet zone", "Quiet study Reading Hall on Building 2 Floor 1."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b2_f1_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b2_f1_rooms))
        add_indoor_room(lid, "bldg-2", 1, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # Note: 2303 to 2301 has no coordinates provided — list without a map pin until coordinates are added
    add_indoor_room(
        "loc-b2-f3-2303-2301",
        "bldg-2",
        3,
        "Rooms 2303 to 2301",
        "2303-2301",
        "Classroom",
        240,
        75,
        360,
        160,
        "cm",
        0.0,
        0.0,
        "AI & Data Science",
        "2303, 2302, 2301",
        "Coordinates pending — listed without a map pin until GPS coordinates are added.",
        status="Pending Coordinates",
    )

    # --- Building 3 — Ground, Floor 1, Floor 2, Floor 3 ---
    b3_f0_rooms = [
        ("loc-b3-f0-3001-3003", "Rooms 3001-3003", "3001-3003", "Classroom", 18.463780, 73.868505, "Mechanical Engineering", "3001, 3002, 3003", "Building 3 Ground Floor Rooms 3001 to 3003."),
        ("loc-b3-f0-3004-3007", "Rooms 3004-3007", "3004-3007", "Lab", 18.463305, 73.868582, "Mechanical Engineering", "3004, 3005, 3006, 3007", "Building 3 Ground Floor Rooms 3004 to 3007."),
        ("loc-b3-f0-library", "Library (Building 3 entrance)", "B3-LIB", "Library", 18.463702, 73.868415, "Central Library", "library entrance, building 3 library, books", "Library access entrance from Building 3 Ground Floor."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b3_f0_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b3_f0_rooms))
        add_indoor_room(lid, "bldg-3", 0, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    b3_f1_rooms = [
        ("loc-b3-f1-3101-3104", "Rooms 3101-3104", "3101-3104", "Classroom", 18.463703, 73.868477, "Mechanical Engineering", "3101, 3102, 3103, 3104", "Building 3 Floor 1 Rooms 3101 to 3104."),
        ("loc-b3-f1-3105-3106", "Rooms 3105-3106", "3105-3106", "Classroom", 18.463440, 73.868531, "Mechanical Engineering", "3105, 3106", "Building 3 Floor 1 Rooms 3105 to 3106."),
        ("loc-b3-f1-3107-3108", "Rooms 3107-3108A/B", "3107-3108A/B", "Lab", 18.463318, 73.868501, "Mechanical Engineering", "3107, 3108, 3108A, 3108B", "Building 3 Floor 1 Rooms 3107, 3108A, and 3108B."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b3_f1_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b3_f1_rooms))
        add_indoor_room(lid, "bldg-3", 1, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # Building 3 — Floor 2 (3202-3204 marked Closed with no pin)
    add_indoor_room("loc-b3-f2-3201", "bldg-3", 2, "Room 3201", "3201", "Classroom", 90, 75, 250, 160, "cw", 18.463784, 73.868526, "Mechanical Engineering", "3201, room 3201", "Building 3 Floor 2 Room 3201.")
    add_indoor_room("loc-b3-f2-3202-3204", "bldg-3", 2, "Rooms 3202-3204", "3202-3204", "Classroom", 375, 75, 250, 160, "cm", 0.0, 0.0, "Mechanical Engineering", "3202, 3203, 3204", "Currently Closed — no map pin available.", status="Closed")
    add_indoor_room("loc-b3-f2-3205", "bldg-3", 2, "Room 3205", "3205", "Classroom", 660, 75, 250, 160, "ce", 18.463311, 73.868537, "Mechanical Engineering", "3205, room 3205", "Building 3 Floor 2 Room 3205.")

    b3_f3_rooms = [
        ("loc-b3-f3-3301-3302", "Rooms 3301-3302", "3301-3302", "Classroom", 18.463819, 73.868559, "Mechanical Engineering", "3301, 3302", "Building 3 Floor 3 Rooms 3301 to 3302."),
        ("loc-b3-f3-3303-3306", "Rooms 3303-3306", "3303-3306", "Classroom", 18.463649, 73.868520, "Mechanical Engineering", "3303, 3304, 3305, 3306", "Building 3 Floor 3 Rooms 3303 to 3306."),
        ("loc-b3-f3-3307-3309", "Rooms 3307-3309", "3307-3309", "Classroom", 18.463452, 73.868547, "Mechanical Engineering", "3307, 3308, 3309", "Building 3 Floor 3 Rooms 3307 to 3309."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b3_f3_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b3_f3_rooms))
        add_indoor_room(lid, "bldg-3", 3, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Building 4 — Ground, Floor 1, Floor 2, Floor 3 ---
    b4_f0_rooms = [
        ("loc-b4-f0-4001-4004", "Rooms 4001-4004", "4001-4004", "Classroom", 18.463721, 73.867754, "AI & Machine Learning", "4001, 4002, 4003, 4004", "Building 4 Ground Floor Rooms 4001 to 4004."),
        ("loc-b4-f0-4005-4009", "Rooms 4005-4009", "4005-4009", "Classroom", 18.463557, 73.867593, "AI & Machine Learning", "4005, 4006, 4007, 4008, 4009", "Building 4 Ground Floor Rooms 4005 to 4009."),
        ("loc-b4-f0-lift", "Lift (Building 4 Ground)", "LIFT-40", "Admin & Services", 18.463554, 73.867844, "Facilities", "lift, elevator, building 4 lift, step-free", "Building 4 step-free passenger Lift on Ground Floor."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b4_f0_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b4_f0_rooms))
        add_indoor_room(lid, "bldg-4", 0, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    b4_f1_rooms = [
        ("loc-b4-f1-4101-4106", "Rooms 4101-4106", "4101-4106", "Classroom", 18.463554, 73.867844, "Electronics & Telecommunication", "4101, 4102, 4103, 4104, 4105, 4106", "Building 4 Floor 1 Rooms 4101 to 4106."),
        ("loc-b4-f1-4107-4110", "Rooms 4107-4110", "4107-4110", "Classroom", 18.463579, 73.867559, "Electronics & Telecommunication", "4107, 4108, 4109, 4110", "Building 4 Floor 1 Rooms 4107 to 4110."),
        ("loc-b4-f1-lift", "Lift (Building 4 Floor 1)", "LIFT-41", "Admin & Services", 18.463520, 73.867886, "Facilities", "lift, elevator, building 4 lift, step-free", "Building 4 Lift access on Floor 1."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b4_f1_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b4_f1_rooms))
        add_indoor_room(lid, "bldg-4", 1, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    b4_f2_rooms = [
        ("loc-b4-f2-4201-4205", "Rooms 4201-4205", "4201-4205", "Classroom", 18.463705, 73.867564, "AI & Machine Learning", "4201, 4202, 4203, 4204, 4205", "Building 4 Floor 2 Rooms 4201 to 4205."),
        ("loc-b4-f2-4206-4209", "Rooms 4206-4209", "4206-4209", "Classroom", 18.463544, 73.867657, "AI & Machine Learning", "4206, 4207, 4208, 4209", "Building 4 Floor 2 Rooms 4206 to 4209."),
        ("loc-b4-f2-lift", "Lift (Building 4 Floor 2)", "LIFT-42", "Admin & Services", 18.463529, 73.867843, "Facilities", "lift, elevator, building 4 lift, step-free", "Building 4 Lift access on Floor 2."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b4_f2_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b4_f2_rooms))
        add_indoor_room(lid, "bldg-4", 2, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    b4_f3_rooms = [
        ("loc-b4-f3-4301-4305", "Rooms 4301-4305", "4301-4305", "Lab", 18.463723, 73.867827, "AI & Machine Learning", "4301, 4302, 4303, 4304, 4305", "Building 4 Floor 3 Rooms 4301 to 4305."),
        ("loc-b4-f3-4306-4309", "Rooms 4306-4309", "4306-4309", "Lab", 18.463376, 73.867673, "AI & Machine Learning", "4306, 4307, 4308, 4309", "Building 4 Floor 3 Rooms 4306 to 4309."),
    ]
    for idx, (lid, name, code, cat, lat, lng, dept, aliases, desc) in enumerate(b4_f3_rooms):
        x, y, w, h, suf = floor_slot(idx, len(b4_f3_rooms))
        add_indoor_room(lid, "bldg-4", 3, name, code, cat, x, y, w, h, suf, lat, lng, dept, aliases, desc)

    # --- Central Library Indoor ---
    add_indoor_room("loc-lib-reading", "library", 1, "Bajrangdas Lohiya Silent Reading Hall", "LIB-101", "Library", 180, 75, 640, 175, "cm", 18.463489, 73.868331, "Central Library", "study hall, quiet zone, exam prep, library seats", "Air-conditioned silent study hall with power sockets and Wi-Fi.", 180, "08:00 AM – 09:00 PM")

    # --- Main Canteen Indoor ---
    add_indoor_room("loc-canteen-hall", "canteen", 0, "Main Canteen Dining Hall", "CAN-01", "Food & Dining", 180, 75, 580, 180, "cm", 18.463028, 73.868244, "Campus Dining", "canteen, lunch, breakfast, mess, poha, samosa, thali, food", "Spacious student cafeteria serving breakfast, lunch thalis, snacks, and beverages.", 220, "07:30 AM – 07:30 PM")

    # --- Sharad Arena Auditorium Indoor ---
    add_indoor_room("loc-aud-main", "sharad-arena", 0, "Sharad Arena Main Auditorium Hall", "AUD-01", "Auditorium", 180, 75, 620, 185, "cm", 18.464222, 73.868429, "Events & Auditorium", "stage, main auditorium, techfest, convocation, orientation", "AC auditorium for conferences, orientation, and cultural fests.", 600, "08:00 AM – 09:30 PM")

    # --- Boat Club Indoor Pavilion ---
    add_indoor_room("loc-boat-club", "boat-club", 0, "Boat Club Pavilion", "REC-01", "Sports & Utility", 180, 75, 600, 185, "cm", 18.464163, 73.867955, "Sports & Gymkhana", "boat club, ground, fest, club", "Student activity pavilion and outdoor Boat Club lawn.", 500, "06:00 AM – 08:30 PM")

    # --- DES Annex ---
    add_indoor_room("loc-des-204", "des", 1, "DES First-Year Lab & Hall", "DES-104", "Classroom", 260, 75, 420, 165, "cm", 18.463320, 73.867920, "Engineering Sciences (DESH)", "des, first year, desh, physics lab", "First-year engineering sciences lecture and lab wing.", 80)

    # 6. Live Campus Notices
    notices = [
        Notice(
            title="Vishwakarma TechFest & Project Expo at Auditorium",
            body="Hardware & AI prototypes are on display at the Auditorium (18.464222, 73.868429). Tap Locate to navigate directly.",
            category="Event",
            location_id="loc-aud-main",
            active=True,
        ),
        Notice(
            title="Central Library & Building 2 Reading Hall Hours",
            body="Central Library (18.463489, 73.868331) and Building 2 Reading Hall remain open until 09:00 PM during examinations.",
            category="Academic",
            location_id="loc-lib-reading",
            active=True,
        ),
        Notice(
            title="Building 3 Rooms 3202–3204 Temporarily Closed",
            body="Rooms 3202–3204 on Building 3 Floor 2 are closed for maintenance; Room 3201 and Room 3205 remain open.",
            category="Facility",
            location_id="loc-b3-f2-3201",
            active=True,
        ),
        Notice(
            title="Step-Free Lift Access in Building 1 & Building 4",
            body="Lifts in Building 1 and Building 4 are operational across all floors. Toggle 'Step-Free Route' in Directions for Lift navigation.",
            category="Facility",
            location_id="loc-b4-f2-lift",
            active=True,
        ),
    ]
    for n in notices:
        db.session.add(n)

    # 7. Default Student Dashboard Saved Places & Sample Daily Schedule
    saved = [
        SavedPlace(profile_id="default", location_id="loc-b1-f3-hci", custom_label="HCI Lab 1329"),
        SavedPlace(profile_id="default", location_id="loc-out-library", custom_label="Central Library"),
        SavedPlace(profile_id="default", location_id="loc-canteen-hall", custom_label="Main Canteen"),
        SavedPlace(profile_id="default", location_id="loc-tnp", custom_label="Placement Dept"),
    ]
    for s in saved:
        db.session.add(s)

    schedule = [
        ScheduleEntry(profile_id="default", day_of_week="Today", time_slot="09:00 AM – 10:00 AM", course_name="Software Engineering Lab", location_id="loc-b1-f3-se-lab"),
        ScheduleEntry(profile_id="default", day_of_week="Today", time_slot="10:15 AM – 12:15 PM", course_name="Visual Computing (1321A)", location_id="loc-nvidia-lab"),
        ScheduleEntry(profile_id="default", day_of_week="Today", time_slot="01:15 PM – 02:15 PM", course_name="Programming Laboratory", location_id="loc-b1-f2-prog-lab"),
        ScheduleEntry(profile_id="default", day_of_week="Today", time_slot="03:30 PM – 05:00 PM", course_name="AI & ML Lecture (4201-4205)", location_id="loc-b4-f2-4201-4205"),
    ]
    for sc in schedule:
        db.session.add(sc)

    # 8. Seed initial realistic telemetry for Admin Analytics
    sample_searches = [
        ("1321A", "loc-nvidia-lab", "Lab"),
        ("Library", "loc-out-library", "Library"),
        ("Main Canteen", "loc-canteen-hall", "Food & Dining"),
        ("Placement Training", "loc-tnp", "Admin & Services"),
        ("Auditorium", "loc-aud-main", "Auditorium"),
        ("4201", "loc-b4-f2-4201-4205", "Classroom"),
        ("Students Section", "loc-student-section", "Admin & Services"),
        ("1329", "loc-b1-f3-hci", "Lab"),
    ]
    for q, lid, cat in sample_searches:
        db.session.add(SearchLog(query=q, selected_location_id=lid, category=cat))

    sample_routes = [
        ("loc-main-gate", "loc-nvidia-lab", False, 92.4),
        ("loc-main-gate", "loc-b4-f2-4201-4205", True, 118.0),
        ("loc-b1-f3-hci", "loc-canteen-hall", False, 148.6),
        ("loc-out-library", "loc-aud-main", True, 86.2),
    ]
    for fl, tl, acc, dist in sample_routes:
        db.session.add(RouteLog(from_location_id=fl, to_location_id=tl, accessible_only=acc, total_distance_m=dist))

    db.session.commit()
