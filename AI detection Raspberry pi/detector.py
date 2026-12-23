import threading
from typing import Dict, List, Tuple

import cv2
import numpy as np
import onnxruntime as ort


CLASS_NAMES = ["person", "animal", "gas_cylinder", "mobile_device", "document"]
CLASS_COLORS = {
    "person": (48, 59, 255),       # RGB converted for OpenCV: #FF3B30
    "animal": (0, 149, 255),       # #FF9500
    "gas_cylinder": (0, 204, 255), # #FFCC00
    "mobile_device": (190, 199, 0),# #00C7BE
    "document": (222, 82, 175),    # #AF52DE
}


class YoloONNXDetector:
    """Lightweight YOLOv8/YOLOv11 ONNX detector with thread-safe thresholds."""

    def __init__(self, model_path: str, input_size: int = 640,
                 confidence_threshold: float = 0.25,
                 nms_threshold: float = 0.45) -> None:
        self.model_path = model_path
        self.input_size = input_size
        self.confidence_threshold = confidence_threshold
        self.nms_threshold = nms_threshold
        self._lock = threading.RLock()

        providers = ["CPUExecutionProvider"]
        options = ort.SessionOptions()
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        options.intra_op_num_threads = max(1, ort.get_available_providers().__len__() and 2)
        self.session = ort.InferenceSession(model_path, sess_options=options, providers=providers)
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

        shape = self.session.get_inputs()[0].shape
        if isinstance(shape[2], int) and isinstance(shape[3], int):
            self.input_size = int(shape[2])

    def set_thresholds(self, confidence: float, nms: float) -> None:
        with self._lock:
            self.confidence_threshold = float(np.clip(confidence, 0.05, 0.95))
            self.nms_threshold = float(np.clip(nms, 0.05, 0.95))

    def get_thresholds(self) -> Dict[str, float]:
        with self._lock:
            return {"confidence": self.confidence_threshold, "nms": self.nms_threshold}

    def preprocess(self, frame: np.ndarray) -> Tuple[np.ndarray, float, Tuple[int, int]]:
        h, w = frame.shape[:2]
        scale = min(self.input_size / w, self.input_size / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))
        resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)

        canvas = np.full((self.input_size, self.input_size, 3), 114, dtype=np.uint8)
        pad_x, pad_y = (self.input_size - nw) // 2, (self.input_size - nh) // 2
        canvas[pad_y:pad_y + nh, pad_x:pad_x + nw] = resized
        blob = canvas[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        return np.expand_dims(blob, 0), scale, (pad_x, pad_y)

    @staticmethod
    def _iou(box_a: np.ndarray, box_b: np.ndarray) -> float:
        x1 = max(box_a[0], box_b[0])
        y1 = max(box_a[1], box_b[1])
        x2 = min(box_a[2], box_b[2])
        y2 = min(box_a[3], box_b[3])
        intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
        area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
        union = area_a + area_b - intersection
        return intersection / union if union > 0 else 0.0

    def postprocess(self, output: np.ndarray, original_shape: Tuple[int, int],
                    scale: float, padding: Tuple[int, int]) -> List[Dict]:
        data = np.asarray(output)
        if data.ndim == 3:
            data = data[0]
        if data.shape[0] < data.shape[1] and data.shape[0] >= 5:
            data = data.transpose(1, 0)

        confidence, nms = self.get_thresholds().values()
        candidates: List[Dict] = []
        pad_x, pad_y = padding
        oh, ow = original_shape

        for row in data:
            if row.size < 6:
                continue
            boxes = row[:4]
            scores = row[4:]
            class_id = int(np.argmax(scores))
            score = float(scores[class_id])
            if class_id >= len(CLASS_NAMES) or score < confidence:
                continue

            cx, cy, bw, bh = boxes
            x1 = (cx - bw / 2 - pad_x) / scale
            y1 = (cy - bh / 2 - pad_y) / scale
            x2 = (cx + bw / 2 - pad_x) / scale
            y2 = (cy + bh / 2 - pad_y) / scale
            x1, y1 = max(0, int(x1)), max(0, int(y1))
            x2, y2 = min(ow - 1, int(x2)), min(oh - 1, int(y2))
            if x2 <= x1 or y2 <= y1:
                continue

            candidates.append({
                "box": [x1, y1, x2, y2],
                "score": score,
                "class_id": class_id,
                "name": CLASS_NAMES[class_id],
            })

        # Per-class greedy NMS
        kept: List[Dict] = []
        for class_id in range(len(CLASS_NAMES)):
            cls_candidates = sorted(
                (d for d in candidates if d["class_id"] == class_id),
                key=lambda d: d["score"], reverse=True,
            )
            while cls_candidates:
                best = cls_candidates.pop(0)
                kept.append(best)
                cls_candidates = [
                    d for d in cls_candidates
                    if self._iou(np.asarray(best["box"]), np.asarray(d["box"])) < nms
                ]
        kept.sort(key=lambda d: d["score"], reverse=True)
        return kept

    def infer(self, frame: np.ndarray) -> Tuple[np.ndarray, List[Dict]]:
        blob, scale, padding = self.preprocess(frame)
        outputs = self.session.run([self.output_name], {self.input_name: blob})
        detections = self.postprocess(outputs[0], frame.shape[:2], scale, padding)
        rendered = frame.copy()

        for detection in detections:
            x1, y1, x2, y2 = detection["box"]
            name = detection["name"]
            score = detection["score"]
            color = CLASS_COLORS.get(name, (255, 255, 255))
            cv2.rectangle(rendered, (x1, y1), (x2, y2), color, 2)
            label = f"{name} {score:.0%}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            cv2.rectangle(rendered, (x1, max(0, y1 - th - 8)), (x1 + tw + 8, y1), color, -1)
            cv2.putText(rendered, label, (x1 + 4, y1 - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2,
                        cv2.LINE_AA)
        return rendered, detections
