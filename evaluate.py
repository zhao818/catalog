#!/usr/bin/env python3
"""
资产价值评估器 — 对每条资产分析使用价值和外部替代方案

用法:
  python evaluate.py                  # 评估所有资产
  python evaluate.py --limit 10       # 只评估前 N 条
"""

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

import yaml

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_JSON = os.path.join(SCRIPT_DIR, "assets.json")
CONFIG_YAML = os.path.join(SCRIPT_DIR, "config.yaml")
EVAL_JSON = os.path.join(SCRIPT_DIR, "evaluation.json")

# ── Prompt ──────────────────────────────────────────────

EVAL_PROMPT = """你是代码资产审计员。评估以下资产的当前价值和状态。

## 资产信息
{asset_info}

## 评估标准
- 使用频率：是否核心管线？还是一锤子脚本？
- 外部替代：GitHub 上是否有更活跃/更全面的同类项目？
- 代码质量：功能是否完整？有无明显缺陷？
- 维护状态：是否还在用？依赖是否过时？

## 输出要求
只输出一个 JSON 对象（不要任何额外文字）：

{{
  "name": "资产名称",
  "grade": "core|active|needs_optimization|replaceable|deprecate",
  "reason": "30字以内的分级理由",
  "external_alternative": "GitHub上更好的替代项目名，没有就填null",
  "recommendation": "50字以内的具体建议"
}}

分级说明：
- core: 核心资产，高频使用，不可替代
- active: 正常使用中，可优化但不必替换
- needs_optimization: 能用但有明显短板，应改进
- replaceable: 功能正常但外部有更好的，建议迁移
- deprecate: 已被迭代/不再使用/有致命缺陷，建议废弃
"""


def load_config():
    with open(CONFIG_YAML, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_assets():
    with open(ASSETS_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def build_asset_info(asset: dict) -> str:
    """将一条资产转为 LLM 可读的摘要"""
    fields = {
        "名称": asset.get("name"),
        "类型": asset.get("type"),
        "简述": asset.get("summary"),
        "描述": asset.get("description"),
        "用途": asset.get("purpose"),
        "场景": asset.get("use_case"),
        "状态": asset.get("status"),
        "管线阶段": asset.get("pipeline_stage"),
        "标签": ", ".join(asset.get("tags", [])),
        "语言": asset.get("language"),
        "入口": asset.get("entry_file"),
        "最后修改": asset.get("last_modified"),
    }
    lines = [f"{k}: {v}" for k, v in fields.items() if v]
    return "\n".join(lines)


def call_llm(prompt: str, config: dict) -> dict:
    """调用 DeepSeek API"""
    llm_cfg = config.get("llm", {})
    api_key = os.environ.get(llm_cfg.get("api_key_env", "OPENAI_API_KEY"), "")
    endpoint = llm_cfg.get("endpoint", "https://api.deepseek.com/v1/chat/completions")
    model = llm_cfg.get("model", "deepseek-chat")

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是代码资产审计员。只输出 JSON。"},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": 300,
        "temperature": 0.1,
    }

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    raw = body["choices"][0]["message"]["content"].strip()
    json_match = re.search(r"\{.*\}", raw, re.DOTALL)
    if json_match:
        return json.loads(json_match.group(0))
    return {}


def evaluate_assets(assets: list[dict], config: dict, limit: int = 0) -> list[dict]:
    """逐条评估资产"""
    results = []
    total = len(assets) if limit == 0 else min(limit, len(assets))

    for i, asset in enumerate(assets[:total]):
        name = asset.get("name", "unknown")
        print(f"  [{i+1}/{total}] 评估: {name}")
        info = build_asset_info(asset)
        prompt = EVAL_PROMPT.format(asset_info=info)

        try:
            result = call_llm(prompt, config)
            result.setdefault("name", name)
            result.setdefault("grade", "active")
            result.setdefault("reason", "评估失败")
            result.setdefault("external_alternative", None)
            result.setdefault("recommendation", "")
            results.append(result)
        except Exception as e:
            print(f"    ⚠️ 失败: {e}")
            results.append({
                "name": name,
                "grade": "active",
                "reason": f"API错误: {str(e)[:30]}",
                "external_alternative": None,
                "recommendation": "",
            })

        # 避免触发 API 限流
        time.sleep(0.3)

    return results


def main():
    import argparse
    parser = argparse.ArgumentParser(description="资产价值评估器")
    parser.add_argument("--limit", "-n", type=int, default=0, help="只评估前 N 条")
    args = parser.parse_args()

    print("📊 资产价值评估器\n")
    config = load_config()
    assets = load_assets()
    print(f"  加载 {len(assets)} 条资产\n")

    results = evaluate_assets(assets, config, args.limit)

    # 保存结果
    with open(EVAL_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    # 统计
    from collections import Counter
    grades = Counter(r["grade"] for r in results)
    print(f"\n✅ 评估完成，保存到 {EVAL_JSON}")
    print(f"   等级分布:")
    labels = {"core": "🟢核心", "active": "🟡活跃", "needs_optimization": "🔵需优化",
              "replaceable": "🟠可替代", "deprecate": "🔴准备废弃"}
    for g, c in grades.most_common():
        print(f"     {labels.get(g, g)}: {c}")


if __name__ == "__main__":
    main()
