"""单张图片端到端跑一遍：python -m scripts.run_one --image X.jpg"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_config            # noqa: E402
from src.pipeline import Pipeline             # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="单图质检报告生成")
    ap.add_argument("--image", required=True, help="图片路径")
    ap.add_argument("--provider", default=None, help="template | llm（缺省取 config.yaml）")
    ap.add_argument("--out", default=None, help="输出目录")
    ap.add_argument("--json", action="store_true", help="打印完整事实表 JSON")
    args = ap.parse_args()

    cfg = load_config()
    provider = args.provider or cfg["report"]["provider"]
    pipe = Pipeline(cfg, provider=provider)
    result = pipe.run(args.image)
    paths = pipe.save(result, args.out)

    facts, grading = result["facts"], result["grading"]
    print(f"图像       : {facts['image']['file']}  ({facts['image']['width']}×{facts['image']['height']})")
    print(f"检出缺陷   : {facts['total_count']} 处，面积占比 {facts['total_area_ratio'] * 100:.2f}%")
    for c in facts["by_class"]:
        print(f"  - {c['cls_zh']}({c['cls_en']}): {c['count']} 处，最高置信度 {c['max_conf']:.3f}")
    print(f"整图得分   : {grading['score']}")
    print(f"综合等级   : {grading['level']['label']}")
    print(f"处置建议   : {' | '.join(a['text'] for a in grading['actions'])}")
    print(f"低置信度   : {grading['low_conf_ids'] or '无'}")
    print(f"生成通道   : {result['provider']}（尝试 {result['attempts']} 次）")
    print(f"事实校验   : {'通过' if result['verification']['passed'] else '未通过 ' + json.dumps(result['verification'], ensure_ascii=False)}")
    print(f"报告       : {paths['md']}")
    print(f"事实表     : {paths['json']}")

    if args.json:
        print(json.dumps({"facts": facts, "grading": grading}, ensure_ascii=False, indent=2))

    return 0 if result["verification"]["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
