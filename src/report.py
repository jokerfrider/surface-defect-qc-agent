"""报告渲染与生成后校验。

两条通道共用同一份 facts：
- template：纯模板填空，题目要求的"模板填空 + 规则脚本"基线；
- llm：只把 facts 交给大模型措辞，生成后做数字回查与越权检查。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

NUM_RE = re.compile(r"-?\d+(?:\.\d+)?%?")


def _pct(x: float) -> str:
    return f"{x * 100:.2f}%"


def _f(x: float, n: int = 3) -> str:
    return f"{x:.{n}f}"


def render_template(facts: dict[str, Any], grading: dict[str, Any], cfg: dict[str, Any]) -> str:
    img = facts["image"]
    level = grading["level"]
    stamp = datetime.fromisoformat(facts["generated_at"])
    report_id = f"QC-{stamp:%Y%m%d-%H%M}-{img['file'].rsplit('.', 1)[0]}"

    lines: list[str] = [
        "# 表面缺陷质检报告",
        "",
        f"| 项目 | 内容 |",
        f"|---|---|",
        f"| 报告编号 | {report_id} |",
        f"| 检测图像 | {img['file']} |",
        f"| 图像尺寸 | {img['width']} × {img['height']} px |",
        f"| 检测模型 | {facts['model']['weights']}（置信度阈值 {_f(facts['model']['conf'], 2)}） |",
        f"| 产线 | {cfg['report']['line_name']} |",
        f"| 生成时间 | {facts['generated_at']} |",
        "",
        "## 一、检测结果汇总",
        "",
    ]

    if facts["total_count"] == 0:
        lines.append("本张图像未检出表面缺陷。")
        lines.append("")
    else:
        lines.append(
            f"共检出 **{facts['total_count']}** 处缺陷，缺陷面积合计占整图 **{_pct(facts['total_area_ratio'])}**。"
        )
        lines += [
            "",
            "| 缺陷类别 | 数量 | 最高置信度 | 平均置信度 | 面积占比 |",
            "|---|---|---|---|---|",
        ]
        for c in facts["by_class"]:
            lines.append(
                f"| {c['cls_zh']}（{c['cls_en']}） | {c['count']} | {_f(c['max_conf'])} | "
                f"{_f(c['mean_conf'])} | {_pct(c['area_ratio'])} |"
            )
        lines += [
            "",
            "| 编号 | 类别 | 置信度 | 边界框 (x1, y1, x2, y2) | 面积占比 |",
            "|---|---|---|---|---|",
        ]
        for d in facts["detections"]:
            lines.append(
                f"| {d['id']} | {d['cls_zh']} | {_f(d['conf'])} | "
                f"({d['xyxy'][0]}, {d['xyxy'][1]}, {d['xyxy'][2]}, {d['xyxy'][3]}) | {_pct(d['area_ratio'])} |"
            )
        lines.append("")

    lines += [
        "## 二、定级依据",
        "",
        "判定规则：单处得分 = 风险权重 × 面积档位系数；整图得分 = 最高单处得分 + "
        f"{_f(grading['rule_params']['count_boost_per_extra'], 1)} × (有效缺陷数 − 1)，加成上限 "
        f"{_f(grading['rule_params']['boost_max'], 1)}。",
        "",
    ]

    effective = [t for t in grading["trace"] if t["effective"]]
    if effective:
        top = max(effective, key=lambda t: t["score"])
        lines.append(
            f"本次风险最高项为 {top['cls_zh']}（风险权重 {top['risk']}），"
            f"面积档位为{top['bucket_label']}（系数 {top['factor']}），单处得分 {_f(top['score'], 1)}；"
            f"参与定级的缺陷 {grading['effective_count']} 处，计数加成 {_f(grading['count_boost'], 1)}；"
            f"整图得分 {_f(grading['score'], 1)}。"
        )
    elif grading["trace"]:
        lines.append(
            f"共检出 {facts['total_count']} 处缺陷，但置信度均低于 "
            f"{_f(grading['rule_params']['review_below_conf'], 2)}，按规则不参与定级，需人工复核确认。"
        )
    else:
        lines.append("本次未检出缺陷，无需定级。")

    lines += [
        "",
        f"**综合等级：{level['label']}**"
        + (f"（{level['code']} 级）" if level["code"] >= 0 else "（低置信度缺陷，需人工确认）"),
        "",
        "## 三、处置建议",
        "",
    ]
    for i, a in enumerate(grading["actions"], 1):
        lines.append(f"{i}. {a['text']}")
    lines.append("")

    lines.append("## 四、复核提示")
    lines.append("")
    if grading["low_conf_ids"]:
        detail = "、".join(
            f"{t['id']}（{t['cls_zh']}，置信度 {_f(t['conf'])}）"
            for t in grading["trace"]
            if not t["effective"]
        )
        lines.append(f"以下检测置信度低于 {_f(grading['rule_params']['review_below_conf'], 2)}，仅作疑似缺陷提示，不参与定级：{detail}。")
    else:
        lines.append("本次检测无低置信度疑似项，无需额外人工复核。")
    lines.append("")

    return "\n".join(lines)


# ----------------------------------------------------------------------
def extract_numbers(text: str) -> list[str]:
    return NUM_RE.findall(text)


def _allowed_values(facts: dict[str, Any], grading: dict[str, Any]) -> set[float]:
    vals: set[float] = set()

    def add(x: Any) -> None:
        try:
            vals.add(round(float(x), 4))
        except (TypeError, ValueError):
            pass

    add(facts["total_count"])
    add(facts["image"]["width"])
    add(facts["image"]["height"])
    add(facts["model"]["conf"])
    add(facts["model"].get("iou"))
    add(facts["model"].get("imgsz"))
    add(facts["total_area_ratio"])
    add(facts["total_area_ratio"] * 100)
    add(grading["score"])
    add(grading["count_boost"])
    add(grading["effective_count"])
    add(grading["level"]["code"])
    add(grading["rule_params"]["count_boost_per_extra"])
    add(grading["rule_params"]["boost_max"])
    add(grading["rule_params"]["review_below_conf"])

    for c in facts["by_class"]:
        add(c["count"])
        add(c["max_conf"])
        add(c["mean_conf"])
        add(c["area_ratio"])
        add(c["area_ratio"] * 100)
        add(c["max_single_ratio"])
        add(c["max_single_ratio"] * 100)

    for d in facts["detections"]:
        add(d["conf"])
        add(d["area_ratio"])
        add(d["area_ratio"] * 100)
        add(d["area_px"])
        add(d.get("w"))
        add(d.get("h"))
        for v in d["xyxy"]:
            add(v)
        for v in d.get("center", ()):
            add(v)

    for t in grading["trace"]:
        add(t["conf"])
        add(t["risk"])
        add(t["factor"])
        add(t["score"])
        add(t["area_ratio"])
        add(t["area_ratio"] * 100)

    for lv in grading.get("levels", []):
        add(lv["code"])
        add(lv["max_score"])

    return vals


def verify_report(text: str, facts: dict[str, Any], grading: dict[str, Any]) -> dict[str, Any]:
    """数字回查 + 越权检查。正文从"## 一、"开始，避免把报告编号和日期算进去。"""
    body = text.split("## 一、", 1)[-1]
    body = re.sub(r"(?m)^#+.*$", "", body)                  # 去掉小节标题
    body = re.sub(r"(?m)^\s*\d+\.\s", "", body)             # 去掉有序列表序号
    body = re.sub(r"(?m)^判定规则：.*$", "", body)          # 规则说明里的常量/公式不是本次事实
    body = re.sub(r"\(x1, y1, x2, y2\)", "", body)          # 表头坐标字段名不是数值
    body = re.sub(r"\bD\d+\b", "", body)                    # 检测编号 D1/D2… 不是数值事实
    body = re.sub(r"\(?\b[A-Z]{2,}-[A-Za-z0-9_-]+\b\)?", "", body)  # 处置代码 CLS-crazing-3 / DEF-4
    body = re.sub(r"[\w\u4e00-\u9fa5.\\/-]+\.(?:jpg|jpeg|png|bmp)", "", body, flags=re.I)  # 文件名里的编号不是数字事实
    allowed = _allowed_values(facts, grading)

    mismatches: list[dict[str, str]] = []
    for tok in extract_numbers(body):
        raw = tok.rstrip("%")
        try:
            v = float(raw)
        except ValueError:
            continue
        if not any(abs(v - a) <= 0.011 for a in allowed):
            mismatches.append({"token": tok})

    forbidden = ("停线", "报废", "退货", "扣款", "更换供应商", "解除合同")
    allowed_text = " ".join(a["text"] for a in grading["actions"])
    overreach = [w for w in forbidden if w in body and w not in allowed_text]

    labels = [lv["label"] for lv in grading.get("levels", [])] or [grading["level"]["label"]]
    m = re.search(
        r"(?:综合等级|定级结果|判定等级|评定等级|判定结果|最终等级|对应等级|等级评定)[：:为]?\s*\**\s*([^\s*（(，,]+)",
        body,
    )
    if m:
        g = m.group(1).strip().strip("「」“”\"'《》")
        line = body[m.start(): body.find("\n", m.start()) if body.find("\n", m.start()) > 0 else len(body)]
        present = [lb for lb in labels if lb in line]
        if grading["level"]["label"] in present:
            level_ok = True
        elif present:                        # 等级行里出现了别的等级名，判为改判
            level_ok = False
        elif re.fullmatch(r"-?\d+", g):       # 只写了编码：「判定等级：3（严重）」
            level_ok = int(g) == int(grading["level"]["code"])
        else:
            level_ok = g == grading["level"]["label"]
    else:                                    # 标题被同义改写时，用等级编码兜底，比关键词更可靠
        mc = re.search(r"等级(?:编码|代码)\s*[:：]?\s*(-?\d+)", body)
        if mc:
            level_ok = int(mc.group(1)) == int(grading["level"]["code"])
        else:
            level_ok = grading["level"]["label"] in body

    return {
        "numbers_ok": not mismatches,
        "mismatches": mismatches,
        "actions_ok": not overreach,
        "overreach": overreach,
        "level_ok": level_ok,
        "passed": (not mismatches) and (not overreach) and level_ok,
    }
