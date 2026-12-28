"""检测器封装：把 YOLO 的原始输出整理成"事实表"（facts）。

约定：本文件产出的所有数值即报告的**唯一事实来源**。
大模型（或模板）只允许引用这里出现的数字，不得自行计算或改写。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from ultralytics import YOLO


def imread_unicode(path: str | Path) -> np.ndarray:
    """支持中文路径的图片读取（cv2.imread 在 Windows 上读不了非 ASCII 路径）。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"图像不存在：{p}")
    data = np.fromfile(str(p), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"无法读取图像：{path}")
    return img


class Detector:
    def __init__(
        self,
        weights: str | Path,
        conf: float = 0.25,
        iou: float = 0.5,
        imgsz: int = 320,
        device: int | str = 0,
        max_det: int = 30,
    ) -> None:
        self.weights = str(weights)
        self.conf = conf
        self.iou = iou
        self.imgsz = imgsz
        # 没有 CUDA 时自动退回 CPU，避免换机器/重装环境后直接报错
        if isinstance(device, int) and not torch.cuda.is_available():
            device = "cpu"
        self.device = device
        self.max_det = max_det
        self.model = YOLO(self.weights)

    # ------------------------------------------------------------------
    def detect(self, image_path: str | Path, class_zh: dict[str, str],
               conf: float | None = None) -> dict[str, Any]:
        img = imread_unicode(image_path)
        h, w = img.shape[:2]

        result = self.model.predict(
            img,
            conf=self.conf if conf is None else conf,
            iou=self.iou,
            imgsz=self.imgsz,
            device=self.device,
            max_det=self.max_det,
            verbose=False,
        )[0]

        names: dict[int, str] = result.names  # {0: 'crazing', ...}
        boxes = result.boxes

        detections: list[dict[str, Any]] = []
        union_all = np.zeros((h, w), dtype=np.uint8)
        class_masks: dict[str, np.ndarray] = {}

        for i in range(len(boxes)):
            x1, y1, x2, y2 = (float(v) for v in boxes.xyxy[i].tolist())
            x1, y1 = max(0.0, x1), max(0.0, y1)
            x2, y2 = min(float(w), x2), min(float(h), y2)
            if x2 <= x1 or y2 <= y1:
                continue

            cls_id = int(boxes.cls[i].item())
            cls_en = names[cls_id]
            conf = float(boxes.conf[i].item())

            ix1, iy1 = int(np.floor(x1)), int(np.floor(y1))
            ix2, iy2 = int(np.ceil(x2)), int(np.ceil(y2))
            area_px = float((ix2 - ix1) * (iy2 - iy1))   # 与掩膜并集同一口径，保证报告内数字自洽
            union_all[iy1:iy2, ix1:ix2] = 1
            mask = class_masks.setdefault(cls_en, np.zeros((h, w), dtype=np.uint8))
            mask[iy1:iy2, ix1:ix2] = 1

            detections.append(
                {
                    "id": f"D{len(detections) + 1}",
                    "cls_id": cls_id,
                    "cls_en": cls_en,
                    "cls_zh": class_zh.get(cls_en, cls_en),
                    "conf": round(conf, 4),
                    "xyxy": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                    "w": round(x2 - x1, 1),
                    "h": round(y2 - y1, 1),
                    "center": [round((x1 + x2) / 2, 1), round((y1 + y2) / 2, 1)],
                    "area_px": round(area_px, 1),
                    "area_ratio": round(area_px / (h * w), 4),
                }
            )

        total_px = float(union_all.sum())

        by_class: list[dict[str, Any]] = []
        for cls_en in sorted(class_masks):
            group = [d for d in detections if d["cls_en"] == cls_en]
            confs = [d["conf"] for d in group]
            by_class.append(
                {
                    "cls_en": cls_en,
                    "cls_zh": class_zh.get(cls_en, cls_en),
                    "count": len(group),
                    "max_conf": round(max(confs), 4),
                    "mean_conf": round(float(np.mean(confs)), 4),
                    "area_ratio": round(float(class_masks[cls_en].sum()) / (h * w), 4),
                    "max_single_ratio": round(max(d["area_ratio"] for d in group), 4),
                }
            )

        facts: dict[str, Any] = {
            "image": {
                "path": str(image_path),
                "file": Path(image_path).name,
                "width": w,
                "height": h,
            },
            "model": {
                "weights": Path(self.weights).name,
                "conf": self.conf,
                "iou": self.iou,
                "imgsz": self.imgsz,
            },
            "detections": detections,
            "by_class": by_class,
            "total_count": len(detections),
            "total_area_ratio": round(total_px / (h * w), 4),
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        return facts
