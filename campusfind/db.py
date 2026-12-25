"""SQLAlchemy models and database helpers for Campusfind."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow() -> datetime:
    """Return timezone-naive UTC datetime for SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Building(db.Model):
    __tablename__ = "buildings"

    id = db.Column(db.String(64), primary_key=True)
    code = db.Column(db.String(16), nullable=False)
    name = db.Column(db.String(160), nullable=False)
    short_name = db.Column(db.String(64), nullable=False)
    category = db.Column(db.String(48), nullable=False, default="Academic")
    description = db.Column(db.Text, nullable=False, default="")
    departments = db.Column(db.Text, nullable=False, default="[]")
    floors = db.Column(db.Integer, nullable=False, default=4)
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    footprint_json = db.Column(db.Text, nullable=False, default="[]")
    color = db.Column(db.String(16), nullable=False, default="#1D4ED8")
    status = db.Column(db.String(32), nullable=False, default="Open")
    open_hours = db.Column(db.String(64), nullable=False, default="07:30 AM – 08:00 PM")
    has_elevator = db.Column(db.Boolean, nullable=False, default=True)
    is_accessible = db.Column(db.Boolean, nullable=False, default=True)

    locations = db.relationship("Location", backref="building", lazy=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "code": self.code,
            "name": self.name,
            "short_name": self.short_name,
            "category": self.category,
            "description": self.description,
            "departments": json.loads(self.departments or "[]"),
            "floors": self.floors,
            "lat": self.lat,
            "lng": self.lng,
            "footprint": json.loads(self.footprint_json or "[]"),
            "color": self.color,
            "status": self.status,
            "open_hours": self.open_hours,
            "has_elevator": self.has_elevator,
            "is_accessible": self.is_accessible,
        }


class NavNode(db.Model):
    __tablename__ = "nav_nodes"

    id = db.Column(db.String(80), primary_key=True)
    label = db.Column(db.String(160), nullable=False)
    building_id = db.Column(db.String(64), db.ForeignKey("buildings.id"), nullable=True)
    floor = db.Column(db.Integer, nullable=False, default=0)
    node_type = db.Column(db.String(32), nullable=False, default="corridor")
    lat = db.Column(db.Float, nullable=True)
    lng = db.Column(db.Float, nullable=True)
    indoor_x = db.Column(db.Float, nullable=True)
    indoor_y = db.Column(db.Float, nullable=True)
    is_accessible = db.Column(db.Boolean, nullable=False, default=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "building_id": self.building_id,
            "floor": self.floor,
            "node_type": self.node_type,
            "lat": self.lat,
            "lng": self.lng,
            "indoor_x": self.indoor_x,
            "indoor_y": self.indoor_y,
            "is_accessible": self.is_accessible,
        }


class NavEdge(db.Model):
    __tablename__ = "nav_edges"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    from_node_id = db.Column(db.String(80), db.ForeignKey("nav_nodes.id"), nullable=False)
    to_node_id = db.Column(db.String(80), db.ForeignKey("nav_nodes.id"), nullable=False)
    distance_m = db.Column(db.Float, nullable=False, default=10.0)
    edge_type = db.Column(db.String(32), nullable=False, default="walkway")
    is_accessible = db.Column(db.Boolean, nullable=False, default=True)
    is_blocked = db.Column(db.Boolean, nullable=False, default=False)
    note = db.Column(db.String(200), nullable=False, default="")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "from_node_id": self.from_node_id,
            "to_node_id": self.to_node_id,
            "distance_m": self.distance_m,
            "edge_type": self.edge_type,
            "is_accessible": self.is_accessible,
            "is_blocked": self.is_blocked,
            "note": self.note,
        }


class Location(db.Model):
    __tablename__ = "locations"

    id = db.Column(db.String(80), primary_key=True)
    building_id = db.Column(db.String(64), db.ForeignKey("buildings.id"), nullable=True)
    name = db.Column(db.String(160), nullable=False)
    room_code = db.Column(db.String(32), nullable=False, default="")
    aliases = db.Column(db.Text, nullable=False, default="")
    category = db.Column(db.String(48), nullable=False, default="Classroom")
    floor = db.Column(db.Integer, nullable=False, default=0)
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    indoor_x = db.Column(db.Float, nullable=True)
    indoor_y = db.Column(db.Float, nullable=True)
    indoor_w = db.Column(db.Float, nullable=True)
    indoor_h = db.Column(db.Float, nullable=True)
    description = db.Column(db.Text, nullable=False, default="")
    department = db.Column(db.String(120), nullable=False, default="")
    capacity = db.Column(db.Integer, nullable=True)
    open_hours = db.Column(db.String(64), nullable=False, default="08:00 AM – 06:00 PM")
    is_accessible = db.Column(db.Boolean, nullable=False, default=True)
    status = db.Column(db.String(32), nullable=False, default="Open")
    node_id = db.Column(db.String(80), db.ForeignKey("nav_nodes.id"), nullable=True)

    def to_dict(self) -> dict:
        bldg = self.building
        has_coords = bool(
            self.lat is not None
            and self.lng is not None
            and not (abs(self.lat) < 0.001 and abs(self.lng) < 0.001)
        )
        return {
            "id": self.id,
            "building_id": self.building_id,
            "building_name": bldg.short_name if bldg else "Outdoor Campus",
            "building_full_name": bldg.name if bldg else "VIT Pune Outdoor Campus",
            "building_status": bldg.status if bldg else "Open",
            "name": self.name,
            "room_code": self.room_code,
            "aliases": self.aliases,
            "category": self.category,
            "floor": self.floor,
            "floor_label": "Ground Floor" if self.floor == 0 else f"Floor {self.floor}",
            "lat": self.lat,
            "lng": self.lng,
            "has_coordinates": has_coords,
            "indoor_x": self.indoor_x,
            "indoor_y": self.indoor_y,
            "indoor_w": self.indoor_w,
            "indoor_h": self.indoor_h,
            "description": self.description,
            "department": self.department,
            "capacity": self.capacity,
            "open_hours": self.open_hours,
            "is_accessible": self.is_accessible,
            "status": self.status,
            "node_id": self.node_id,
        }


class Notice(db.Model):
    __tablename__ = "notices"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    title = db.Column(db.String(160), nullable=False)
    body = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(32), nullable=False, default="Academic")
    location_id = db.Column(db.String(80), db.ForeignKey("locations.id"), nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        loc = db.session.get(Location, self.location_id) if self.location_id else None
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "category": self.category,
            "location_id": self.location_id,
            "location_name": loc.name if loc else None,
            "active": self.active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class SavedPlace(db.Model):
    __tablename__ = "saved_places"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    profile_id = db.Column(db.String(64), nullable=False, default="default")
    location_id = db.Column(db.String(80), db.ForeignKey("locations.id"), nullable=False)
    custom_label = db.Column(db.String(64), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        loc = db.session.get(Location, self.location_id)
        return {
            "id": self.id,
            "profile_id": self.profile_id,
            "location_id": self.location_id,
            "custom_label": self.custom_label,
            "location": loc.to_dict() if loc else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ScheduleEntry(db.Model):
    __tablename__ = "schedule_entries"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    profile_id = db.Column(db.String(64), nullable=False, default="default")
    day_of_week = db.Column(db.String(16), nullable=False, default="Today")
    time_slot = db.Column(db.String(32), nullable=False)
    course_name = db.Column(db.String(120), nullable=False)
    location_id = db.Column(db.String(80), db.ForeignKey("locations.id"), nullable=False)

    def to_dict(self) -> dict:
        loc = db.session.get(Location, self.location_id)
        return {
            "id": self.id,
            "profile_id": self.profile_id,
            "day_of_week": self.day_of_week,
            "time_slot": self.time_slot,
            "course_name": self.course_name,
            "location_id": self.location_id,
            "location": loc.to_dict() if loc else None,
        }


class SearchLog(db.Model):
    __tablename__ = "search_logs"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    query = db.Column(db.String(160), nullable=False)
    selected_location_id = db.Column(db.String(80), nullable=True)
    category = db.Column(db.String(48), nullable=False, default="All")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class RouteLog(db.Model):
    __tablename__ = "route_logs"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    from_location_id = db.Column(db.String(80), nullable=False)
    to_location_id = db.Column(db.String(80), nullable=False)
    accessible_only = db.Column(db.Boolean, nullable=False, default=False)
    total_distance_m = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AdminUser(db.Model):
    __tablename__ = "admin_users"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
