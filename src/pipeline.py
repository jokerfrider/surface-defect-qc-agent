"""端到端流水线：检测 → 规则定级 → 报告 → 生成后校验。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import load_config, load_rules, out_dir
from .detector import Detector
from .providers import get_provider
from .report import verify_report
from .rules import RuleEngine


class Pipeline:
    def __init__(self, cfg: dict[str, Any] | None = None, rules: dict[str, Any] | None = None,
                 provider: str = "template") -> None:
        self.cfg = cfg or load_config()
        rules_doc = rules or load_rules()
        self.class_zh = {k: v["zh"] for k, v in rules_doc["classes"].items()}

        d = self.cfg["detector"]
        self.detector = Detector(
            self.cfg["paths"]["weights"],
            conf=float(d["conf"]),
            iou=float(d["iou"]),
            imgsz=int(d["imgsz"]),
            device=d["device"],
            max_det=int(d["max_det"]),
        )
        self.engine = RuleEngine(rules_doc)
        self.provider = get_provider(provider)

    # ------------------------------------------------------------------
    def run(self, image: str | Path, retries: int = 1) -> dict[str, Any]:
        facts = self.detector.detect(image, self.class_zh)
        grading = self.engine.evaluate(facts)

        text = self.provider.generate(facts, grading, self.cfg)
        check = verify_report(text, facts, grading)
        attempt_log = [
            {
                "attempt": 1,
                "numbers_ok": check["numbers_ok"],
                "level_ok": check["level_ok"],
                "actions_ok": check["actions_ok"],
                "mismatches": check["mismatches"],
                "overreach": check["overreach"],
            }
        ]

        attempts = 1
        while not check["passed"] and self.provider.name == "llm" and attempts <= retries:
            feedback = json.dumps(
                {"numbers": check["mismatches"], "overreach": check["overreach"], "level_ok": check["level_ok"]},
                ensure_ascii=False,
            )
            text = self.provider.generate(facts, grading, self.cfg, feedback=feedback)
            check = verify_report(text, facts, grading)
            attempts += 1
            attempt_log.append(
                {
                    "attempt": attempts,
                    "numbers_ok": check["numbers_ok"],
                    "level_ok": check["level_ok"],
                    "actions_ok": check["actions_ok"],
                    "mismatches": check["mismatches"],
                    "overreach": check["overreach"],
                }
            )

        return {
            "facts": facts,
            "grading": grading,
            "report": text,
            "verification": check,
            "provider": self.provider.name,
            "attempts": attempts,
            "attempt_log": attempt_log,
        }

    # ------------------------------------------------------------------
    def save(self, result: dict[str, Any], out: str | Path | None = None) -> dict[str, Path]:
        target = Path(out) if out else out_dir(self.cfg)
        target.mkdir(parents=True, exist_ok=True)
        stem = Path(result["facts"]["image"]["file"]).stem

        md_path = target / f"{stem}.md"
        json_path = target / f"{stem}.json"
        md_path.write_text(result["report"], encoding="utf-8")
        json_path.write_text(
            json.dumps(
                {
                    "facts": result["facts"],
                    "grading": result["grading"],
                    "verification": result["verification"],
                    "provider": result["provider"],
                    "attempts": result["attempts"],
                    "attempt_log": result.get("attempt_log", []),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return {"md": md_path, "json": json_path}
