"""大模型通道：只做"把事实说成人话"，数值与结论均来自规则引擎。

生成后由 report.verify_report 做数字回查；不通过则带反馈重试一次。
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

import requests

from .base import ReportProvider

SYSTEM_PROMPT = """你是热轧带钢表面质检报告的语言组织助手。你会收到一份 JSON 事实表，包含检测结果和规则引擎已经判定好的等级与处置建议。

必须遵守：
1. 只能使用 JSON 中出现的数字，禁止计算、禁止改写数量级、禁止编造任何数值。百分比由 area_ratio 乘 100 保留两位小数得到，这是唯一允许的换算。
2. 等级与处置建议已经判定，不得改判，不得新增、删减或替换建议内容。
3. 表格列只能使用 JSON 中已有的字段（如 xyxy、w、h、center、area_px、area_ratio、conf），不得新增派生列或自行计算宽高、中心点、等级上限等 JSON 中没有的数字。
4. 按以下 Markdown 结构输出：一级标题；"## 一、检测结果汇总"（含类别汇总表与检测明细表）；"## 二、定级依据"；"## 三、处置建议"（逐条转述 actions 的 text）；"## 四、复核提示"。
5. 数值照抄 JSON 原文：JSON 里给几位小数就写几位，不要四舍五入、不要取整；百分比 = area_ratio×100 保留两位小数。
6. 若 review_required 为 true，在第四节逐个列出 low_conf_ids 中的编号、类别与置信度。
7. 直接输出报告正文，不要解释你的过程，不要输出 JSON。"""


def build_user_prompt(facts: dict[str, Any], grading: dict[str, Any]) -> str:
    payload = {
        "image": facts["image"],
        "model": facts["model"],
        "total_count": facts["total_count"],
        "total_area_ratio": facts["total_area_ratio"],
        "by_class": facts["by_class"],
        "detections": facts["detections"],
        "grading": {
            "score": grading["score"],
            "level": grading["level"],
            "levels": grading.get("levels", []),
            "effective_count": grading["effective_count"],
            "count_boost": grading["count_boost"],
            "review_required": grading["review_required"],
            "low_conf_ids": grading["low_conf_ids"],
            "actions": grading["actions"],
            "trace": grading["trace"],
        },
    }
    return "事实表如下：\n```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```"


class LLMProvider(ReportProvider):
    name = "llm"

    def generate(
        self,
        facts: dict[str, Any],
        grading: dict[str, Any],
        cfg: dict[str, Any],
        feedback: str | None = None,
    ) -> str:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(facts, grading)},
        ]
        if feedback:
            messages.append(
                {
                    "role": "user",
                    "content": "上一版报告未通过校验，问题如下：\n" + feedback + "\n请严格按事实表重写完整报告。",
                }
            )
        return self._chat(messages, cfg)

    # ------------------------------------------------------------------
    def _post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str] | None = None,
                   timeout: float = 60) -> dict[str, Any]:
        """带退避重试的 POST，网络抖动/连接被重置时不再让整批任务崩掉。"""
        last: Exception | None = None
        for attempt in range(1, 4):
            try:
                resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError) as exc:
                last = exc
                if attempt < 3:
                    time.sleep(2 * attempt)
        raise RuntimeError(f"调用大模型接口失败（已重试 3 次）：{last}")

    def _chat(self, messages: list[dict[str, str]], cfg: dict[str, Any]) -> str:
        llm = cfg["llm"]
        backend = llm.get("backend", "openai_compatible")
        timeout = float(llm.get("timeout", 60))

        if backend == "ollama":
            url = llm.get("base_url", "http://localhost:11434").rstrip("/") + "/api/chat"
            data = self._post_json(
                url,
                {
                    "model": llm["model"],
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": float(llm.get("temperature", 0.2))},
                },
                timeout=timeout,
            )
            return data["message"]["content"].strip()

        key_env = llm.get("api_key_env", "DEEPSEEK_API_KEY")
        key = os.environ.get(key_env)
        if not key:
            raise RuntimeError(
                f"未找到环境变量 {key_env}。请先设置 API key，或把 config.yaml 的 report.provider 改回 template。"
            )
        url = llm["base_url"].rstrip("/") + "/chat/completions"
        data = self._post_json(
            url,
            {
                "model": llm["model"],
                "messages": messages,
                "temperature": float(llm.get("temperature", 0.2)),
                "stream": False,
            },
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            timeout=timeout,
        )
        return data["choices"][0]["message"]["content"].strip()
