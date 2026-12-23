import asyncio
import json
import os
import time
import threading
from datetime import datetime
from pathlib import Path
from typing import Set

import cv2
import psutil
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from detector import YoloONNXDetector, CLASS_NAMES


BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = Path(os.getenv("MODEL_PATH", BASE_DIR / "best.onnx"))
CAMERA_BACKEND = os.getenv("CAMERA_BACKEND", "usb").lower()
CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
FRAME_WIDTH = int(os.getenv("FRAME_WIDTH", "1280"))
FRAME_HEIGHT = int(os.getenv("FRAME_HEIGHT", "720"))
INPUT_SIZE = int(os.getenv("MODEL_INPUT_SIZE", "640"))
JPEG_QUALITY = int(os.getenv("JPEG_QUALITY", "82"))
CAPTURE_DIR = BASE_DIR / "captures"
CAPTURE_DIR.mkdir(parents=True, exist_ok=True)


class LatestFrame:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.raw = None
        self.processed = None
        self.detections = []

    def set_raw(self, frame) -> None:
        with self._lock:
            self.raw = frame.copy()

    def get_raw(self):
        with self._lock:
            return None if self.raw is None else self.raw.copy()

    def set_processed(self, frame, detections) -> None:
        with self._lock:
            self.processed = frame.copy()
            self.detections = detections

    def get_processed(self):
        with self._lock:
            return None if self.processed is None else self.processed.copy()

    def get_detections(self):
        with self._lock:
            return list(self.detections)


latest = LatestFrame()
stop_event = threading.Event()
connected_websockets: Set[WebSocket] = set()
telemetry_loop = None
system_state = {"fps": 0.0, "detections": [], "temperature_c": None,
                "cpu_percent": 0.0, "ram_percent": 0.0,
                "capture_ok": False, "inference_ok": True}


def open_camera():
    if CAMERA_BACKEND == "picamera2":
        try:
            from picamera2 import Picamera2
            camera = Picamera2()
            config = camera.create_video_configuration(
                main={"size": (FRAME_WIDTH, FRAME_HEIGHT), "format": "RGB888"}
            )
            camera.configure(config)
            camera.start()
            return camera, "picamera2"
        except Exception as exc:
            print(f"Picamera2 unavailable, falling back to USB: {exc}")

    camera = cv2.VideoCapture(CAMERA_INDEX)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
    camera.set(cv2.CAP_PROP_FPS, 30)
    camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return camera, "usb"


def camera_worker() -> None:
    camera, backend = open_camera()
    try:
        while not stop_event.is_set():
            if backend == "picamera2":
                try:
                    rgb = camera.capture_array("main")
                    frame = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                    ok = frame is not None
                except Exception:
                    ok = False
                    frame = None
            else:
                ok, frame = camera.read()

            if not ok or frame is None:
                system_state["capture_ok"] = False
                time.sleep(0.05)
                continue

            system_state["capture_ok"] = True
            latest.set_raw(frame)
            time.sleep(0.001)
    finally:
        if backend == "picamera2":
            camera.stop()
            camera.close()
        else:
            camera.release()


def cpu_temperature():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
            return round(float(f.read().strip()) / 1000.0, 1)
    except Exception:
        return None


def inference_worker(detector: YoloONNXDetector) -> None:
    inference_times = []
    last_raw = None
    while not stop_event.is_set():
        raw = latest.get_raw()
        if raw is None:
            time.sleep(0.02)
            continue

        # Never process the exact same frame twice.
        if raw is last_raw:
            time.sleep(0.01)
            continue
        last_raw = raw

        started = time.perf_counter()
        try:
            rendered, detections = detector.infer(raw)
            latest.set_processed(rendered, detections)
            system_state["detections"] = detections
            system_state["inference_ok"] = True
            elapsed = time.perf_counter() - started
            inference_times.append(elapsed)
            inference_times = inference_times[-30:]
            system_state["fps"] = round(1.0 / max(sum(inference_times) / len(inference_times), 1e-6), 1)
        except Exception as exc:
            system_state["inference_ok"] = False
            print(f"Inference error: {exc}")
            latest.set_processed(raw, [])
            time.sleep(0.1)


def mjpeg_generator():
    blank = None
    while not stop_event.is_set():
        frame = latest.get_processed()
        if frame is None:
            frame = latest.get_raw()
        if frame is None:
            if blank is None:
                blank = __import__("numpy").zeros((360, 640, 3), dtype=__import__("numpy").uint8)
                cv2.putText(blank, "Waiting for camera", (185, 185),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.0, (180, 180, 180), 2)
            frame = blank

        ok, encoded = cv2.imencode(".jpg", frame,
                                   [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY,
                                    cv2.IMWRITE_JPEG_OPTIMIZE, 1])
        if ok:
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n" + encoded.tobytes() + b"\r\n")
        time.sleep(0.001)


app = FastAPI(title="RescueVision Mission Control", version="1.0")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
app.mount("/captures", StaticFiles(directory=str(CAPTURE_DIR)), name="captures")

if not MODEL_PATH.exists():
    raise RuntimeError(f"ONNX model not found: {MODEL_PATH}")

detector = YoloONNXDetector(
    str(MODEL_PATH), input_size=INPUT_SIZE,
    confidence_threshold=float(os.getenv("CONFIDENCE_THRESHOLD", "0.25")),
    nms_threshold=float(os.getenv("NMS_THRESHOLD", "0.45")),
)


@app.on_event("startup")
def startup() -> None:
    stop_event.clear()
    threading.Thread(target=camera_worker, name="camera", daemon=True).start()
    threading.Thread(target=inference_worker, args=(detector,), name="inference", daemon=True).start()


@app.on_event("shutdown")
def shutdown() -> None:
    stop_event.set()


@app.get("/")
def index(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={}
    )

@app.get("/video_feed")
def video_feed():
    return StreamingResponse(mjpeg_generator(),
                             media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-cache, no-store, must-revalidate",
                                      "Pragma": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/status")
def status():
    return {
        **system_state,
        "classes": CLASS_NAMES,
        "thresholds": detector.get_thresholds(),
        "camera_backend": CAMERA_BACKEND,
        "model": MODEL_PATH.name,
    }


@app.post("/api/thresholds")
async def update_thresholds(payload: dict):
    confidence = payload.get("confidence")
    nms = payload.get("nms")
    current = detector.get_thresholds()
    detector.set_thresholds(
        float(confidence if confidence is not None else current["confidence"]),
        float(nms if nms is not None else current["nms"]),
    )
    return detector.get_thresholds()


@app.post("/api/snapshot")
def snapshot():
    frame = latest.get_processed()
    if frame is None:
        frame = latest.get_raw()
    if frame is None:
        return JSONResponse({"ok": False, "error": "No camera frame available"}, status_code=503)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    filename = f"rescue_{timestamp}.jpg"
    path = CAPTURE_DIR / filename
    cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
    return {"ok": True, "filename": filename,
            "url": f"/captures/{filename}", "timestamp": timestamp}


@app.get("/api/snapshots")
def snapshots():
    files = sorted(CAPTURE_DIR.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"filename": p.name, "url": f"/captures/{p.name}"} for p in files[:100]]


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    connected_websockets.add(websocket)
    try:
        while True:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            system_state["cpu_percent"] = round(cpu, 1)
            system_state["ram_percent"] = round(ram, 1)
            system_state["temperature_c"] = cpu_temperature()
            payload = json.dumps(system_state, ensure_ascii=False)
            await websocket.send_text(payload)
            await asyncio.sleep(0.5)
    except WebSocketDisconnect:
        pass
    finally:
        connected_websockets.discard(websocket)
