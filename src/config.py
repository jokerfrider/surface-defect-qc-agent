"""配置加载：config.yaml 与 rules.yaml 统一从这里读，避免各脚本各写一套路径。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]          # agent/
DEFAULT_CONFIG = ROOT / "config.yaml"
DEFAULT_RULES = ROOT / "rules.yaml"


def load_dotenv(path: str | Path = ROOT / ".env") -> None:
    """读取 .env（KEY=VALUE），只补充未设置的环境变量，避免覆盖系统配置。"""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _load_yaml(path: str | Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} 不是合法的 YAML 映射")
    return data


def _resolve_project_path(value: str | Path) -> str:
    """相对路径统一以程序根目录为基准，避免受启动时工作目录影响。"""
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return str(path.resolve())


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    load_dotenv()
    cfg = _load_yaml(path or DEFAULT_CONFIG)
    paths = cfg.get("paths", {})
    for key in ("weights", "val_images", "out"):
        if paths.get(key):
            paths[key] = _resolve_project_path(paths[key])
    return cfg


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    return _load_yaml(path or DEFAULT_RULES)


def out_dir(cfg: dict[str, Any]) -> Path:
    p = Path(cfg["paths"]["out"])
    p.mkdir(parents=True, exist_ok=True)
    return p
