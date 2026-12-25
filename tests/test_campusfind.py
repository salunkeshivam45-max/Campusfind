"""Automated test suite for Campusfind backend, graph connectivity, routing, dashboard, and admin APIs."""

from __future__ import annotations

import pytest
from campusfind.app import _resolve_database_uri, create_app
from campusfind.db import Location, NavEdge


@pytest.fixture()
def app(tmp_path):
    db_file = tmp_path / "test_campusfind.db"
    application = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def test_home_and_health(app, client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"Campusfind" in res.data
    assert b"Vishwakarma Institute of Technology" in res.data or b"VIT Pune" in res.data

    h = client.get("/health")
    assert h.status_code == 200
    assert h.get_json()["status"] == "ok"

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert b"Sitemap:" in robots.data

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert b"<urlset" in sitemap.data

    from pathlib import Path
    import os
    default_p = Path(app.instance_path) / "campusfind.db"
    old_db_url = os.environ.get("DATABASE_URL")
    try:
        os.environ.pop("DATABASE_URL", None)
        assert _resolve_database_uri(default_p).startswith("sqlite:///")
        os.environ["DATABASE_URL"] = "postgres://user:pass@host:5432/db"
        assert _resolve_database_uri(default_p).startswith("postgresql://")
    finally:
        if old_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_db_url


def test_bootstrap_and_building_floorplans(client):
    res = client.get("/api/bootstrap")
    assert res.status_code == 200
    data = res.get_json()
    assert len(data["buildings"]) == 9
    assert len(data["locations"]) >= 40
    assert len(data["outdoor_nodes"]) >= 15
    assert len(data["outdoor_edges"]) >= 20
    assert data["admin"]["authenticated"] is False

    fp = client.get("/api/buildings/bldg-1/floorplan?floor=3")
    assert fp.status_code == 200
    fp_data = fp.get_json()
    assert fp_data["floor"] == 3
    room_codes = {r["room_code"] for r in fp_data["rooms"]}
    assert "1321A" in room_codes
    assert "1307" in room_codes


def test_all_locations_reachable_from_main_gate(app, client):
    """Verify full outdoor + indoor graph connectivity across all seeded VIT Pune locations."""
    with app.app_context():
        locs = Location.query.all()
        assert len(locs) >= 40

    for loc in locs:
        res = client.post(
            "/api/route",
            json={
                "from_location_id": "loc-main-gate",
                "to_location_id": loc.id,
                "accessible_only": False,
            },
        )
        assert res.status_code == 200, f"Failed normal route to {loc.id}: {res.get_json()}"

        if loc.is_accessible:
            res_acc = client.post(
                "/api/route",
                json={
                    "from_location_id": "loc-main-gate",
                    "to_location_id": loc.id,
                    "accessible_only": True,
                },
            )
            assert res_acc.status_code == 200, f"Failed accessible route to {loc.id}: {res_acc.get_json()}"


def test_multifloor_routing_elevator_vs_stairs(client):
    # West-wing Floor 3 room (1307 AR/VR Lab) prefers West stairs on standard mode
    normal = client.post(
        "/api/route",
        json={
            "from_location_id": "loc-main-gate",
            "to_location_id": "loc-coe-arvr",
            "accessible_only": False,
        },
    )
    assert normal.status_code == 200
    n_route = normal.get_json()["route"]
    assert n_route["summary"]["uses_stairs"] is True
    assert n_route["summary"]["uses_elevator"] is False
    assert n_route["summary"]["floors_crossed"] == 3
    assert len(n_route["outdoor_path"]) >= 2
    assert len(n_route["indoor_segments"]) >= 2

    # Step-free accessible route must avoid stairs and use elevator
    acc = client.post(
        "/api/route",
        json={
            "from_location_id": "loc-main-gate",
            "to_location_id": "loc-coe-arvr",
            "accessible_only": True,
        },
    )
    assert acc.status_code == 200
    a_route = acc.get_json()["route"]
    assert a_route["summary"]["uses_elevator"] is True
    assert a_route["summary"]["uses_stairs"] is False
    assert a_route["summary"]["floors_crossed"] == 3

    # Block Building 1 F0->F1 elevator later in admin test; verify accessible route to 1307 requires elevator!
    acc_nvidia = client.post(
        "/api/route",
        json={
            "from_location_id": "loc-main-gate",
            "to_location_id": "loc-nvidia-lab",
            "accessible_only": True,
        },
    )
    assert acc_nvidia.status_code == 200
    assert acc_nvidia.get_json()["route"]["summary"]["uses_elevator"] is True


def test_search_ranking_aliases_and_room_codes(client):
    res = client.get("/api/search?q=1321A")
    assert res.status_code == 200
    results = res.get_json()["results"]
    assert results[0]["id"] == "loc-nvidia-lab"

    res_alias = client.get("/api/search?q=bonafide")
    assert res_alias.status_code == 200
    ids = [r["id"] for r in res_alias.get_json()["results"]]
    assert "loc-student-section" in ids

    res_nearest = client.post(
        "/api/route/nearest",
        json={"category": "Restroom", "from_location_id": "loc-main-gate", "accessible_only": True},
    )
    assert res_nearest.status_code == 200
    assert res_nearest.get_json()["route"]["to"]["location"]["category"] == "Restroom"


def test_gps_locate_snapping(client):
    # On campus near official VIT Pune Bibwewadi center (18.4638, 73.8680)
    on_res = client.post("/api/locate", json={"lat": 18.4638, "lng": 73.8680})
    assert on_res.status_code == 200
    assert on_res.get_json()["on_campus"] is True

    # Far away off-campus falls back to Main Gate
    off_res = client.post("/api/locate", json={"lat": 18.5204, "lng": 73.8567})
    assert off_res.status_code == 200
    assert off_res.get_json()["on_campus"] is False
    assert off_res.get_json()["nearest_location"]["id"] == "loc-main-gate"


def test_official_vit_pune_coordinates_and_floor_navigation(client):
    data = client.get("/api/bootstrap").get_json()
    assert abs(data["campus"]["center"]["lat"] - 18.4638) < 1e-4
    assert abs(data["campus"]["center"]["lng"] - 73.8680) < 1e-4

    locs_by_name = {(l["building_id"], l["floor"], l["name"]): l for l in data["locations"]}

    # Verify exact outdoor coordinates
    assert locs_by_name[(None, 0, "Main Canteen (Outdoor Plaza)")]["lat"] == pytest.approx(18.463028)
    assert locs_by_name[(None, 0, "Main Canteen (Outdoor Plaza)")]["lng"] == pytest.approx(73.868244)
    assert locs_by_name[(None, 0, "Boat Club")]["lat"] == pytest.approx(18.464163)
    assert locs_by_name[(None, 0, "Cyber Cafe / New Poona Bakery / Paratha House")]["lat"] == pytest.approx(18.463285)

    # Verify Building 1 Floor 3 & Floor 4 exact coordinates
    hci = locs_by_name[("bldg-1", 3, "Human Computer Interaction Laboratory (1329)")]
    assert (hci["lat"], hci["lng"]) == pytest.approx((18.464441, 73.868611))
    b1_f4 = locs_by_name[("bldg-1", 4, "Rooms 1413 to 1409")]
    assert (b1_f4["lat"], b1_f4["lng"]) == pytest.approx((18.464386, 73.868306))

    # Verify Building 2 Floor 1 and unmapped Floor 3
    ws2104 = locs_by_name[("bldg-2", 1, "2104 (Additional Workshop)")]
    assert (ws2104["lat"], ws2104["lng"]) == pytest.approx((18.463920, 73.868701))
    unmapped = locs_by_name[("bldg-2", 3, "Rooms 2303 to 2301")]
    assert unmapped["has_coordinates"] is False

    # Verify Building 3 Floor 2 closed rooms
    closed_3202 = locs_by_name[("bldg-3", 2, "Rooms 3202-3204")]
    assert closed_3202["status"] == "Closed"
    assert closed_3202["has_coordinates"] is False

    # Verify Building 4 Floor 2 Lift instruction and Live GPS route
    b4_f2 = locs_by_name[("bldg-4", 2, "Rooms 4201-4205")]
    assert (b4_f2["lat"], b4_f2["lng"]) == pytest.approx((18.463705, 73.867564))

    route_res = client.post(
        "/api/route",
        json={
            "from_lat": 18.463963,
            "from_lng": 73.867604,
            "to_location_id": b4_f2["id"],
            "accessible_only": True,
        },
    )
    assert route_res.status_code == 200
    route = route_res.get_json()["route"]
    assert "Building 4" in route["summary"]["floor_instruction"]
    assert "Lift" in route["summary"]["floor_instruction"]
    assert "Floor 2" in route["summary"]["floor_instruction"]
    assert route["outdoor_path"][0]["node_type"] == "gps"
    assert (route["outdoor_path"][-1]["lat"], route["outdoor_path"][-1]["lng"]) == pytest.approx((18.463705, 73.867564))


def test_vercel_entrypoint_and_readonly_tmp_db(tmp_path):
    import os
    old_vercel = os.environ.get("VERCEL")
    try:
        os.environ["VERCEL"] = "1"
        from campusfind.app import _default_instance_path
        inst = _default_instance_path()
        assert "campusfind_instance" in str(inst)
    finally:
        if old_vercel is None:
            os.environ.pop("VERCEL", None)
        else:
            os.environ["VERCEL"] = old_vercel

    import api.index as vercel_entry
    assert vercel_entry.app is not None
    c = vercel_entry.app.test_client()
    assert c.get("/health").status_code == 200


def test_dashboard_saved_places_and_schedule_crud(client):
    dash = client.get("/api/dashboard?profile_id=student-test")
    assert dash.status_code == 200
    assert dash.get_json()["saved_places"] == []

    add_sp = client.post(
        "/api/saved-places",
        json={"profile_id": "student-test", "location_id": "loc-canteen-hall", "custom_label": "Lunch"},
    )
    assert add_sp.status_code == 201
    sp_id = add_sp.get_json()["saved_place"]["id"]

    add_sc = client.post(
        "/api/schedule",
        json={
            "profile_id": "student-test",
            "day_of_week": "Today",
            "time_slot": "04:00 PM – 05:00 PM",
            "course_name": "Computer Networks",
            "location_id": "loc-lab-1003",
        },
    )
    assert add_sc.status_code == 201
    sc_id = add_sc.get_json()["entry"]["id"]

    dash2 = client.get("/api/dashboard?profile_id=student-test").get_json()
    assert len(dash2["saved_places"]) == 1
    assert len(dash2["schedule"]) == 1

    assert client.delete(f"/api/saved-places/{sp_id}").status_code == 200
    assert client.delete(f"/api/schedule/{sc_id}").status_code == 200


def test_admin_auth_and_mutations_affect_live_routing(app, client):
    # Unauthenticated admin requests must be rejected
    assert client.get("/api/admin/overview").status_code == 401
    assert client.post("/api/admin/notices", json={"title": "x", "body": "y"}).status_code == 401

    # Invalid login rejected
    bad_login = client.post("/api/admin/login", json={"email": "admin@vit.edu", "password": "wrong"})
    assert bad_login.status_code == 401

    # Valid admin login
    good_login = client.post("/api/admin/login", json={"email": "admin@vit.edu", "password": "campusfind2026"})
    assert good_login.status_code == 200

    # Create a new indoor location and verify it is immediately searchable & routable
    created = client.post(
        "/api/admin/locations",
        json={
            "name": "Drone & UAV Innovation Lab",
            "room_code": "1219",
            "building_id": "bldg-1",
            "floor": 2,
            "category": "Lab",
            "department": "Computer Engineering",
            "aliases": "drone, uav, autonomous",
            "is_accessible": True,
        },
    )
    assert created.status_code == 201
    new_loc_id = created.get_json()["location"]["id"]

    search_new = client.get("/api/search?q=1219").get_json()
    assert search_new["results"][0]["id"] == new_loc_id

    route_new = client.post(
        "/api/route",
        json={"from_location_id": "loc-main-gate", "to_location_id": new_loc_id, "accessible_only": True},
    )
    assert route_new.status_code == 200

    # Block Building 1 F0->F1 elevator edge and verify step-free route rejects cleanly while normal stairs route works
    with app.app_context():
        elev_edge = NavEdge.query.filter_by(
            from_node_id="bldg-1-f0-el", to_node_id="bldg-1-f1-el"
        ).first()
        assert elev_edge is not None
        elev_edge_id = elev_edge.id

    toggle = client.post(
        f"/api/admin/edges/{elev_edge_id}/toggle",
        json={"is_blocked": True, "note": "Elevator servicing"},
    )
    assert toggle.status_code == 200
    assert toggle.get_json()["edge"]["is_blocked"] is True

    acc_blocked = client.post(
        "/api/route",
        json={"from_location_id": "loc-main-gate", "to_location_id": "loc-nvidia-lab", "accessible_only": True},
    )
    assert acc_blocked.status_code == 400
    assert "step-free" in acc_blocked.get_json()["error"].lower()

    normal_still_works = client.post(
        "/api/route",
        json={"from_location_id": "loc-main-gate", "to_location_id": "loc-nvidia-lab", "accessible_only": False},
    )
    assert normal_still_works.status_code == 200

    # Create & toggle notice
    n_res = client.post(
        "/api/admin/notices",
        json={"title": "Test Alert", "body": "Elevator under maintenance", "category": "Alert"},
    )
    assert n_res.status_code == 201
    n_id = n_res.get_json()["notice"]["id"]

    assert client.patch(f"/api/admin/notices/{n_id}", json={"active": False}).status_code == 200
    assert client.delete(f"/api/admin/notices/{n_id}").status_code == 200
    assert client.delete(f"/api/admin/locations/{new_loc_id}").status_code == 200

    ov = client.get("/api/admin/overview")
    assert ov.status_code == 200
    assert ov.get_json()["kpis"]["blocked_edges"] == 1
