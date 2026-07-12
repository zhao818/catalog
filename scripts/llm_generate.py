"""
统一 LLM 生成接口 — 封装 multi_llm_client，提供：
- generate_text()      普通文本
- generate_json()      强制 JSON（带 schema 校验 + 自动修复）
- generate_stream()    流式文本
- chat()               完整对话（兼容 OpenAI 格式）

所有函数自动按优先级降级：NVIDIA免费 → SiliconFlow → DeepSeek → Ollama
"""
import json
import re
from typing import Any, Dict, Generator, List, Optional, Union

from multi_llm_client import get_client, MultiLLMClient

_client: Optional[MultiLLMClient] = None


def _get_client() -> MultiLLMClient:
    global _client
    if _client is None:
        _client = get_client()
    return _client


# ──────────────────────────────────────────────
# 核心生成函数
# ──────────────────────────────────────────────

def generate_text(
    prompt: str,
    system: str = "You are a helpful assistant.",
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    **kwargs,
) -> str:
    """单轮文本生成"""
    client = _get_client()
    resp = client.chat(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=False,
        **kwargs,
    )
    return resp.choices[0].message.content or ""


def generate_stream(
    prompt: str,
    system: str = "You are a helpful assistant.",
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    **kwargs,
) -> Generator[str, None, None]:
    """流式文本生成"""
    client = _get_client()
    for chunk in client.chat(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
        **kwargs,
    ):
        yield chunk


def generate_json(
    prompt: str,
    schema: Optional[Dict] = None,
    system: str = "You are a helpful assistant that outputs valid JSON only.",
    model: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 4096,
    max_retries: int = 2,
    **kwargs,
) -> Dict:
    """
    强制 JSON 生成 — 带 schema 校验 + 自动修复 + 重试
    """
    client = _get_client()

    # 构造带 schema 提示的 system prompt
    sys_prompt = system
    if schema:
        sys_prompt += f"\n\n必须严格遵守以下 JSON Schema：\n{json.dumps(schema, ensure_ascii=False)}"

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            resp = client.chat(
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": prompt},
                ],
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=False,
                **kwargs,
            )
            content = resp.choices[0].message.content or ""
            return _parse_json_strict(content, schema)
        except Exception as e:
            last_err = e
            if attempt < max_retries:
                # 追加错误反馈再试一次
                prompt = f"{prompt}\n\n【上次输出解析失败】\n错误: {e}\n请修正输出纯 JSON，不要任何额外文本。"
                continue
            raise RuntimeError(f"JSON 生成失败 ({max_retries+1} 次重试): {last_err}")

    raise RuntimeError(f"JSON 生成失败: {last_err}")


# ──────────────────────────────────────────────
# JSON 解析与修复（内部）
# ──────────────────────────────────────────────

def _parse_json_strict(text: str, schema: Optional[Dict] = None) -> Dict:
    """严格解析 JSON，失败抛异常"""
    # 1. 去代码块
    clean = re.sub(r"^```(?:json)?\s*\n?", "", text.strip())
    clean = re.sub(r"\n?```\s*$", "", clean)

    # 2. 找最外层 {}
    brace_start = clean.find("{")
    brace_end = clean.rfind("}")
    if brace_start >= 0 and brace_end > brace_start:
        clean = clean[brace_start:brace_end + 1]

    # 3. 解析
    try:
        data = json.loads(clean)
    except json.JSONDecodeError as e:
        # 常见自动修复
        for fix in [
            lambda s: s.replace("\\n", "\n").replace("\\t", "\t"),
            lambda s: re.sub(r",\s*([}\]])", r"\1", s),           # 尾随逗号
            lambda s: re.sub(r"([{,])\s*(\w+)\s*:", r'\1"\2":', s), # 无引号键
        ]:
            try:
                data = json.loads(fix(clean))
                break
            except json.JSONDecodeError:
                continue
        else:
            raise ValueError(f"JSON 解析失败: {e}\n原文: {text[:300]}")

    # 4. Schema 校验（可选，轻量）
    if schema:
        _validate_schema(data, schema)

    return data


def _validate_schema(data: Dict, schema: Dict) -> None:
    """极简 schema 校验：只检查 required 字段存在"""
    required = schema.get("required", [])
    for field in required:
        if field not in data:
            raise ValueError(f"缺少必填字段: {field}")


# ──────────────────────────────────────────────
# 兼容 OpenAI 完整 chat 接口（转发给 multi_llm_client）
# ──────────────────────────────────────────────

def chat(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    stream: bool = False,
    **kwargs,
):
    """完全兼容 openai.ChatCompletion.create 的参数"""
    return _get_client().chat(
        messages=messages,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=stream,
        **kwargs,
    )


# ──────────────────────────────────────────────
# 常用 Schema 预定义
# ──────────────────────────────────────────────

ARTICLE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "maxLength": 9},
        "digest": {"type": "string", "maxLength": 17},
        "body": {"type": "string"},
    },
    "required": ["title", "digest", "body"],
}

TOPIC_ANGLES_SCHEMA = {
    "type": "object",
    "properties": {
        "angles": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["title", "reason"],
            },
        }
    },
    "required": ["angles"],
}

LITERATURE_SCHEMA = {
    "type": "object",
    "properties": {
        "references": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["文献", "修正", "补充", "建议"]},
                    "content": {"type": "string"},
                },
                "required": ["type", "content"],
            },
        }
    },
    "required": ["references"],
}


if __name__ == "__main__":
    # 快速自测
    print("=== 文本生成 ===")
    print(generate_text("用 Python 写个快速排序", max_tokens=200))

    print("\n=== JSON 生成 (文章) ===")
    print(json.dumps(generate_json(
        "生成一篇关于 AI 编程提效的文章",
        schema=ARTICLE_SCHEMA,
        max_tokens=500,
    ), ensure_ascii=False, indent=2))

    print("\n=== 流式 ===")
    for chunk in generate_stream("写一首关于 AI 的短诗", max_tokens=100):
        print(chunk, end="", flush=True)
    print()