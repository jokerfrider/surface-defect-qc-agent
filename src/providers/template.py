"""模板填空通道：题目要求的对照基线（模板 + 规则脚本，零模型发挥）。"""
from __future__ import annotations

from typing import Any

from ..report import render_template
from .base import ReportProvider


class TemplateProvider(ReportProvider):
    name = "template"

    def generate(
        self,
        facts: dict[str, Any],
        grading: dict[str, Any],
        cfg: dict[str, Any],
        feedback: str | None = None,
    ) -> str:
        return render_template(facts, grading, cfg)
