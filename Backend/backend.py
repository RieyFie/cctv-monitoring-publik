from __future__ import annotations

import csv
import json
import os
import threading
import time
import re
import uuid
from collections import deque
from urllib.parse import urljoin, urlsplit, quote
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI,  Response, HTTPException
from fastapi.requests import Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware 
import httpx
from jinja2 import pass_context
from ultralytics import YOLO

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from psycopg2.pool import ThreadedConnectionPool
except ImportError:
    psycopg2 = None
    RealDictCursor = None
    ThreadedConnectionPool = None


# =====================================================================
# 1. KONFIGURASI, PATH, & ENVIRONMENT
# =====================================================================
BACKEND_DIR = Path(__file__).resolve().parent
BASE_DIR = BACKEND_DIR.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATABASE_DIR = BASE_DIR / "database"

for env_file in (BASE_DIR / ".env", BACKEND_DIR / ".env", DATABASE_DIR / ".env"):
    if env_file.exists():
        load_dotenv(env_file, override=False)

ARCHIVE_DIR = Path(os.getenv("ARCHIVE_DIR", str(BASE_DIR / "archive")))
ARCHIVE_IMG_DIR = ARCHIVE_DIR / "images"
ARCHIVE_CSV = ARCHIVE_DIR / "log_pejalan_kaki.csv"
ZONE_DIR = BACKEND_DIR / "zones"
_archive_lock = threading.Lock()


def _resolve_model_path(env_keys: tuple[str, ...], default_candidate: Path) -> str:
    for key in env_keys:
        val = os.getenv(key, "").strip()
        if val:
            p = Path(val)
            if p.exists():
                return str(p)
            if (BASE_DIR / val).exists():
                return str(BASE_DIR / val)
            if (BACKEND_DIR / val).exists():
                return str(BACKEND_DIR / val)
            return val
    if default_candidate.exists():
        return str(default_candidate)
    if (BASE_DIR / "best.pt").exists():
        return str(BASE_DIR / "best.pt")
    return "yolo11n.pt"

# =====================================================================

PERSON_MODEL_PATH = _resolve_model_path(
    ("PERSON_MODEL", "PERSON_MODEL_PATH"),
    FRONTEND_DIR / "best.pt",
)
VEHICLE_MODEL_PATH = _resolve_model_path(
    ("VEHICLE_MODEL_PATH", "VEHICLE_MODEL"),
    DATABASE_DIR / "ai-kendaraan" / "best.pt",
)

# Konfigurasi threshold, interval, dan opsi lainnya (dapat diatur melalui environment variables)
CONF_THRESHOLD = float(os.getenv("CONF_THRESHOLD", "0.35"))
VEHICLE_CONF_THRESHOLD = float(os.getenv("VEHICLE_CONF_THRESHOLD", "0.25"))
VEHICLE_IOU_THRESHOLD = float(os.getenv("VEHICLE_IOU_THRESHOLD", "0.45"))
DETECT_IMGSZ = int(os.getenv("DETECT_IMGSZ", "480"))
DETECT_EVERY = float(os.getenv("DETECT_EVERY", "1.0"))
VEHICLE_DETECT_EVERY = float(os.getenv("VEHICLE_DETECT_EVERY", "1.0"))
OFFLINE_AFTER = float(os.getenv("OFFLINE_AFTER", "5.0"))
SNAPSHOT_INTERVAL = float(os.getenv("SNAPSHOT_INTERVAL", "30.0"))
MIN_CROP_SIZE = int(os.getenv("MIN_CROP_SIZE", "150"))
SNAPSHOT_WIDTH = 640
SAVE_DETECTION_IMAGES = os.getenv("SAVE_DETECTION_IMAGES", "1") == "1"

# Opsional: filter orang yang sedang berkendara (dari person_detector.py)
FILTER_RIDERS = os.getenv("FILTER_RIDERS", "0") == "1"
RIDER_VEHICLE_MODEL_PATH = os.getenv("RIDER_VEHICLE_MODEL", "yolo11n.pt")
RIDER_COCO_CLASSES = [1, 2, 3, 5, 7]  # bicycle, car, motorcycle, bus, truck
IOU_RIDING = float(os.getenv("IOU_RIDING", "0.3"))

# Ambang batas alert otomatis ke tabel alerts
PERSON_ALERT_THRESHOLD = int(os.getenv("PERSON_ALERT_THRESHOLD", "5"))
VEHICLE_ALERT_THRESHOLD = int(os.getenv("VEHICLE_ALERT_THRESHOLD", "10"))
ALERT_COOLDOWN = float(os.getenv("ALERT_COOLDOWN", "60.0"))

# Konfigurasi kepadatan kendaraan dari database/ai-kendaraan/alert_service.py
TRAFFIC_WARNING_THRESHOLD = int(os.getenv("TRAFFIC_WARNING_THRESHOLD", "16"))
TRAFFIC_CRITICAL_THRESHOLD = int(os.getenv("TRAFFIC_CRITICAL_THRESHOLD", "25"))
TRAFFIC_ALERT_DURATION = float(os.getenv("TRAFFIC_ALERT_DURATION", "5"))
TRAFFIC_RESET_DURATION = float(os.getenv("TRAFFIC_RESET_DURATION", "10"))
TRAFFIC_ALERT_RETRY_INTERVAL = float(os.getenv("TRAFFIC_ALERT_RETRY_INTERVAL", "5"))

DEFAULT_CAMERAS = [
    {"id": "cam-01", "db_id": 1, "name": "CCTV 01", "location": "Soekarno Hatta-Gedebage"},
    {"id": "cam-02", "db_id": 2, "name": "CCTV 02", "location": "Pasteur-Pasopati"},
    {"id": "cam-03", "db_id": 3, "name": "CCTV 03", "location": "Pertigaan Soekarno-Asia Afrika"},
    {"id": "cam-04", "db_id": 4, "name": "CCTV 04", "location": "Tm Forest Walk"},
    {"id": "cam-05", "db_id": 5, "name": "CCTV 05", "location": "Tm Alun-alun Bandung"},
    {"id": "cam-06", "db_id": 6, "name": "CCTV 06", "location": "Tb Jl.Gd Bage Selatan - Jl.Derwati"},
]

VEHICLE_CLASSES_MAP = ["car", "bus", "van", "truck", "motorcycle", "bicycle"]
VEHICLE_LABEL_ID = {
    "car": "Mobil",
    "motorcycle": "Motor",
    "bus": "Bus",
    "truck": "Truk",
    "van": "Van",
    "bicycle": "Sepeda",
}


def camera_url(cam: dict[str, Any]) -> str:
    db_id = cam.get("db_id")
    if db_id is None:
        try:
            db_id = int(str(cam["id"]).split("-")[1])
        except (IndexError, ValueError, KeyError):
            db_id = 0
    env_url = os.getenv(f"CCTV_{db_id}", "").strip() if db_id else ""
    return env_url or str(cam.get("stream_url", "")).strip()


def format_cam_code(db_id: int) -> str:
    return f"cam-{db_id:02d}"


def parse_cam_db_id(cam_id: str) -> Optional[int]:
    if cam_id.isdigit():
        return int(cam_id)
    if cam_id.startswith("cam-"):
        tail = cam_id.split("-", 1)[1]
        if tail.isdigit():
            return int(tail)
    return None


def _clamp_confidence_01(confidence_pct: float) -> float:
    return round(max(0.0, min(1.0, float(confidence_pct) / 100.0)), 4)


# =====================================================================
# 2. DATABASE MANAGER (SESUAI database/schema.sql & database/README.md)
# =====================================================================
class DatabaseManager:
    """Mengelola koneksi PostgreSQL dan seluruh operasi 7 tabel di schema.sql."""

    def __init__(self) -> None:
        self.host = os.getenv("DB_HOST", "localhost")
        self.port = int(os.getenv("DB_PORT", "5432"))
        self.dbname = os.getenv("DB_NAME", "db_cctv_awal")
        self.user = os.getenv("DB_USER", "postgres")
        self.password = os.getenv("DB_PASSWORD", "")
        self.pool: Any = None
        self.enabled = False
        self._lock = threading.Lock()

    def connect(self) -> bool:
        if psycopg2 is None or ThreadedConnectionPool is None:
            print("[DB] psycopg2 belum terpasang. Berjalan dalam mode in-memory.")
            self.enabled = False
            return False

        try:
            self.pool = ThreadedConnectionPool(
                minconn=1,
                maxconn=10,
                host=self.host,
                port=self.port,
                dbname=self.dbname,
                user=self.user,
                password=self.password,
            )
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
            self.enabled = True
            print(f"[DB] Terhubung ke PostgreSQL ({self.dbname} @ {self.host}:{self.port}).")
            return True
        except Exception as exc:
            print(f"[DB] Gagal terhubung ke PostgreSQL: {exc}. Berjalan dalam mode in-memory.")
            self.close()
            self.enabled = False
            return False

    def close(self) -> None:
        with self._lock:
            if self.pool is not None:
                try:
                    self.pool.closeall()
                except Exception:
                    pass
                self.pool = None
            self.enabled = False

    @contextmanager
    def connection(self):
        if self.pool is None:
            raise RuntimeError("Database pool tidak tersedia")
        conn = self.pool.getconn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self.pool.putconn(conn)

    def sync_cameras(self, default_cameras: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sinkronisasi data master kamera ke tabel `cameras` dan kembalikan daftar kamera aktif."""
        if not self.enabled:
            return [
                {
                    **cam,
                    "stream_url": camera_url(cam),
                    "is_active": True,
                    "vehicle_ai_enabled": bool(camera_url(cam)),
                    "person_ai_enabled": bool(camera_url(cam)),
                }
                for cam in default_cameras
            ]

        try:
            with self.connection() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    for cam in default_cameras:
                        db_id = int(cam["db_id"])
                        url = camera_url(cam)
                        cur.execute(
                            """
                            INSERT INTO cameras (
                                id, name, location, stream_url,
                                is_active, vehicle_ai_enabled, person_ai_enabled
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (id) DO UPDATE SET
                                name = EXCLUDED.name,
                                location = EXCLUDED.location,
                                stream_url = CASE
                                    WHEN EXCLUDED.stream_url <> '' THEN EXCLUDED.stream_url
                                    ELSE cameras.stream_url
                                END,
                                vehicle_ai_enabled = CASE
                                    WHEN EXCLUDED.stream_url <> '' THEN TRUE
                                    ELSE cameras.vehicle_ai_enabled
                                END,
                                person_ai_enabled = CASE
                                    WHEN EXCLUDED.stream_url <> '' THEN TRUE
                                    ELSE cameras.person_ai_enabled
                                END;
                            """,
                            (
                                db_id,
                                cam["name"],
                                cam["location"],
                                url,
                                True,
                                bool(url),
                                bool(url),
                            ),
                        )

                    cur.execute(
                        """
                        SELECT setval(
                            pg_get_serial_sequence('cameras', 'id'),
                            COALESCE((SELECT MAX(id) FROM cameras), 1),
                            true
                        );
                        """
                    )

                    cur.execute(
                        """
                        SELECT
                            id, name, location, stream_url,
                            is_active, vehicle_ai_enabled, person_ai_enabled, created_at
                        FROM cameras
                        ORDER BY id;
                        """
                    )
                    rows = cur.fetchall()

            synced: list[dict[str, Any]] = []
            for row in rows:
                db_id = int(row["id"])
                synced.append(
                    {
                        "id": format_cam_code(db_id),
                        "db_id": db_id,
                        "name": row["name"],
                        "location": row["location"] or "",
                        "stream_url": row["stream_url"] or "",
                        "is_active": bool(row["is_active"]),
                        "vehicle_ai_enabled": bool(row["vehicle_ai_enabled"]),
                        "person_ai_enabled": bool(row["person_ai_enabled"]),
                    }
                )
            return synced
        except Exception as exc:
            print(f"[DB] Gagal sinkronisasi kamera: {exc}")
            return [
                {
                    **cam,
                    "stream_url": camera_url(cam),
                    "is_active": True,
                    "vehicle_ai_enabled": bool(camera_url(cam)),
                    "person_ai_enabled": bool(camera_url(cam)),
                }
                for cam in default_cameras
            ]

    def start_session(self, camera_db_id: int) -> Optional[str]:
        session_id = str(uuid.uuid4())
        if not self.enabled:
            return session_id
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO monitoring_sessions (id, camera_id)
                        VALUES (%s, %s);
                        """,
                        (session_id, camera_db_id),
                    )
            return session_id
        except Exception as exc:
            print(f"[DB] Gagal membuat sesi monitoring (cam {camera_db_id}): {exc}")
            return None

    def end_session(self, session_id: Optional[str]) -> None:
        if not self.enabled or not session_id:
            return
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE monitoring_sessions
                        SET ended_at = CURRENT_TIMESTAMP
                        WHERE id = %s AND ended_at IS NULL;
                        """,
                        (session_id,),
                    )
        except Exception as exc:
            print(f"[DB] Gagal mengakhiri sesi {session_id}: {exc}")

    def record_vehicle_detection(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        tracking_id: int,
        vehicle_class: str,
        confidence_pct: float,
    ) -> Optional[int]:
        if not self.enabled or not session_id:
            return None
        conf_01 = _clamp_confidence_01(confidence_pct)
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO vehicle_detections (
                            camera_id, session_id, tracking_id, vehicle_class, confidence
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (camera_id, session_id, tracking_id) DO NOTHING
                        RETURNING id;
                        """,
                        (camera_db_id, session_id, int(tracking_id), vehicle_class, conf_01),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan vehicle_detections: {exc}")
            return None

    def record_person_detection(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        tracking_id: int,
        confidence_pct: float,
    ) -> Optional[int]:
        if not self.enabled or not session_id:
            return None
        conf_01 = _clamp_confidence_01(confidence_pct)
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO person_detections (
                            camera_id, session_id, tracking_id, confidence
                        )
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (camera_id, session_id, tracking_id) DO NOTHING
                        RETURNING id;
                        """,
                        (camera_db_id, session_id, int(tracking_id), conf_01),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan person_detections: {exc}")
            return None

    def record_detection_image(
        self,
        image_path: str,
        image_type: str,
        vehicle_detection_id: Optional[int] = None,
        person_detection_id: Optional[int] = None,
    ) -> Optional[int]:
        if not self.enabled:
            return None
        if (vehicle_detection_id is None) == (person_detection_id is None):
            return None
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO detection_images (
                            vehicle_detection_id, person_detection_id, image_path, image_type
                        )
                        VALUES (%s, %s, %s, %s)
                        RETURNING id;
                        """,
                        (vehicle_detection_id, person_detection_id, image_path, image_type[:30]),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan detection_images: {exc}")
            return None

    def record_alert(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        detection_type: str,
        alert_type: str,
        severity: str,
        message: str,
        vehicle_count: Optional[int] = None,
        person_count: Optional[int] = None,
    ) -> Optional[int]:
        if not self.enabled:
            return None
        if detection_type not in ("vehicle", "person", "combined"):
            detection_type = "combined"
        if severity not in ("info", "warning", "critical"):
            severity = "info"
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO alerts (
                            camera_id, session_id, detection_type, alert_type,
                            severity, vehicle_count, person_count, message
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id;
                        """,
                        (
                            camera_db_id,
                            session_id,
                            detection_type,
                            alert_type[:50],
                            severity,
                            vehicle_count,
                            person_count,
                            message,
                        ),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan alerts: {exc}")
            return None

    def save_or_update_density_alert(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        vehicle_count: int,
        severity: str,
        message: str,
        active_alert_id: Optional[int],
    ) -> Optional[int]:
        """Upsert alert kepadatan kendaraan mengikuti alert_service.py."""
        if not self.enabled:
            return active_alert_id

        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    if active_alert_id is None and session_id:
                        cur.execute(
                            """
                            SELECT id
                            FROM alerts
                            WHERE camera_id = %s
                              AND session_id = %s
                              AND detection_type = 'vehicle'
                              AND alert_type = 'high_density'
                              AND resolved_at IS NULL
                            ORDER BY created_at DESC
                            LIMIT 1;
                            """,
                            (camera_db_id, session_id),
                        )
                        row = cur.fetchone()
                        if row:
                            active_alert_id = int(row[0])

                    if active_alert_id is not None:
                        cur.execute(
                            """
                            UPDATE alerts
                            SET vehicle_count = %s,
                                severity = %s,
                                message = %s
                            WHERE id = %s
                              AND resolved_at IS NULL
                            RETURNING id;
                            """,
                            (int(vehicle_count), severity, message, active_alert_id),
                        )
                        row = cur.fetchone()
                        return int(row[0]) if row else active_alert_id

                    cur.execute(
                        """
                        INSERT INTO alerts (
                            camera_id, session_id, detection_type, alert_type,
                            severity, vehicle_count, person_count, message
                        )
                        VALUES (
                            %s, %s, 'vehicle', 'high_density',
                            %s, %s, NULL, %s
                        )
                        RETURNING id;
                        """,
                        (camera_db_id, session_id, severity, int(vehicle_count), message),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan/update alert high_density: {exc}")
            return None

    def resolve_alerts(self, camera_db_id: int, alert_type: str) -> None:
        if not self.enabled:
            return
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE alerts
                        SET resolved_at = CURRENT_TIMESTAMP
                        WHERE camera_id = %s
                          AND alert_type = %s
                          AND resolved_at IS NULL;
                        """,
                        (camera_db_id, alert_type),
                    )
        except Exception as exc:
            print(f"[DB] Gagal resolve alerts ({alert_type}): {exc}")

    def resolve_alert_by_id(self, alert_id: int) -> bool:
        if not self.enabled:
            return False
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE alerts
                        SET resolved_at = CURRENT_TIMESTAMP
                        WHERE id = %s AND resolved_at IS NULL
                        RETURNING id;
                        """,
                        (alert_id,),
                    )
                    return cur.fetchone() is not None
        except Exception as exc:
            print(f"[DB] Gagal resolve alert #{alert_id}: {exc}")
            return False

    def record_snapshot(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        vehicle_count: int,
        person_count: int,
    ) -> Optional[int]:
        if not self.enabled or not session_id:
            return None
        try:
            with self.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO monitoring_snapshots (
                            camera_id, session_id, vehicle_count, person_count
                        )
                        VALUES (%s, %s, %s, %s)
                        RETURNING id;
                        """,
                        (camera_db_id, session_id, max(0, int(vehicle_count)), max(0, int(person_count))),
                    )
                    row = cur.fetchone()
                    return int(row[0]) if row else None
        except Exception as exc:
            print(f"[DB] Gagal simpan monitoring_snapshots: {exc}")
            return None

    def _fetchall(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        try:
            with self.connection() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, params)
                    return [dict(row) for row in cur.fetchall()]
        except Exception as exc:
            print(f"[DB] Query error: {exc}")
            return []

    def _fetchone(self, query: str, params: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        if not self.enabled:
            return None
        try:
            with self.connection() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(query, params)
                    row = cur.fetchone()
                    return dict(row) if row else None
        except Exception as exc:
            print(f"[DB] Query error: {exc}")
            return None

    def get_recent_detections_for_ui(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._fetchall(
            """
            SELECT * FROM (
                SELECT
                    'veh-' || vd.id AS id,
                    c.name AS camera,
                    vd.vehicle_class AS raw_object,
                    ROUND(COALESCE(vd.confidence, 0) * 100, 1) AS confidence,
                    1 AS quantity,
                    vd.detected_at AS ts,
                    COALESCE(
                        (SELECT '/snapshots/' || regexp_replace(di.image_path, '^.*/', '')
                         FROM detection_images di
                         WHERE di.vehicle_detection_id = vd.id
                         ORDER BY di.created_at DESC
                         LIMIT 1),
                        ''
                    ) AS image
                FROM vehicle_detections vd
                JOIN cameras c ON vd.camera_id = c.id

                UNION ALL

                SELECT
                    'per-' || pd.id AS id,
                    c.name AS camera,
                    'Orang' AS raw_object,
                    ROUND(COALESCE(pd.confidence, 0) * 100, 1) AS confidence,
                    1 AS quantity,
                    pd.detected_at AS ts,
                    COALESCE(
                        (SELECT '/snapshots/' || regexp_replace(di.image_path, '^.*/', '')
                         FROM detection_images di
                         WHERE di.person_detection_id = pd.id
                         ORDER BY di.created_at DESC
                         LIMIT 1),
                        ''
                    ) AS image
                FROM person_detections pd
                JOIN cameras c ON pd.camera_id = c.id
            ) combined
            ORDER BY ts DESC
            LIMIT %s;
            """,
            (limit,),
        )
        result = []
        for r in rows:
            ts: datetime = r["ts"]
            raw_obj = r["raw_object"]
            obj_label = VEHICLE_LABEL_ID.get(raw_obj, raw_obj)
            result.append(
                {
                    "id": r["id"],
                    "camera": r["camera"],
                    "object": obj_label,
                    "confidence": float(r["confidence"] or 0.0),
                    "quantity": int(r["quantity"] or 1),
                    "date": ts.strftime("%d %b %Y"),
                    "time": ts.strftime("%H:%M:%S"),
                    "image": str(r.get("image") or ""),
                }
            )
        return result

    def get_recent_activities_for_ui(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._fetchall(
            """
            SELECT * FROM (
                SELECT
                    vd.detected_at AS ts,
                    c.name AS camera,
                    vd.vehicle_class AS raw_object,
                    'Terdeteksi' AS status,
                    NULL::text AS custom_event
                FROM vehicle_detections vd
                JOIN cameras c ON vd.camera_id = c.id

                UNION ALL

                SELECT
                    pd.detected_at AS ts,
                    c.name AS camera,
                    'Orang' AS raw_object,
                    'Terdeteksi' AS status,
                    NULL::text AS custom_event
                FROM person_detections pd
                JOIN cameras c ON pd.camera_id = c.id

                UNION ALL

                SELECT
                    a.created_at AS ts,
                    c.name AS camera,
                    '-' AS raw_object,
                    CASE
                        WHEN a.severity IN ('warning', 'critical') THEN 'Perhatian'
                        ELSE 'Terdeteksi'
                    END AS status,
                    a.message AS custom_event
                FROM alerts a
                JOIN cameras c ON a.camera_id = c.id
            ) logs
            ORDER BY ts DESC
            LIMIT %s;
            """,
            (limit,),
        )
        result = []
        for r in rows:
            ts: datetime = r["ts"]
            raw_obj = r["raw_object"]
            obj_label = VEHICLE_LABEL_ID.get(raw_obj, raw_obj)
            event_text = r["custom_event"] or f"{obj_label} terdeteksi"
            result.append(
                {
                    "date": ts.strftime("%d %b %Y"),
                    "time": ts.strftime("%H:%M:%S"),
                    "camera": r["camera"],
                    "event": event_text,
                    "object": obj_label,
                    "status": r["status"],
                }
            )
        return result

    def get_cameras(self) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                id, name, location, stream_url,
                is_active, vehicle_ai_enabled, person_ai_enabled, created_at
            FROM cameras
            ORDER BY id;
            """
        )

    def get_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                ms.id AS session_id,
                ms.camera_id,
                c.name AS nama_kamera,
                ms.started_at,
                ms.ended_at
            FROM monitoring_sessions ms
            JOIN cameras c ON ms.camera_id = c.id
            ORDER BY ms.started_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_vehicle_detections(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                vd.id,
                vd.camera_id,
                c.name AS nama_kamera,
                vd.session_id,
                vd.tracking_id,
                vd.vehicle_class,
                vd.confidence,
                vd.detected_at
            FROM vehicle_detections vd
            JOIN cameras c ON vd.camera_id = c.id
            ORDER BY vd.detected_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_person_detections(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                pd.id,
                pd.camera_id,
                c.name AS nama_kamera,
                pd.session_id,
                pd.tracking_id,
                pd.confidence,
                pd.detected_at
            FROM person_detections pd
            JOIN cameras c ON pd.camera_id = c.id
            ORDER BY pd.detected_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_detection_images(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                di.id,
                di.vehicle_detection_id,
                di.person_detection_id,
                di.image_path,
                di.image_type,
                vd.vehicle_class,
                pd.tracking_id AS person_tracking_id,
                di.created_at
            FROM detection_images di
            LEFT JOIN vehicle_detections vd ON di.vehicle_detection_id = vd.id
            LEFT JOIN person_detections pd ON di.person_detection_id = pd.id
            ORDER BY di.created_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_alerts(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                a.id,
                a.camera_id,
                c.name AS nama_kamera,
                a.session_id,
                a.detection_type,
                a.alert_type,
                a.severity,
                a.vehicle_count,
                a.person_count,
                a.message,
                a.created_at,
                a.resolved_at
            FROM alerts a
            JOIN cameras c ON a.camera_id = c.id
            ORDER BY a.created_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_alerts_total(self) -> int:
        """Mengembalikan jumlah seluruh alert, sesuai kontrak alerts.py."""
        if not self.enabled:
            return 0
        row = self._fetchone("SELECT COUNT(*) AS total FROM alerts;")
        return int((row or {}).get("total", 0))

    def get_snapshots(self, limit: int = 100) -> list[dict[str, Any]]:
        return self._fetchall(
            """
            SELECT
                s.id,
                s.camera_id,
                c.name AS nama_kamera,
                s.session_id,
                s.vehicle_count,
                s.person_count,
                s.recorded_at
            FROM monitoring_snapshots s
            JOIN cameras c ON s.camera_id = c.id
            ORDER BY s.recorded_at DESC
            LIMIT %s;
            """,
            (limit,),
        )

    def get_dashboard_summary(self) -> dict[str, Any]:
        """Menjalankan seluruh query rekapitulasi Section 7 & 8 pada database/README.md."""
        if not self.enabled:
            return {"db_enabled": False}

        active_cams = self._fetchone(
            "SELECT COUNT(*) AS total_kamera_aktif FROM cameras WHERE is_active = TRUE;"
        )
        total_sessions = self._fetchone("SELECT COUNT(*) AS total_sesi FROM monitoring_sessions;")
        vehicle_by_class = self._fetchall(
            """
            SELECT vehicle_class, COUNT(*) AS total_deteksi
            FROM vehicle_detections
            GROUP BY vehicle_class
            ORDER BY total_deteksi DESC;
            """
        )
        per_camera = self._fetchall(
            """
            SELECT
                c.id,
                c.name AS nama_kamera,
                (SELECT COUNT(*) FROM vehicle_detections vd WHERE vd.camera_id = c.id) AS total_kendaraan,
                (SELECT COUNT(*) FROM person_detections pd WHERE pd.camera_id = c.id) AS total_manusia
            FROM cameras c
            ORDER BY c.id;
            """
        )
        alerts_by_severity = self._fetchall(
            "SELECT severity, COUNT(*) AS total_alert FROM alerts GROUP BY severity;"
        )
        active_alerts = self._fetchone(
            "SELECT COUNT(*) AS total_alert_aktif FROM alerts WHERE resolved_at IS NULL;"
        )
        avg_vehicle_conf = self._fetchone(
            "SELECT COALESCE(AVG(confidence), 0) AS rata_rata_confidence FROM vehicle_detections;"
        )
        avg_person_conf = self._fetchone(
            "SELECT COALESCE(AVG(confidence), 0) AS rata_rata_confidence FROM person_detections;"
        )
        daily_counts = self._fetchall(
            """
            SELECT DATE(detected_at) AS tanggal, 'Kendaraan' AS jenis_deteksi, COUNT(*) AS total_deteksi
            FROM vehicle_detections
            GROUP BY DATE(detected_at)
            UNION ALL
            SELECT DATE(detected_at) AS tanggal, 'Manusia' AS jenis_deteksi, COUNT(*) AS total_deteksi
            FROM person_detections
            GROUP BY DATE(detected_at)
            ORDER BY tanggal DESC;
            """
        )
        snapshot_totals = self._fetchone(
            """
            SELECT
                COALESCE(SUM(vehicle_count), 0) AS total_kendaraan_snapshot,
                COALESCE(SUM(person_count), 0) AS total_manusia_snapshot
            FROM monitoring_snapshots;
            """
        )

        return {
            "db_enabled": True,
            "total_kamera_aktif": int((active_cams or {}).get("total_kamera_aktif", 0)),
            "total_sesi_monitoring": int((total_sessions or {}).get("total_sesi", 0)),
            "deteksi_kendaraan_per_kelas": vehicle_by_class,
            "deteksi_per_kamera": per_camera,
            "alert_per_severity": alerts_by_severity,
            "total_alert_aktif": int((active_alerts or {}).get("total_alert_aktif", 0)),
            "rata_rata_confidence_kendaraan": float((avg_vehicle_conf or {}).get("rata_rata_confidence", 0.0)),
            "rata_rata_confidence_manusia": float((avg_person_conf or {}).get("rata_rata_confidence", 0.0)),
            "deteksi_per_tanggal": daily_counts,
            "total_snapshot": snapshot_totals or {"total_kendaraan_snapshot": 0, "total_manusia_snapshot": 0},
        }

    def get_historical_detection_totals(self) -> dict[str, int]:
        """Mengembalikan total seluruh deteksi, bukan jumlah objek live."""
        if not self.enabled:
            return {"people": 0, "motorcycles": 0, "cars": 0}

        people = self._fetchone(
            "SELECT COUNT(*) AS total FROM person_detections;"
        )
        vehicle_rows = self._fetchall(
            """
            SELECT LOWER(vehicle_class) AS vehicle_class, COUNT(*) AS total
            FROM vehicle_detections
            GROUP BY LOWER(vehicle_class);
            """
        )

        motorcycles = 0
        cars = 0
        for row in vehicle_rows or []:
            vehicle_class = str(row.get("vehicle_class", "")).lower()
            total = int(row.get("total", 0))
            if vehicle_class in ("motorcycle", "bicycle"):
                motorcycles += total
            else:
                cars += total

        return {
            "people": int((people or {}).get("total", 0)),
            "motorcycles": motorcycles,
            "cars": cars,
        }

    def get_daily_detection_totals(self) -> dict[str, int]:
        """Mengembalikan jumlah deteksi pada hari berjalan dari tabel transaksi."""
        if not self.enabled:
            return {"people": 0, "motorcycles": 0, "cars": 0}

        people = self._fetchone(
            "SELECT COUNT(*) AS total FROM person_detections WHERE detected_at::date = CURRENT_DATE;"
        )
        vehicle_rows = self._fetchall(
            """
            SELECT LOWER(vehicle_class) AS vehicle_class, COUNT(*) AS total
            FROM vehicle_detections
            WHERE detected_at::date = CURRENT_DATE
            GROUP BY LOWER(vehicle_class);
            """
        )

        motorcycles = 0
        cars = 0
        for row in vehicle_rows or []:
            vehicle_class = str(row.get("vehicle_class", "")).lower()
            total = int(row.get("total", 0))
            if vehicle_class in ("motorcycle", "bicycle"):
                motorcycles += total
            else:
                cars += total

        return {
            "people": int((people or {}).get("total", 0)),
            "motorcycles": motorcycles,
            "cars": cars,
        }

    def get_vehicle_detection_id(
        self,
        camera_db_id: int,
        session_id: Optional[str],
        tracking_id: int,
    ) -> Optional[int]:
        """Mengambil ID vehicle_detections untuk satu tracking pada session kamera."""
        if not self.enabled or not session_id:
            return None
        row = self._fetchone(
            """
            SELECT id
            FROM vehicle_detections
            WHERE camera_id = %s
              AND session_id = %s
              AND tracking_id = %s
            LIMIT 1;
            """,
            (camera_db_id, session_id, int(tracking_id)),
        )
        return int(row["id"]) if row and row.get("id") is not None else None


db = DatabaseManager()


# =====================================================================
# 3. PENYIMPANAN EVENT, ARSIP GAMBAR, & SINKRONISASI FRONTEND-DB
# =====================================================================
_lock = threading.Lock()
DETECTIONS: deque[dict[str, Any]] = deque(maxlen=50)
ACTIVITIES: deque[dict[str, Any]] = deque(maxlen=100)
DAILY = {"date": "", "Orang": 0, "Motor": 0, "Mobil": 0}   # total deteksi hari ini
_det_counter = 1000

CAMERAS: list[dict[str, Any]] = []
ACTIVE_SESSIONS: dict[str, Optional[str]] = {}
CAMERA_STREAMS: dict[str, "CameraStream"] = {}
PERSON_WORKERS: dict[str, "PersonWorker"] = {}
VEHICLE_WORKERS: dict[str, "VehicleWorker"] = {}
TRAFFIC_ALERT_SERVICES: dict[str, Any] = {}
VEHICLE_DETECTION_IDS: dict[tuple[str, int], int] = {}
ZONE_CONFIGS: dict[str, dict[str, Any]] = {}

_alert_cooldown_map: dict[tuple[int, str], float] = {}
_stop_event = threading.Event()


def load_zone_configs() -> dict[str, dict[str, Any]]:
    """Memuat satu zona dari backend/zones/cam-XX.json untuk masing-masing kamera."""
    ZONE_DIR.mkdir(parents=True, exist_ok=True)
    configs: dict[str, dict[str, Any]] = {}

    for camera in CAMERAS:
        camera_id = camera["id"]
        zone_path = ZONE_DIR / f"{camera_id}.json"
        if not zone_path.is_file():
            continue

        try:
            zone = json.loads(zone_path.read_text(encoding="utf-8"))
            if zone.get("enabled", True) and len(zone.get("points", [])) >= 3:
                configs[camera_id] = zone
            else:
                print(f"[ZONE] Zona {camera_id} tidak aktif atau titik kurang dari 3.")
        except Exception as exc:
            print(f"[ZONE] Gagal memuat {zone_path}: {exc}")

    print(f"[ZONE] Zona aktif dimuat: {len(configs)} kamera")
    return configs


def compute_iou(a: list[float] | tuple[float, ...], b: list[float] | tuple[float, ...]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def save_detection_images(
    camera_name: str,
    track_id: int,
    frame: Any,
    box: list[float] | tuple[float, ...],
    category: str = "person",
) -> list[tuple[str, str]]:
    """Simpan foto close-up + frame penuh dan kembalikan daftar (path, image_type) untuk DB."""
    if not SAVE_DETECTION_IMAGES or frame is None:
        return []

    ARCHIVE_IMG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_cam = camera_name.replace(" ", "_")
    x1, y1, x2, y2 = [max(0, int(v)) for v in box]
    px, py = int((x2 - x1) * 0.2), int((y2 - y1) * 0.2)
    h, w = frame.shape[:2]
    crop = frame[max(0, y1 - py):min(h, y2 + py), max(0, x1 - px):min(w, x2 + px)]

    saved_images: list[tuple[str, str]] = []
    crop_path_str = ""
    if crop.size > 0:
        ch, cw = crop.shape[:2]
        if max(ch, cw) < MIN_CROP_SIZE:
            scale = MIN_CROP_SIZE / max(ch, cw)
            crop = cv2.resize(
                crop,
                (max(1, int(cw * scale)), max(1, int(ch * scale))),
                interpolation=cv2.INTER_CUBIC,
            )
        crop_path = ARCHIVE_IMG_DIR / f"{safe_cam}_{category}_id{track_id}_{ts}_closeup.jpg"
        if cv2.imwrite(str(crop_path), crop):
            crop_path_str = str(crop_path)
            saved_images.append((crop_path_str, "closeup"))

    full_path = ARCHIVE_IMG_DIR / f"{safe_cam}_{category}_id{track_id}_{ts}_full.jpg"
    full_path_str = ""
    if cv2.imwrite(str(full_path), frame):
        full_path_str = str(full_path)
        saved_images.append((full_path_str, "full"))

    if category == "person":
        with _archive_lock:
            new_file = not ARCHIVE_CSV.exists()
            with open(ARCHIVE_CSV, "a", newline="", encoding="utf-8") as f:
                wr = csv.writer(f)
                if new_file:
                    wr.writerow(["track_id", "kamera", "waktu", "file_foto_closeup", "file_foto_full"])
                wr.writerow([track_id, camera_name, ts, crop_path_str, full_path_str])

        return saved_images

    return saved_images


def _push_ui_detection(
    camera_name: str,
    display_label: str,
    confidence_pct: float,
    ext_id: Optional[str] = None,
    image: str = "",
) -> None:
    global _det_counter
    now = datetime.now()
    t = now.strftime("%H:%M:%S")
    date_text = now.strftime("%d %b %Y")

    today_key = now.strftime("%Y-%m-%d")
    if DAILY["date"] != today_key:
        DAILY.update({"date": today_key, "Orang": 0, "Motor": 0, "Mobil": 0})
    today = {
        "people": DAILY["Orang"],
        "motorcycles": DAILY["Motor"],
        "cars": DAILY["Mobil"],
    }

    if display_label == "Orang":
        DAILY["Orang"] += 1
    elif display_label in ("Motor", "Sepeda"):
        DAILY["Motor"] += 1
    else:
        DAILY["Mobil"] += 1

    with _lock:
        _det_counter += 1
        det_id = ext_id or f"det-{_det_counter}"
        DETECTIONS.appendleft(
            {
                "id": det_id,
                "camera": camera_name,
                "object": display_label,
                "confidence": round(float(confidence_pct), 1),
                "quantity": 1,
                "date": date_text,
                "time": t,
                "image": image,
            }
        )
        ACTIVITIES.appendleft(
            {
                "date": date_text,
                "time": t,
                "camera": camera_name,
                "event": f"{display_label} terdeteksi",
                "object": display_label,
                "status": "Terdeteksi",
            }
        )


def _push_ui_activity(camera_name: str, event_text: str, obj_label: str, status: str) -> None:
    now = datetime.now()
    t = now.strftime("%H:%M:%S")
    with _lock:
        ACTIVITIES.appendleft(
            {
                "date": now.strftime("%d %b %Y"),
                "time": t,
                "camera": camera_name,
                "event": event_text,
                "object": obj_label,
                "status": status,
            }
        )


def handle_camera_status(cam_id: str, cam_db_id: int, camera_name: str, is_online: bool) -> None:
    session_id = ACTIVE_SESSIONS.get(cam_id)
    if not is_online:
        _push_ui_activity(camera_name, "Kamera offline", "-", "Perhatian")
        db.record_alert(
            camera_db_id=cam_db_id,
            session_id=session_id,
            detection_type="combined",
            alert_type="camera_offline",
            severity="warning",
            message=f"{camera_name} offline / tidak menerima frame stream",
        )
    else:
        db.resolve_alerts(cam_db_id, "camera_offline")
        _push_ui_activity(camera_name, "Kamera online", "-", "Terdeteksi")


def handle_person_detected(
    cam_id: str,
    cam_db_id: int,
    camera_name: str,
    track_id: int,
    confidence_pct: float,
    frame: Any,
    box: list[float] | tuple[float, ...],
) -> None:
    session_id = ACTIVE_SESSIONS.get(cam_id)
    person_det_id = db.record_person_detection(
        camera_db_id=cam_db_id,
        session_id=session_id,
        tracking_id=track_id,
        confidence_pct=confidence_pct,
    )

    try:
        images = save_detection_images(camera_name, track_id, frame, box, category="person")
        if person_det_id is not None:
            for img_path, _img_type in images:
                db.record_detection_image(
                    image_path=img_path,
                    image_type=_img_type,
                    person_detection_id=person_det_id,
                )
    except Exception as exc:
        print(f"[{camera_name}] Gagal simpan gambar deteksi orang: {exc}")

    ext_id = f"per-{person_det_id}" if person_det_id is not None else None
    image_url = ""
    if person_det_id is not None:
        for img_path, _img_type in images:
            image_url = f"/snapshots/{Path(img_path).name}"
            break
    _push_ui_detection(camera_name, "Orang", confidence_pct, ext_id=ext_id, image=image_url)


def handle_vehicle_detected(
    cam_id: str,
    cam_db_id: int,
    camera_name: str,
    track_id: int,
    vehicle_class: str,
    confidence_pct: float,
    frame: Any,
    box: list[float] | tuple[float, ...],
) -> None:
    session_id = ACTIVE_SESSIONS.get(cam_id)
    vehicle_det_id = db.record_vehicle_detection(
        camera_db_id=cam_db_id,
        session_id=session_id,
        tracking_id=track_id,
        vehicle_class=vehicle_class,
        confidence_pct=confidence_pct,
    )

    if vehicle_det_id is None:
        vehicle_det_id = db.get_vehicle_detection_id(
            camera_db_id=cam_db_id,
            session_id=session_id,
            tracking_id=track_id,
        )
    if vehicle_det_id is not None:
        VEHICLE_DETECTION_IDS[(cam_id, track_id)] = vehicle_det_id

    display_label = VEHICLE_LABEL_ID.get(vehicle_class, vehicle_class.capitalize())
    _push_ui_activity(
        camera_name,
        f"{display_label} terdeteksi",
        display_label,
        "Terdeteksi",
    )


def handle_vehicle_zone_stopped(
    cam_id: str,
    cam_db_id: int,
    camera_name: str,
    detection: dict[str, Any],
    frame: Any,
) -> None:
    """Capture dan alert hanya saat satu tracking kendaraan memenuhi durasi zona."""
    global _det_counter

    track_id = int(detection["tracking_id"])
    vehicle_class = str(detection["class_name"])
    display_label = VEHICLE_LABEL_ID.get(vehicle_class, vehicle_class.capitalize())
    confidence_pct = float(detection.get("confidence", 0.0))

    session_id = ACTIVE_SESSIONS.get(cam_id)
    vehicle_det_id = VEHICLE_DETECTION_IDS.get((cam_id, track_id))
    if vehicle_det_id is None:
        vehicle_det_id = db.get_vehicle_detection_id(
            camera_db_id=cam_db_id,
            session_id=session_id,
            tracking_id=track_id,
        )
    image_url = ""

    try:
        images = save_detection_images(
            camera_name,
            track_id,
            frame,
            detection["bbox"],
            category=vehicle_class,
        )
        if vehicle_det_id is not None:
            for img_path, img_type in images:
                db.record_detection_image(
                    image_path=img_path,
                    image_type=img_type,
                    vehicle_detection_id=vehicle_det_id,
                )
                if not image_url:
                    image_url = f"/snapshots/{Path(img_path).name}"
    except Exception as exc:
        print(f"[{camera_name}] Gagal capture kendaraan berhenti: {exc}")

    zone = ZONE_CONFIGS.get(cam_id, {})
    stopped_seconds = float(zone.get("stopped_seconds", 120.0))
    message = (
        f"{display_label} berhenti di zona {camera_name} "
        f"selama {int(stopped_seconds)} detik"
    )

    db.record_alert(
        camera_db_id=cam_db_id,
        session_id=session_id,
        detection_type="vehicle",
        alert_type="vehicle_stopped_zone",
        severity="warning",
        message=message,
        vehicle_count=1,
        person_count=0,
    )

    now = datetime.now()
    with _lock:
        _det_counter += 1
        DETECTIONS.appendleft(
            {
                "id": f"veh-zone-{track_id}-{_det_counter}",
                "camera": camera_name,
                "object": display_label,
                "confidence": round(confidence_pct, 1),
                "quantity": 1,
                "date": now.strftime("%d %b %Y"),
                "time": now.strftime("%H:%M:%S"),
                "image": image_url,
            }
        )
        ACTIVITIES.appendleft(
            {
                "date": now.strftime("%d %b %Y"),
                "time": now.strftime("%H:%M:%S"),
                "camera": camera_name,
                "event": message,
                "object": display_label,
                "status": "Perhatian",
            }
        )


def maybe_trigger_threshold_alert(
    cam_db_id: int,
    camera_name: str,
    session_id: Optional[str],
    vehicle_count: int,
    person_count: int,
) -> None:
    """Buat alert peringatan otomatis bila kepadatan orang/kendaraan melewati ambang batas."""
    now = time.time()

    if PERSON_ALERT_THRESHOLD > 0 and person_count >= PERSON_ALERT_THRESHOLD:
        key = (cam_db_id, "high_person_count")
        if now - _alert_cooldown_map.get(key, 0.0) >= ALERT_COOLDOWN:
            _alert_cooldown_map[key] = now
            msg = f"Kepadatan orang tinggi di {camera_name} ({person_count} orang)"
            severity = "critical" if person_count >= PERSON_ALERT_THRESHOLD * 2 else "warning"
            db.record_alert(
                camera_db_id=cam_db_id,
                session_id=session_id,
                detection_type="person",
                alert_type="high_person_count",
                severity=severity,
                vehicle_count=vehicle_count,
                person_count=person_count,
                message=msg,
            )
            _push_ui_activity(camera_name, msg, "Orang", "Perhatian")
    elif person_count < PERSON_ALERT_THRESHOLD:
        db.resolve_alerts(cam_db_id, "high_person_count")



# =====================================================================
# 4. STREAM READER TUNGGAL PER KAMERA (SHARED FRAME)
# =====================================================================
class TrafficAlertService:
    """Alert kepadatan kendaraan teradaptasi dari alert_service.py."""

    def __init__(self, camera_db_id: int, camera_name: str) -> None:
        self.camera_db_id = camera_db_id
        self.camera_name = camera_name
        self.high_density_since: Optional[float] = None
        self.low_density_since: Optional[float] = None
        self.active_alert_id: Optional[int] = None
        self.last_alert_attempt = 0.0

    def check_density(self, total: int, session_id: Optional[str]) -> None:
        now = time.time()
        if total > TRAFFIC_CRITICAL_THRESHOLD:
            severity: Optional[str] = "critical"
        elif total >= TRAFFIC_WARNING_THRESHOLD:
            severity = "warning"
        else:
            severity = None

        if severity:
            self.low_density_since = None
            if self.high_density_since is None:
                self.high_density_since = now
            if now - self.high_density_since < TRAFFIC_ALERT_DURATION:
                return
            if now - self.last_alert_attempt < TRAFFIC_ALERT_RETRY_INTERVAL:
                return

            self.last_alert_attempt = now
            self._save_or_update_alert(total, severity, session_id)
            return

        self.high_density_since = None
        if self.active_alert_id is None:
            return
        if self.low_density_since is None:
            self.low_density_since = now
        if now - self.low_density_since >= TRAFFIC_RESET_DURATION:
            self._resolve_alert()

    def _save_or_update_alert(self, total: int, severity: str, session_id: Optional[str]) -> None:
        message = (
            f"Kepadatan kendaraan kritis. Jumlah kendaraan: {total}"
            if severity == "critical"
            else f"Kepadatan kendaraan meningkat. Jumlah kendaraan: {total}"
        )
        alert_id = db.save_or_update_density_alert(
            camera_db_id=self.camera_db_id,
            session_id=session_id,
            vehicle_count=total,
            severity=severity,
            message=message,
            active_alert_id=self.active_alert_id,
        )
        if alert_id is not None:
            self.active_alert_id = int(alert_id)
            _push_ui_activity(self.camera_name, message, "Kendaraan", "Perhatian")

    def _resolve_alert(self) -> None:
        db.resolve_alerts(self.camera_db_id, "high_density")
        self.active_alert_id = None
        self.low_density_since = None


# =====================================================================
# 4. STREAM READER TUNGGAL PER KAMERA (SHARED FRAME)
# =====================================================================
class CameraStream:
    """Satu thread pembacaan VideoCapture per kamera untuk dipakai Person & Vehicle AI."""

    def __init__(
        self,
        cam_id: str,
        cam_db_id: int,
        name: str,
        url: str,
        on_status: Optional[Callable[[str, int, str, bool], None]] = None,
    ) -> None:
        self.cam_id = cam_id
        self.cam_db_id = cam_db_id
        self.name = name
        self.url = url
        self.on_status = on_status

        self._frame_lock = threading.Lock()
        self._raw_frame: Any = None
        self.last_frame_time = 0.0
        self.running = False
        self._was_online = False

    @property
    def online(self) -> bool:
        return (time.time() - self.last_frame_time) < OFFLINE_AFTER

    def get_frame(self) -> Any:
        with self._frame_lock:
            return None if self._raw_frame is None else self._raw_frame.copy()

    def start(self) -> "CameraStream":
        if self.running:
            return self
        self.running = True
        threading.Thread(target=self._reader, daemon=True, name=f"Stream-{self.cam_id}").start()
        return self

    def stop(self) -> None:
        self.running = False

    def _reader(self) -> None:
        cap = cv2.VideoCapture(self.url)
        while self.running:
            ok, frame = cap.read()
            if not ok:
                if self._was_online:
                    self._was_online = False
                    if self.on_status:
                        self.on_status(self.cam_id, self.cam_db_id, self.name, False)
                time.sleep(2.0)
                cap.release()
                cap = cv2.VideoCapture(self.url)
                continue

            with self._frame_lock:
                self._raw_frame = frame
            self.last_frame_time = time.time()
            if not self._was_online:
                self._was_online = True
                if self.on_status:
                    self.on_status(self.cam_id, self.cam_db_id, self.name, True)
            time.sleep(0.01)
        cap.release()


# =====================================================================
# 5. MODUL AI 1: PERSON WORKER (PEJALAN KAKI - frontend/person_detector.py)
# =====================================================================
class PersonWorker:
    LABEL = "Orang"

    def __init__(
        self,
        cam_id: str,
        cam_db_id: int,
        name: str,
        stream: CameraStream,
        model_path: str,
        on_detected: Callable[..., None],
    ) -> None:
        self.cam_id = cam_id
        self.cam_db_id = cam_db_id
        self.name = name
        self.stream = stream
        self.on_detected = on_detected

        self.model = YOLO(model_path)
        self.rider_vehicle_model = YOLO(RIDER_VEHICLE_MODEL_PATH) if FILTER_RIDERS else None

        self._state_lock = threading.Lock()
        self.boxes: list[tuple[list[float], int]] = []
        self.count = 0
        self.seen_ids: set[int] = set()
        self.running = False

    @property
    def online(self) -> bool:
        return self.stream.online

    def start(self) -> "PersonWorker":
        if self.running:
            return self
        self.running = True
        threading.Thread(target=self._detector, daemon=True, name=f"PersonAI-{self.cam_id}").start()
        return self

    def stop(self) -> None:
        self.running = False

    def _detector(self) -> None:
        while self.running:
            if not self.stream.online:
                with self._state_lock:
                    self.boxes = []
                    self.count = 0
                time.sleep(0.25)
                continue

            frame = self.stream.get_frame()
            if frame is None:
                time.sleep(0.2)
                continue

            try:
                res: Any = self.model.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    classes=[0],
                    conf=CONF_THRESHOLD,
                    imgsz=DETECT_IMGSZ,
                    verbose=False,
                )[0] # type: ignore

                vehicle_boxes: list[list[float]] = []
                if self.rider_vehicle_model is not None:
                    vres: Any = self.rider_vehicle_model.predict(
                        frame,
                        conf=0.3,
                        imgsz=DETECT_IMGSZ,
                        classes=RIDER_COCO_CLASSES,
                        verbose=False,
                    )[0] # type: ignore
                    if vres.boxes is not None:
                        vehicle_boxes = vres.boxes.xyxy.tolist()
            except Exception as exc:
                print(f"[{self.name}] Person AI error: {exc}")
                time.sleep(1.0)
                continue

            boxes: list[tuple[list[float], int]] = []
            det_boxes: Any = res.boxes
            if det_boxes is not None and det_boxes.id is not None:
                ids = det_boxes.id.int().tolist()
                xyxy = det_boxes.xyxy.tolist()
                confs = det_boxes.conf.tolist()
                for box, tid, conf_raw in zip(xyxy, ids, confs):
                    if vehicle_boxes and any(compute_iou(box, vb) >= IOU_RIDING for vb in vehicle_boxes):
                        continue

                    conf_pct = float(conf_raw) * 100.0
                    boxes.append((box, int(tid)))
                    if tid not in self.seen_ids:
                        self.seen_ids.add(tid)
                        self.on_detected(
                            self.cam_id,
                            self.cam_db_id,
                            self.name,
                            int(tid),
                            conf_pct,
                            frame,
                            box,
                        )

            with self._state_lock:
                self.boxes = boxes
                self.count = len(boxes)

            time.sleep(DETECT_EVERY)


# =====================================================================
# 6. MODUL AI 2: VEHICLE TRACKER & WORKER (database/ai-kendaraan)
# =====================================================================
class VehicleTracker:
    """Tracker centroid sederhana berbasis jarak antar frame (dari tracker.py)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.frame_number = 0
        self.next_track_id = 1
        self.tracks: dict[int, dict[str, Any]] = {}

    def update_tracks(
        self, detections: list[dict[str, Any]], frame_width: int
    ) -> tuple[list[dict[str, Any]], list[int]]:
        self.frame_number += 1
        max_distance = max(60.0, frame_width * 0.08)

        expired_tracks = [
            tid
            for tid, track in self.tracks.items()
            if self.frame_number - track["last_seen"] > 12
        ]
        for tid in expired_tracks:
            del self.tracks[tid]

        matched_tracks: set[int] = set()
        new_tracks: list[int] = []

        for detection in detections:
            class_name = detection["class_name"]
            center_x, center_y = detection["centroid"]

            best_track_id: Optional[int] = None
            best_distance = float("inf")

            for track_id, track in self.tracks.items():
                if track_id in matched_tracks or track["class_name"] != class_name:
                    continue
                old_x, old_y = track["centroid"]
                distance = ((center_x - old_x) ** 2 + (center_y - old_y) ** 2) ** 0.5
                if distance <= max_distance and distance < best_distance:
                    best_distance = distance
                    best_track_id = track_id

            if best_track_id is not None:
                track_id = best_track_id
                self.tracks[track_id]["centroid"] = (center_x, center_y)
                self.tracks[track_id]["last_seen"] = self.frame_number
                matched_tracks.add(track_id)
            else:
                track_id = self.next_track_id
                self.next_track_id += 1
                self.tracks[track_id] = {
                    "class_name": class_name,
                    "centroid": (center_x, center_y),
                    "last_seen": self.frame_number,
                }
                matched_tracks.add(track_id)
                new_tracks.append(track_id)

            detection["tracking_id"] = track_id

        return detections, new_tracks


class StoppedVehicleZoneMonitor:
    """Memantau kendaraan diam di polygon kamera berdasarkan tracking_id."""

    def __init__(self, cam_id: str, cam_db_id: int, zone: dict[str, Any]) -> None:
        self.cam_id = cam_id
        self.cam_db_id = cam_db_id
        self.zone = zone
        self.track_states: dict[int, dict[str, Any]] = {}

    def update(
        self,
        tracked_detections: list[dict[str, Any]],
        frame: Any,
    ) -> list[dict[str, Any]]:
        zone = ZONE_CONFIGS.get(self.cam_id)
        if not zone or not zone.get("enabled", True):
            return []

        height, width = frame.shape[:2]
        source_width = int(zone.get("frame_width", width))
        source_height = int(zone.get("frame_height", height))
        scale_x = width / max(1, source_width)
        scale_y = height / max(1, source_height)

        points = []
        for point in zone.get("points", []):
            if len(point) >= 2:
                points.append((
                    int(round(float(point[0]) * scale_x)),
                    int(round(float(point[1]) * scale_y)),
                ))

        if len(points) < 3:
            return []

        polygon = np.array(points, dtype=np.int32)
        stopped_seconds = float(zone.get("stopped_seconds", 120.0))
        movement_threshold = float(zone.get("movement_threshold", 25.0))
        alert_cooldown = float(zone.get("alert_cooldown_seconds", 300.0))
        now = time.time()

        visible_track_ids: set[int] = set()
        triggered: list[dict[str, Any]] = []

        for detection in tracked_detections:
            track_id = int(detection["tracking_id"])
            center_x, center_y = detection["centroid"]
            visible_track_ids.add(track_id)

            inside = cv2.pointPolygonTest(
                polygon,
                (float(center_x), float(center_y)),
                False,
            ) >= 0

            if not inside:
                self.track_states.pop(track_id, None)
                continue

            state = self.track_states.get(track_id)
            if state is None:
                state = {
                    "last_centroid": (center_x, center_y),
                    "stopped_since": now,
                    "alerted": False,
                    "last_alert": 0.0,
                }
                self.track_states[track_id] = state
            else:
                old_x, old_y = state["last_centroid"]
                distance = ((center_x - old_x) ** 2 + (center_y - old_y) ** 2) ** 0.5

                if distance > movement_threshold:
                    state["stopped_since"] = now
                    state["alerted"] = False

                state["last_centroid"] = (center_x, center_y)

            stopped_for = now - state["stopped_since"]
            cooldown_ready = now - state["last_alert"] >= alert_cooldown

            if stopped_for >= stopped_seconds and not state["alerted"] and cooldown_ready:
                state["alerted"] = True
                state["last_alert"] = now
                triggered.append(detection)

        for track_id in list(self.track_states.keys()):
            if track_id not in visible_track_ids:
                self.track_states.pop(track_id, None)

        return triggered


class VehicleWorker:
    """Worker deteksi dan pelacakan kendaraan per kamera (dari detector.py & tracker.py)."""

    def __init__(
        self,
        cam_id: str,
        cam_db_id: int,
        name: str,
        stream: CameraStream,
        model_path: str,
        on_detected: Callable[..., None],
    ) -> None:
        self.cam_id = cam_id
        self.cam_db_id = cam_db_id
        self.name = name
        self.stream = stream
        self.on_detected = on_detected

        self.model = YOLO(model_path)
        self.tracker = VehicleTracker()
        zone = ZONE_CONFIGS.get(cam_id)
        self.zone_monitor = (
            StoppedVehicleZoneMonitor(cam_id, cam_db_id, zone)
            if zone
            else None
        )

        self._state_lock = threading.Lock()
        self.boxes: list[tuple[tuple[int, int, int, int], int, str]] = []
        self.vehicle_counts = {"motorcycles": 0, "cars": 0}
        self.total_count = 0
        self.seen_vehicle_ids: set[int] = set()
        self.running = False

    @property
    def online(self) -> bool:
        return self.stream.online

    def start(self) -> "VehicleWorker":
        if self.running:
            return self
        self.running = True
        threading.Thread(target=self._detector, daemon=True, name=f"VehicleAI-{self.cam_id}").start()
        return self

    def stop(self) -> None:
        self.running = False

    def _detector(self) -> None:
        while self.running:
            if not self.stream.online:
                with self._state_lock:
                    self.boxes = []
                    self.vehicle_counts = {"motorcycles": 0, "cars": 0}
                    self.total_count = 0
                time.sleep(0.25)
                continue

            frame = self.stream.get_frame()
            if frame is None:
                time.sleep(0.2)
                continue

            _, width = frame.shape[:2]

            try:
                results = self.model.predict(
                    source=frame,
                    conf=VEHICLE_CONF_THRESHOLD,
                    iou=VEHICLE_IOU_THRESHOLD,
                    imgsz=DETECT_IMGSZ,
                    verbose=False,
                )
            except Exception as exc:
                print(f"[{self.name}] Vehicle AI error: {exc}")
                time.sleep(1.0)
                continue

            detections: list[dict[str, Any]] = []
            for result in results:
                boxes = result.boxes # type: ignore
                if boxes is None:
                    continue
                for box in boxes:
                    class_id = int(box.cls[0])
                    conf_raw = float(box.conf[0])
                    if class_id not in self.model.names:
                        continue
                    class_name = self.model.names[class_id]
                    if class_name not in VEHICLE_CLASSES_MAP:
                        continue

                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
                    detections.append(
                        {
                            "class_name": class_name,
                            "confidence": conf_raw * 100.0,
                            "bbox": (x1, y1, x2, y2),
                            "centroid": (cx, cy),
                        }
                    )

            tracked_dets, _ = self.tracker.update_tracks(detections, width)

            moto_cnt = 0
            car_cnt = 0
            current_boxes: list[tuple[tuple[int, int, int, int], int, str]] = []

            for det in tracked_dets:
                cname = det["class_name"]
                tid = int(det["tracking_id"])
                current_boxes.append((det["bbox"], tid, cname))

                if cname in ("motorcycle", "bicycle"):
                    moto_cnt += 1
                else:
                    car_cnt += 1

                if tid not in self.seen_vehicle_ids:
                    self.seen_vehicle_ids.add(tid)
                    self.on_detected(
                        self.cam_id,
                        self.cam_db_id,
                        self.name,
                        tid,
                        cname,
                        det["confidence"],
                        frame,
                        det["bbox"],
                    )

            if self.zone_monitor is not None:
                triggered = self.zone_monitor.update(tracked_dets, frame)
                for det in triggered:
                    handle_vehicle_zone_stopped(
                        self.cam_id,
                        self.cam_db_id,
                        self.name,
                        det,
                        frame,
                    )

            with self._state_lock:
                self.boxes = current_boxes
                self.vehicle_counts = {"motorcycles": moto_cnt, "cars": car_cnt}
                self.total_count = moto_cnt + car_cnt

            time.sleep(VEHICLE_DETECT_EVERY)


# =====================================================================
# 7. ORKESTRASI WORKER, SNAPSHOT BERKALA, & AGREGASI LIVE
# =====================================================================
def _snapshot_loop() -> None:
    """Mencatat monitoring_snapshots secara berkala dan cek threshold alert."""
    while not _stop_event.wait(SNAPSHOT_INTERVAL):
        for cam in CAMERAS:
            cam_id = cam["id"]
            cam_db_id = cam["db_id"]
            stream = CAMERA_STREAMS.get(cam_id)
            if stream is None or not stream.online:
                continue

            session_id = ACTIVE_SESSIONS.get(cam_id)
            pw = PERSON_WORKERS.get(cam_id)
            vw = VEHICLE_WORKERS.get(cam_id)
            p_count = pw.count if pw else 0
            v_count = vw.total_count if vw else 0

            db.record_snapshot(cam_db_id, session_id, v_count, p_count)

            maybe_trigger_threshold_alert(cam_db_id, cam["name"], session_id, v_count, p_count)


def hydrate_memory_from_db() -> None:
    """Muat riwayat deteksi & aktivitas terakhir dari DB ke cache memori untuk dashboard."""
    if not db.enabled:
        return
    recent_dets = db.get_recent_detections_for_ui(limit=50)
    recent_acts = db.get_recent_activities_for_ui(limit=100)
    with _lock:
        if recent_dets:
            DETECTIONS.clear()
            DETECTIONS.extend(recent_dets)
        if recent_acts:
            ACTIVITIES.clear()
            ACTIVITIES.extend(recent_acts)


def start_system() -> None:
    global CAMERAS, ZONE_CONFIGS

    db.connect()
    print("[STARTUP] Menghubungkan database...")
    if db.enabled:
        print("[STARTUP] Database berhasil terhubung.")
    else:
        print("[STARTUP] Database tidak tersedia. Menggunakan mode fallback.")

    print("[STARTUP] Sinkronisasi kamera...")
    CAMERAS = db.sync_cameras(DEFAULT_CAMERAS)
    print("[STARTUP] Sinkronisasi kamera selesai.")

    ZONE_CONFIGS = load_zone_configs()

    print("[STARTUP] Memuat data dari database...")
    hydrate_memory_from_db()
    print("[STARTUP] Data berhasil dimuat.")

    for cam in CAMERAS:
        cam_id = cam["id"]
        cam_db_id = cam["db_id"]
        url = camera_url(cam)
        cam["stream_url"] = url

        if not url or not cam.get("is_active", True):
            continue

        session_id = db.start_session(cam_db_id)
        ACTIVE_SESSIONS[cam_id] = session_id

        print(f"[AI] Memulai stream & worker untuk {cam['name']} (session={session_id}) ...")
        stream = CameraStream(
            cam_id=cam_id,
            cam_db_id=cam_db_id,
            name=cam["name"],
            url=url,
            on_status=handle_camera_status,
        ).start()
        CAMERA_STREAMS[cam_id] = stream

        if cam.get("person_ai_enabled", True):
            PERSON_WORKERS[cam_id] = PersonWorker(
                cam_id=cam_id,
                cam_db_id=cam_db_id,
                name=cam["name"],
                stream=stream,
                model_path=PERSON_MODEL_PATH,
                on_detected=handle_person_detected,
            ).start()

        if cam.get("vehicle_ai_enabled", True):
            VEHICLE_WORKERS[cam_id] = VehicleWorker(
                cam_id=cam_id,
                cam_db_id=cam_db_id,
                name=cam["name"],
                stream=stream,
                model_path=VEHICLE_MODEL_PATH,
                on_detected=handle_vehicle_detected,
            ).start()

    _stop_event.clear()
    threading.Thread(target=_snapshot_loop, daemon=True, name="SnapshotWorker").start()


def stop_system() -> None:
    _stop_event.set()
    for worker in PERSON_WORKERS.values():
        worker.stop()
    for worker in VEHICLE_WORKERS.values():
        worker.stop()
    for stream in CAMERA_STREAMS.values():
        stream.stop()

    for cam_id, session_id in list(ACTIVE_SESSIONS.items()):
        db.end_session(session_id)
        ACTIVE_SESSIONS.pop(cam_id, None)

    PERSON_WORKERS.clear()
    VEHICLE_WORKERS.clear()
    CAMERA_STREAMS.clear()
    TRAFFIC_ALERT_SERVICES.clear()
    ZONE_CONFIGS.clear()
    db.close()


def live_counts() -> dict[str, int]:
    total_people = sum(w.count for w in PERSON_WORKERS.values())
    total_motor = sum(w.vehicle_counts["motorcycles"] for w in VEHICLE_WORKERS.values())
    total_car = sum(w.vehicle_counts["cars"] for w in VEHICLE_WORKERS.values())
    return {
        "people": total_people,
        "motorcycles": total_motor,
        "cars": total_car,
    }


# =====================================================================
# 8. FASTAPI APP, KOMPATIBILITAS STATIC/TEMPLATE FLASK, & ROUTES
# =====================================================================
@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_system()
    try:
        yield
    finally:
        stop_system()


app = FastAPI(title="CCTV Monitoring & AI Detection System", lifespan=lifespan)

templates = Jinja2Templates(directory=str(FRONTEND_DIR))

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5000",
        "http://localhost:5000",
    ],
)

@pass_context
def _flask_compat_url_for(context: dict[str, Any], name: str, **path_params: Any) -> str:
    """Mendukung syntax Flask `url_for('static', filename='...')` di frontend/index.html."""
    if name == "static":
        filename = path_params.get("filename") or path_params.get("path") or ""
        return f"/static/{str(filename).lstrip('/')}"
    request: Request = context["request"]
    return str(request.url_for(name, **path_params))


templates.env.globals["url_for"] = _flask_compat_url_for


HLS_ORIGIN = os.getenv("CCTV_HLS_ORIGIN", "https://pelindung.bandung.go.id:3443")
HLS_VIDEO_PREFIX = "/video/"


def browser_stream_url(stream_url: str) -> str:
    """Mengubah URL HLS CCTV menjadi URL proxy lokal untuk frontend."""
    stream_url = str(stream_url or "").strip()
    if not stream_url:
        return ""

    if stream_url.startswith("/stream/"):
        return stream_url

    parsed = urlsplit(stream_url)
    if parsed.scheme in ("http", "https") and parsed.path.startswith(HLS_VIDEO_PREFIX):
        relative_path = parsed.path[len(HLS_VIDEO_PREFIX):]
        proxy_url = "/stream/" + quote(relative_path, safe="/")
        if parsed.query:
            proxy_url += "?" + parsed.query
        return proxy_url

    # Abaikan URL yang bukan alur HLS /video/ agar tidak bocor ke browser.
    return ""


def rewrite_hls_uri(uri: str, current_url: str) -> str:
    """Mengubah URI resource HLS menjadi alamat proxy lokal."""

    full_url = urljoin(current_url, uri)
    parsed = urlsplit(full_url)
    origin = urlsplit(HLS_ORIGIN)

    # Batasi resource hanya pada server CCTV yang diizinkan
    if (
        parsed.scheme != origin.scheme
        or parsed.netloc != origin.netloc
        or not parsed.path.startswith(HLS_VIDEO_PREFIX)
    ):
        raise HTTPException(
            status_code=502,
            detail="Resource HLS berasal dari server yang tidak diizinkan"
        )

    relative_path = parsed.path[len(HLS_VIDEO_PREFIX):]

    local_url = "/stream/" + quote(relative_path, safe="/")

    if parsed.query:
        local_url += "?" + parsed.query

    return local_url


@app.get("/stream/{path:path}")
async def proxy_stream(path: str, request: Request):
    # Cegah path yang tidak valid
    if not path or ".." in path.split("/"):
        raise HTTPException(status_code=400, detail="Path HLS tidak valid")

    upstream_url = f"{HLS_ORIGIN}/video/{path}"

    if request.url.query:
        upstream_url += "?" + request.url.query

    try:
        async with httpx.AsyncClient(
            timeout=30.0,
            follow_redirects=True,
            verify=False,
        ) as client:
            upstream = await client.get(upstream_url)
            upstream.raise_for_status()

        content_type = upstream.headers.get("content-type", "application/octet-stream")

        if "mpegurl" in content_type:
            rewritten_lines: list[str] = []
            hls_pattern = re.compile(r'URI="([^"]+)"')

            for line in upstream.text.splitlines():
                if line.lstrip().startswith("#"):
                    rewritten_line = hls_pattern.sub(
                        lambda match: 'URI="'
                        + rewrite_hls_uri(match.group(1), upstream_url)
                        + '"',
                        line,
                    )
                    rewritten_lines.append(rewritten_line)
                else:
                    rewritten_lines.append(rewrite_hls_uri(line, upstream_url))

            return Response(
                content="\n".join(rewritten_lines),
                media_type="application/vnd.apple.mpegurl",
                headers={"Cache-Control": "no-store"},
            )

        # Jika yang diminta adalah segmen video
        return Response(
            content=upstream.content,
            media_type=content_type
        )

    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Server CCTV mengembalikan HTTP {exc.response.status_code}"
        )

    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Gagal mengambil stream CCTV: {str(exc)}"
        )


@app.get("/static/{filepath:path}")
def serve_frontend_static(filepath: str):
    """Melayani file CSS/JS frontend baik di folder `frontend/` maupun `frontend/static/`."""
    frontend_root = FRONTEND_DIR.resolve()
    candidates = [
        frontend_root / "static" / filepath,
        frontend_root / filepath,
        frontend_root / Path(filepath).name,
    ]
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
            resolved.relative_to(frontend_root)
        except ValueError:
            continue
        if resolved.is_file():
            return FileResponse(str(resolved))
    raise HTTPException(status_code=404, detail="Static file not found")


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request, 
        name="index.html", 
        context={}
    )


@app.get("/api/dashboard")
def dashboard_data():
    """Endpoint utama untuk frontend/dashboard.js."""
    cameras = []
    for cam in CAMERAS:
        stream = CAMERA_STREAMS.get(cam["id"])
        is_online = bool
        cameras.append(
            {
                "id": cam["id"],
                "db_id": cam["db_id"],
                "name": cam["name"],
                "location": cam["location"],
                "status": "online" if is_online else "offline",
                "stream_url": browser_stream_url(cam.get("stream_url", "")),
            }
        )

    online_count = sum(1 for camera in cameras if camera["status"] == "online")

    if db.enabled:
        counts = db.get_historical_detection_totals()
        today = db.get_daily_detection_totals()
    else:
        counts = live_counts()
        today_key = datetime.now().strftime("%Y-%m-%d")
        if DAILY["date"] != today_key:
            DAILY.update({"date": today_key, "Orang": 0, "Motor": 0, "Mobil": 0})
        today = {
            "people": DAILY["Orang"],
            "motorcycles": DAILY["Motor"],
            "cars": DAILY["Mobil"],
        }

    if db.enabled:
        detections = db.get_recent_detections_for_ui(limit=50)
        activities = db.get_recent_activities_for_ui(limit=100)
    else:
        with _lock:
            detections = list(DETECTIONS)
            activities = list(ACTIVITIES)

    return {
        "updated_at": datetime.now().strftime("%d %b %Y | %H:%M:%S"),
        "db_connected": db.enabled,
        "stats": {
            "total_cameras": len(cameras),
            "online_cameras": online_count,
            **counts,
            "today": today,
        },
        "cameras": cameras,
        "detections": detections,
        "activities": activities[:5],
    }


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "db_connected": db.enabled,
        "active_sessions": len([s for s in ACTIVE_SESSIONS.values() if s]),
        "cameras_configured": len(CAMERAS),
    }


@app.get("/api/cameras")
def api_cameras():
    if db.enabled:
        return {"cameras": db.get_cameras()}
    return {"cameras": CAMERAS}


@app.get("/api/sessions")
def api_sessions(limit: int = 50):
    return {"sessions": db.get_sessions(limit=limit)}


@app.get("/api/detections/vehicles")
def api_vehicle_detections(limit: int = 100):
    return {"vehicle_detections": db.get_vehicle_detections(limit=limit)}


@app.get("/api/detections/persons")
def api_person_detections(limit: int = 100):
    return {"person_detections": db.get_person_detections(limit=limit)}


@app.get("/api/detections/images")
def api_detection_images(limit: int = 100):
    return {"detection_images": db.get_detection_images(limit=limit)}




@app.get("/api/alerts")
@app.get("/alerts/")
def api_alerts(limit: int = 100):
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Limit harus antara 1 sampai 500")
    alerts = db.get_alerts(limit=limit)
    return {
        "total": db.get_alerts_total(),
        "alerts": alerts,
    }


@app.post("/api/alerts/{alert_id}/resolve")
def api_resolve_alert(alert_id: int):
    ok = db.resolve_alert_by_id(alert_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Alert tidak ditemukan atau sudah selesai")
    return {"resolved": True, "alert_id": alert_id}


@app.get("/api/snapshots")
def api_snapshots(limit: int = 100):
    return {"snapshots": db.get_snapshots(limit=limit)}


@app.get("/api/stats/summary")
def api_stats_summary():
    return db.get_dashboard_summary()


@app.get("/debug/video/{cam_id}")
def debug_video(cam_id: str):
    """Stream MJPEG debug dengan kotak deteksi Orang (hijau) & Kendaraan (oranye)."""
    target_id = cam_id
    if target_id not in CAMERA_STREAMS:
        parsed = parse_cam_db_id(cam_id)
        if parsed is not None:
            target_id = format_cam_code(parsed)

    stream = CAMERA_STREAMS.get(target_id)
    if stream is None:
        raise HTTPException(status_code=404, detail="Camera stream not active or not found")

    pw = PERSON_WORKERS.get(target_id)
    vw = VEHICLE_WORKERS.get(target_id)

    def generate():
        while stream.running:
            frame = stream.get_frame()
            if frame is None:
                time.sleep(0.2)
                continue

            if pw is not None:
                with pw._state_lock:
                    person_boxes = list(pw.boxes)
                for box, tid in person_boxes:
                    x1, y1, x2, y2 = [int(v) for v in box]
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(
                        frame,
                        f"Orang #{tid}",
                        (x1, max(15, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 255, 0),
                        2,
                    )

            if vw is not None:
                with vw._state_lock:
                    vehicle_boxes = list(vw.boxes)
                for box, tid, cname in vehicle_boxes:
                    x1, y1, x2, y2 = [int(v) for v in box]
                    lbl = VEHICLE_LABEL_ID.get(cname, cname)
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 165, 255), 2)
                    cv2.putText(
                        frame,
                        f"{lbl} #{tid}",
                        (x1, max(15, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 165, 255),
                        2,
                    )

            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.tobytes() + b"\r\n"
            time.sleep(0.08)

    return StreamingResponse(generate(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/snapshots/{filename:path}")
def snapshot_file(filename: str):
    """Melayani foto crop deteksi untuk Real-Time Alert dan notifikasi frontend."""
    safe_name = Path(filename).name
    image_path = ARCHIVE_IMG_DIR / safe_name
    if not image_path.is_file():
        raise HTTPException(status_code=404, detail="Gambar deteksi tidak ditemukan")
    return FileResponse(str(image_path), media_type="image/jpeg")


@app.get("/api/activities")
def api_activities(limit: int = 1000):
    """Mengembalikan seluruh riwayat Activity Log dari database."""
    limit = max(1, min(limit, 10000))

    if db.enabled:
        activities = db.get_recent_activities_for_ui(limit=limit)
        cameras = [camera["name"] for camera in CAMERAS]
    else:
        with _lock:
            activities = list(ACTIVITIES)
        cameras = [camera["name"] for camera in CAMERAS]

    return {
        "cameras": cameras,
        "activities": activities,
    }


# =====================================================================
# 9. MAIN ENTRYPOINT^^ 
# =====================================================================
if __name__ == "__main__":
    import uvicorn

    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "5000"))
    uvicorn.run(app, host=host, port=port, reload=False)

# =====================================================================
# CUKUPP
# =====================================================================