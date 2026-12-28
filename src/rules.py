"""规则引擎：把检测事实映射为等级与处置建议。

全部判定在代码里完成，输出 rule_trace 便于答辩时逐条解释"这个等级是怎么来的"。
"""
from __future__ import annotations

from typing import Any


class RuleEngine:
    def __init__(self, rules: dict[str, Any]) -> None:
        self.rules = rules
        self.classes: dict[str, dict[str, Any]] = rules["classes"]
        self.buckets = sorted(rules["area_buckets"], key=lambda b: b["max"])
        self.levels = sorted(rules["grading"]["levels"], key=lambda l: l["code"])
        self.review_below = float(rules["grading"]["review_below_conf"])
        self.boost_per_extra = float(rules["grading"]["count_boost_per_extra"])
        self.boost_max = float(rules["grading"]["count_boost_max"])
        # YAML 会把 1/2/3 解析成 int 键，统一成字符串便于查表
        raw_actions = rules["actions"]
        self.actions = {
            "default": {str(k): v for k, v in raw_actions["default"].items()},
            "by_class": {
                cls: {str(k): v for k, v in table.items()}
                for cls, table in raw_actions.get("by_class", {}).items()
            },
        }

    # ------------------------------------------------------------------
    def _bucket(self, ratio: float) -> dict[str, Any]:
        for b in self.buckets:
            if ratio <= b["max"]:
                return b
        return self.buckets[-1]

    def _level(self, score: float) -> dict[str, Any]:
        for lv in self.levels:
            if score <= lv["max_score"]:
                return lv
        return self.levels[-1]

    # ------------------------------------------------------------------
    def evaluate(self, facts: dict[str, Any]) -> dict[str, Any]:
        trace: list[dict[str, Any]] = []
        effective: list[dict[str, Any]] = []

        for det in facts["detections"]:
            meta = self.classes.get(det["cls_en"], {"risk": 1, "zh": det["cls_en"]})
            bucket = self._bucket(float(det["area_ratio"]))
            score = float(meta["risk"]) * float(bucket["factor"])
            ok = det["conf"] >= self.review_below
            trace.append(
                {
                    "id": det["id"],
                    "cls_en": det["cls_en"],
                    "cls_zh": det["cls_zh"],
                    "conf": det["conf"],
                    "area_ratio": det["area_ratio"],
                    "bucket_id": bucket["id"],
                    "bucket_label": bucket["label"],
                    "risk": meta["risk"],
                    "factor": bucket["factor"],
                    "score": round(score, 2),
                    "effective": ok,
                }
            )
            if ok:
                effective.append(trace[-1])

        if effective:
            best = max(t["score"] for t in effective)
            boost = min(self.boost_max, self.boost_per_extra * (len(effective) - 1))
            total = round(best + boost, 2)
        else:
            boost, total = 0.0, 0.0

        low_conf_ids = [t["id"] for t in trace if not t["effective"]]

        if facts["total_count"] == 0:
            level = {"code": 0, "label": "合格"}
            review = False
        elif not effective:
            level = {"code": -1, "label": "待复核"}
            review = True
        else:
            level = self._level(total)
            review = bool(low_conf_ids)

        return {
            "score": total,
            "rule_params": {
                "count_boost_per_extra": self.boost_per_extra,
                "boost_max": self.boost_max,
                "review_below_conf": self.review_below,
            },
            "count_boost": round(boost, 2),
            "effective_count": len(effective),
            "level": level,
            "levels": self.levels,
            "review_required": review,
            "low_conf_ids": low_conf_ids,
            "actions": self._actions(level["code"], facts),
            "trace": trace,
        }

    # ------------------------------------------------------------------
    def _actions(self, level_code: int, facts: dict[str, Any]) -> list[dict[str, str]]:
        if level_code == -1:
            return [{"code": "REV-0", "text": "检出低置信度疑似缺陷，暂不放行，移交人工复核确认。"}]
        if level_code == 0:
            return [{"code": "DEF-0", "text": "外观未见需处置的缺陷，按常规批次放行。"}]

        picked: list[dict[str, str]] = []
        seen: set[str] = set()

        for cls_en in sorted({d["cls_en"] for d in facts["detections"]}):
            table = self.actions.get("by_class", {}).get(cls_en, {})
            usable = [int(k) for k in table if int(k) <= level_code]
            if not usable:
                continue
            k = max(usable)
            text = table[str(k)]
            if text not in seen:
                seen.add(text)
                picked.append({"code": f"CLS-{cls_en}-{k}", "text": text})

        default_text = self.actions["default"].get(str(level_code))
        if default_text and default_text not in seen:
            picked.append({"code": f"DEF-{level_code}", "text": default_text})

        return picked[:3]
