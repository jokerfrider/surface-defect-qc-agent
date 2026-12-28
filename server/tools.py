"""把检测、定级、报告、校验包装成可被智能体调用的工具。

约定：工具是唯一数字来源；智能体只决定调用顺序，不得改数、不得改判。
"""
from __future__ import annotations

import threading
from typing import Any

from src.config import load_config, load_rules
from src.detector import Detector
from src.providers import get_provider
from src.report import verify_report
from src.rules import RuleEngine

_CFG = load_config()
_RULES = load_rules()
_CLASS_ZH = {k: v["zh"] for k, v in _RULES["classes"].items()}
_ENGINE = RuleEngine(_RULES)

_detectors: dict[float, Detector] = {}
_det_lock = threading.RLock()   # 可重入：detect 内部还会再取一次


def _get_detector(conf: float) -> Detector:
    key = round(float(conf), 3)
    with _det_lock:
        if key not in _detectors:
            d = _CFG["detector"]
            _detectors[key] = Detector(
                _CFG["paths"]["weights"],
                conf=key,
                iou=float(d["iou"]),
                imgsz=int(d["imgsz"]),
                device=d["device"],
                max_det=int(d["max_det"]),
            )
        return _detectors[key]


class QCTools:
    """一个 session 上的工具集合。"""

    # ------------------------------------------------------------------
    def detect(self, session) -> dict[str, Any]:
        if session.facts is not None:
            facts = session.facts
        else:
            with _det_lock:
                facts = _get_detector(session.conf).detect(session.image_path, _CLASS_ZH)
            session.facts = facts
        return {
            "total_count": facts["total_count"],
            "total_area_pct": round(facts["total_area_ratio"] * 100, 2),
            "by_class": [
                {"cls": c["cls_zh"], "count": c["count"], "max_conf": c["max_conf"]}
                for c in facts["by_class"]
            ],
            "image": f"{facts['image']['width']}x{facts['image']['height']}",
        }

    def grade(self, session) -> dict[str, Any]:
        if session.facts is None:
            raise RuntimeError("grade 之前必须先调用 detect_defects")
        grading = _ENGINE.evaluate(session.facts)
        session.grading = grading
        return {
            "score": grading["score"],
            "level": grading["level"]["label"],
            "level_code": grading["level"]["code"],
            "review_required": grading["review_required"],
            "effective_count": grading["effective_count"],
            "low_conf_ids": grading["low_conf_ids"],
            "actions": [a["text"] for a in grading["actions"]],
        }

    def render(self, session, channel: str = "template") -> dict[str, Any]:
        if session.facts is None or session.grading is None:
            raise RuntimeError("render_report 之前必须先 detect 和 grade")
        provider = get_provider(channel)
        text = provider.generate(session.facts, session.grading, _CFG)
        session.report = text
        session.channel = channel
        return {
            "provider": provider.name,
            "chars": len(text),
            "sections": [s for s in ("一、", "二、", "三、", "四、") if s in text],
        }

    def verify(self, session) -> dict[str, Any]:
        if not (session.facts and session.grading and session.report):
            raise RuntimeError("verify_report 之前必须先生成报告")
        check = verify_report(session.report, session.facts, session.grading)
        session.verification = check
        return {
            "passed": check["passed"],
            "numbers_ok": check["numbers_ok"],
            "level_ok": check["level_ok"],
            "actions_ok": check["actions_ok"],
            "mismatch_count": len(check["mismatches"]),
            "overreach": check["overreach"],
        }
