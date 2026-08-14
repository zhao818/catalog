#!/usr/bin/env python3
"""Test top NVIDIA NIM free models and filter working ones."""

import os
import openai
from dotenv import load_dotenv

load_dotenv()

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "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")

# Top models from freellm.net ranking (2026-07-07)
TOP_MODELS = [
    # Tier 1: Score 80+
    ("z-ai/glm-5.2", "1.0M ctx, 推理", 97),
    ("minimaxai/minimax-m3", "1.0M ctx, 文本/图像/视频/推理", 90),
    ("deepseek-ai/deepseek-v4-pro", "1.0M ctx, 推理", 87),
    ("deepseek-ai/deepseek-v4-flash", "1.0M ctx, 推理/快", 84),
    ("moonshotai/kimi-k2.6", "262K ctx, 文本/图像/视频/推理", 84),
    ("minimaxai/minimax-m2.7", "205K ctx, 推理", 78),
    ("stepfun-ai/step-3.7-flash", "256K ctx, 文本/图像/推理", 77),
    ("qwen/qwen3.5-397b-a17b", "256K ctx, 文本/图像/视频/音频/推理", 72),
    ("qwen/qwen3.5-122b-a10b", "262K ctx, 文本/图像/视频/音频/推理", 72),
    ("stepfun-ai/step-3.5-flash", "262K ctx, 推理", 65),
    # Tier 2: Score 50-65
    ("01-ai/yi-large", "131K ctx, 文本", 61),
    ("meta/codellama-70b", "131K ctx, 编程", 61),
    ("nvidia/llama3-chatqa-1.5-70b", "131K ctx, 问答", 61),
    ("writer/palmyra-fin-70b-32k", "131K ctx, 金融", 61),
    ("writer/palmyra-med-70b", "131K ctx, 医疗", 61),
    ("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", "256K ctx, 多模态/推理", 60),
    ("nvidia/nemotron-3-super-120b-a12b", "262K ctx, 推理", 58),
    ("ibm/granite-34b-code-instruct", "131K ctx, 编程", 57),
    ("nvidia/llama-3.1-nemotron-ultra-253b-v1", "131K ctx, 推理", 57),
    ("mistralai/mistral-large-3-675b-instruct-2512", "8K ctx", 55),
    ("nvidia/nemotron-3-ultra-550b-a55b", "1.0M ctx, 推理", 55),
    ("openai/gpt-oss-120b", "131K ctx, 推理", 53),
    ("nvidia/llama-3.3-nemotron-super-49b-v1.5", "131K ctx, 推理", 49),
    ("openai/gpt-oss-20b", "131K ctx, 推理", 46),
]

client = openai.OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=NVIDIA_API_KEY,
    timeout=30.0,
)

def test_model(model_id: str) -> tuple[bool, str]:
    """Test a single model. Returns (success, error_msg)."""
    try:
        resp = client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=10,
            temperature=0.1,
        )
        return True, resp.choices[0].message.content[:50]
    except Exception as e:
        return False, str(e)[:100]

def main():
    print(f"Testing {len(TOP_MODELS)} NVIDIA NIM models...\n")
    working = []
    failed = []
    
    for i, (model_id, desc, score) in enumerate(TOP_MODELS, 1):
        print(f"[{i:2d}/{len(TOP_MODELS)}] {model_id:<55s} (Score: {score})", end=" ... ", flush=True)
        ok, msg = test_model(model_id)
        if ok:
            working.append((model_id, desc, score))
            print(f"✅ {msg}")
        else:
            failed.append((model_id, desc, score, msg))
            print(f"❌ {msg}")
    
    print(f"\n{'='*60}")
    print(f"✅ Working: {len(working)}")
    print(f"❌ Failed:  {len(failed)}")
    
    if working:
        print(f"\n=== WORKING MODELS (Top {len(working)}) ===")
        for model_id, desc, score in working:
            print(f'    "{model_id}",  # {desc} (Score: {score})')
    
    if failed:
        print(f"\n=== FAILED MODELS ===")
        for model_id, desc, score, err in failed:
            print(f"    {model_id:<55s} Score: {score} | {err}")

    return working

if __name__ == "__main__":
    main()