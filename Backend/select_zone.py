import argparse
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from dotenv import load_dotenv


BACKEND_DIR = Path(__file__).resolve().parent
BASE_DIR = BACKEND_DIR.parent
DATABASE_DIR = BASE_DIR / "database"
ZONE_DIR = BACKEND_DIR / "zones"

for env_file in (BASE_DIR / ".env", BACKEND_DIR / ".env", DATABASE_DIR / ".env"):
    if env_file.exists():
        load_dotenv(env_file, override=False)

CAMERAS = [
    {"camera_id": "cam-01", "db_id": 1, "name": "CCTV 01"},
    {"camera_id": "cam-02", "db_id": 2, "name": "CCTV 02"},
    {"camera_id": "cam-03", "db_id": 3, "name": "CCTV 03"},
    {"camera_id": "cam-04", "db_id": 4, "name": "CCTV 04"},
    {"camera_id": "cam-05", "db_id": 5, "name": "CCTV 05"},
    {"camera_id": "cam-06", "db_id": 6, "name": "CCTV 06"},
]


def camera_url(camera: dict) -> str:
    db_id = camera["db_id"]
    url = os.getenv(f"CCTV_{db_id}", "").strip()
    if url:
        return url
    if db_id == 1:
        return os.getenv("HLS_URL", "").strip()
    return ""


def parse_camera_selection(value: str) -> list[dict]:
    value = value.strip().lower()
    if value in ("all", "a", "*"):
        return CAMERAS

    selected = []
    for token in value.replace(",", " ").split():
        token = token.strip()
        if token.isdigit():
            db_id = int(token)
            selected.extend(camera for camera in CAMERAS if camera["db_id"] == db_id)
        elif token.startswith("cam-"):
            selected.extend(camera for camera in CAMERAS if camera["camera_id"] == token)

    unique = {camera["camera_id"]: camera for camera in selected}
    return [unique[camera_id] for camera_id in unique]


def select_zone(camera: dict) -> dict:
    url = camera_url(camera)
    if not url:
        raise RuntimeError(
            f"URL untuk {camera['name']} belum tersedia. Isi CCTV_{camera['db_id']} di file .env."
        )

    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"{camera['name']} tidak dapat dibuka: {url}")

    ok, frame = cap.read()
    cap.release()
    if not ok or frame is None:
        raise RuntimeError(f"Frame pertama {camera['name']} gagal dibaca.")

    height, width = frame.shape[:2]
    scale = min(1000 / width, 700 / height, 1.0)
    preview = cv2.resize(frame, (int(width * scale), int(height * scale)))
    points: list[tuple[int, int]] = []

    def draw_preview():
        canvas = preview.copy()

        for index, point in enumerate(points, start=1):
            cv2.circle(canvas, point, 5, (0, 0, 255), -1)
            cv2.putText(
                canvas,
                str(index),
                (point[0] + 8, point[1] - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 0, 255),
                2,
            )

        if len(points) >= 2:
            cv2.polylines(
                canvas,
                [np.array(points, dtype=np.int32)],
                False,
                (0, 255, 255),
                2,
            )

        if len(points) >= 3:
            cv2.polylines(
                canvas,
                [np.array(points, dtype=np.int32)],
                True,
                (0, 255, 0),
                2,
            )

        cv2.putText(canvas, f"Camera: {camera['name']} ({camera['camera_id']})", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        cv2.putText(canvas, "LEFT: add | RIGHT: undo | S: save | R: reset | Q: cancel",
                    (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        return canvas

    def mouse_callback(event, x, y, _flags, _param):
        if event == cv2.EVENT_LBUTTONDOWN:
            points.append((x, y))
        elif event == cv2.EVENT_RBUTTONDOWN and points:
            points.pop()

    window = f"Select Zone - {camera['name']}"
    cv2.namedWindow(window, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(window, mouse_callback)

    print(f"Pilih minimal 3 titik untuk {camera['name']} ({width}x{height}).")

    while True:
        cv2.imshow(window, draw_preview())
        key = cv2.waitKey(30) & 0xFF

        if key == ord("s"):
            if len(points) < 3:
                print("Pilih minimal 3 titik terlebih dahulu.")
                continue

            original_points = [
                [round(x / scale), round(y / scale)]
                for x, y in points
            ]
            cv2.destroyWindow(window)

            return {
                "camera_id": camera["camera_id"],
                "db_id": camera["db_id"],
                "camera_name": camera["name"],
                "frame_width": width,
                "frame_height": height,
                "points": original_points,
                "stopped_seconds": float(os.getenv("ZONE_STOPPED_SECONDS", "120")),
                "movement_threshold": float(os.getenv("ZONE_MOVEMENT_THRESHOLD", "25")),
                "alert_cooldown_seconds": float(os.getenv("ZONE_ALERT_COOLDOWN", "300")),
                "enabled": True,
            }

        if key == ord("r"):
            points.clear()
            print("Pilihan titik direset.")

        if key == ord("q"):
            cv2.destroyWindow(window)
            raise KeyboardInterrupt


def save_zone(zone: dict) -> Path:
    ZONE_DIR.mkdir(parents=True, exist_ok=True)
    zone_path = ZONE_DIR / f"{zone['camera_id']}.json"
    zone_path.write_text(json.dumps(zone, indent=2, ensure_ascii=False), encoding="utf-8")
    return zone_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Pilih zona berhenti kendaraan untuk CCTV project")
    parser.add_argument("--camera", "-c", default="", help="Nomor kamera: 1-6, cam-01, atau all")
    args = parser.parse_args()

    if args.camera:
        selected = parse_camera_selection(args.camera)
    else:
        print("Pilih kamera:")
        for camera in CAMERAS:
            print(f"  {camera['db_id']} = {camera['name']}")
        print("  all = Semua kamera")
        selected = parse_camera_selection(input("Pilihan (1-6/all): ").strip())

    if not selected:
        print("Pilihan kamera tidak valid.")
        return 1

    try:
        for camera in selected:
            try:
                zone = select_zone(camera)
                zone_path = save_zone(zone)
                print(f"Zona {camera['name']} disimpan ke {zone_path}")
            except KeyboardInterrupt:
                print(f"Zona {camera['name']} dibatalkan.")
                break
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())