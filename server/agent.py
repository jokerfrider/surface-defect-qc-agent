"""智能体编排：DeepSeek tool-calling 驱动四个工具；失败时回退确定性流水线。"""
from __future__ import annotations

import json
import os
import time
from typing import Any

import requests

from src.config import load_config
from server.tools import QCTools

CFG = load_config()
LLM = CFG["llm"]
API_KEY = os.environ.get(LLM.get("api_key_env", "DEEPSEEK_API_KEY"), "")

SYSTEM_PROMPT = """你是热轧带钢表面质检报告生成智能体。你的职责是编排工具、把结论说清楚，不得自己计算或编造任何数字。

必须遵守：
1. 依次调用 detect_defects → grade_defects → render_report → verify_report，不得跳步。
2. 数字、等级、处置建议只能来自工具返回结果；不得修改、不得四舍五入、不得新增。
3. 若 verify_report 返回 passed=false，换一次通道（render_report 的 channel 用另一个值）重试，最多重试一次。
4. 全部通过后，用 3–5 句中文向质检员说明：检出了什么、定级是什么、为什么、下一步怎么做。不要重复整份报告。
5. 不要输出 JSON，不要解释工具调用过程。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "detect_defects",
            "description": "对当前图片运行 YOLOv8n 缺陷检测，返回缺陷总数、按类别统计与面积占比。必须先调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grade_defects",
            "description": "根据检测事实运行规则引擎，返回整图得分、等级、是否需复核与处置建议。必须在 detect_defects 之后调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_report",
            "description": "生成四节结构质检报告。channel=template 为确定性模板，channel=llm 为大模型通道。",
            "parameters": {
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "enum": ["template", "llm"], "description": "报告通道"}
                },
                "required": ["channel"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_report",
            "description": "校验报告的数字、等级与越权建议，返回 passed 及各项结果。必须在 render_report 之后调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


def _emit(session, kind: str, name: str, detail: str = "", status: str = "ok",
          ms: int | None = None) -> None:
    session.event(kind, name, detail, status, ms)


def _chat(messages: list[dict[str, Any]]) -> dict[str, Any]:
    if not API_KEY:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY")
    url = LLM["base_url"].rstrip("/") + "/chat/completions"
    last: Exception | None = None
    for attempt in range(2):
        try:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": LLM["model"],
                    "messages": messages,
                    "tools": TOOLS,
                    "tool_choice": "auto",
                    "temperature": 0.1,
                    "max_tokens": 900,
                },
                timeout=float(LLM.get("timeout", 60)),
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last = exc
            time.sleep(1.5)
    raise RuntimeError(f"调用大模型失败：{last}")


def run_agent(session, tools: QCTools) -> None:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"请为图片 {session.image_path.name} 生成质检报告，并给出面向质检员的结论。"},
    ]
    _emit(session, "agent", "开始编排", "DeepSeek 作为编排者，工具负责检测与判定")

    for step in range(8):
        data = _chat(messages)
        msg = data["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            content = (msg.get("content") or "").strip()
            if content:
                session.final_text = content
                session.trace.append({"step": step + 1, "final": content})
                _emit(session, "final", "生成结论", content[:160])
            break

        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}

            started = time.time()
            _emit(session, "tool", name, _arg_text(args), "running")
            try:
                if name == "detect_defects":
                    result = tools.detect(session)
                elif name == "grade_defects":
                    result = tools.grade(session)
                elif name == "render_report":
                    result = tools.render(session, args.get("channel", session.channel))
                elif name == "verify_report":
                    result = tools.verify(session)
                else:
                    raise RuntimeError(f"未知工具 {name}")
                status = "ok"
            except Exception as exc:  # 工具失败交回模型决策，同时记录
                result = {"error": str(exc)}
                status = "error"
            spent = int((time.time() - started) * 1000)
            _emit(session, "tool_result", name, _result_text(name, result), status, spent)
            session.trace.append({"step": step + 1, "tool": name, "args": args, "result": result,
                                  "ms": spent, "status": status})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    # 兜底闸门：无论模型是否自觉，报告必须存在且校验通过
    if session.report is None:
        raise RuntimeError("智能体未生成报告")
    if session.verification is None:
        _emit(session, "guard", "强制校验", "智能体未调用 verify，服务端补一次")
        tools.verify(session)
    if not session.verification or not session.verification.get("passed"):
        raise RuntimeError("报告未通过校验")


def run_pipeline(session, tools: QCTools, channel: str | None = None) -> None:
    channel = channel or session.channel
    _emit(session, "pipeline", "确定性流水线", "按固定顺序执行四个工具")
    for name, fn in (
        ("detect_defects", lambda: tools.detect(session)),
        ("grade_defects", lambda: tools.grade(session)),
        ("render_report", lambda: tools.render(session, channel)),
        ("verify_report", lambda: tools.verify(session)),
    ):
        started = time.time()
        _emit(session, "tool", name, "running" if False else "", "running")
        result = fn()
        spent = int((time.time() - started) * 1000)
        _emit(session, "tool_result", name, _result_text(name, result), "ok", spent)
        session.trace.append({"tool": name, "result": result, "ms": spent})


def _arg_text(args: dict[str, Any]) -> str:
    return "、".join(f"{k}={v}" for k, v in args.items()) if args else ""


def _result_text(name: str, result: dict[str, Any]) -> str:
    if "error" in result:
        return f"失败：{result['error']}"
    if name == "detect_defects":
        return f"检出 {result.get('total_count')} 处，面积 {result.get('total_area_pct')}%"
    if name == "grade_defects":
        return f"{result.get('level')}（{result.get('score')} 分）"
    if name == "render_report":
        return f"{result.get('provider')} 通道，{result.get('chars')} 字"
    if name == "verify_report":
        return "通过" if result.get("passed") else f"未通过：{result.get('mismatch_count')} 处数字不一致"
    return json.dumps(result, ensure_ascii=False)[:120]
