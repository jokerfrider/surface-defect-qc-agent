"""会话与事件流：一次分析一个 session，事件用于前端时间线。"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Session:
    image_path: Path
    channel: str
    mode: str
    run_dir: Path
    conf: float = 0.25
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "queued"          # queued | running | done | error
    events: list[dict[str, Any]] = field(default_factory=list)
    facts: dict[str, Any] | None = None
    grading: dict[str, Any] | None = None
    report: str | None = None
    verification: dict[str, Any] | None = None
    final_text: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    created: float = field(default_factory=time.time)

    # ------------------------------------------------------------------
    def event(self, kind: str, name: str, detail: str = "", status: str = "ok",
              duration_ms: int | None = None) -> None:
        item = {"t": _now_ms(), "kind": kind, "name": name, "detail": detail, "status": status}
        if duration_ms is not None:
            item["ms"] = duration_ms
        self.events.append(item)

    # ------------------------------------------------------------------
    def snapshot(self, with_report: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "status": self.status,
            "mode": self.mode,
            "channel": self.channel,
            "conf": self.conf,
            "events": self.events,
            "error": self.error,
            "image": self.image_path.name,
            "output_dir": str(self.run_dir),
            "elapsed_ms": int((time.time() - self.created) * 1000),
        }
        if self.grading:
            data["grading"] = {
                "score": self.grading["score"],
                "level": self.grading["level"],
                "effective_count": self.grading["effective_count"],
                "review_required": self.grading["review_required"],
                "low_conf_ids": self.grading["low_conf_ids"],
                "actions": [a["text"] for a in self.grading["actions"]],
            }
        if self.facts:
            data["facts"] = {
                "total_count": self.facts["total_count"],
                "total_area_ratio": self.facts["total_area_ratio"],
                "by_class": self.facts["by_class"],
                "detections": self.facts["detections"],
            }
        if self.verification:
            data["verification"] = self.verification
        if self.report and with_report:
            data["report"] = self.report
        if self.final_text:
            data["final_text"] = self.final_text
        return data

    def save(self) -> None:
        import json

        self.run_dir.mkdir(parents=True, exist_ok=True)
        if self.facts:
            (self.run_dir / "facts.json").write_text(
                json.dumps({"facts": self.facts, "grading": self.grading}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if self.report:
            (self.run_dir / "report.md").write_text(self.report, encoding="utf-8")
        (self.run_dir / "trace.json").write_text(
            json.dumps(
                {
                    "id": self.id,
                    "mode": self.mode,
                    "channel": self.channel,
                    "status": self.status,
                    "events": self.events,
                    "verification": self.verification,
                    "error": self.error,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
