"""报告生成器接口：模板与 LLM 实现同一契约，评测时可以互换。"""
from __future__ import annotations

from typing import Any


class ReportProvider:
    name = "base"

    def generate(
        self,
        facts: dict[str, Any],
        grading: dict[str, Any],
        cfg: dict[str, Any],
        feedback: str | None = None,
    ) -> str:
        raise NotImplementedError
