"""Provider 工厂：按名字取实现，评测脚本与 CLI 共用。"""
from __future__ import annotations

from .base import ReportProvider
from .llm import LLMProvider
from .template import TemplateProvider

_REGISTRY = {"template": TemplateProvider, "llm": LLMProvider}


def get_provider(name: str) -> ReportProvider:
    if name not in _REGISTRY:
        raise ValueError(f"未知 provider：{name}，可选 {sorted(_REGISTRY)}")
    return _REGISTRY[name]()
