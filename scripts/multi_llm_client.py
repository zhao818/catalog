import os
import re
import json
import math
import httpx
import openai
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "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")


# ═══════════════════════════════════════════════════════════════
# SmartCrusher — Headroom-inspired context compression
# ═══════════════════════════════════════════════════════════════

@dataclass
class CrusherConfig:
    """压缩配置"""
    first_n: int = 8
    last_n: int = 5
    max_tokens: int = 65536
    min_json_tokens: int = 500
    stats_inline: bool = True
    preserve_error: bool = True


class SmartCrusher:
    """Statistical compression for structured content (JSON / tool outputs / logs).

    灵感来自 Headroom (https://github.com/chopratejas/headroom) 的 SmartCrusher:
    - 保留前 N 项（上下文头部）
    - 保留后 N 项（时效性）
    - 保留异常项（error/fatal/exception）
    - 可选只保留与 query 相关的行
    - 统计摘要替换被压缩的内容
    """

    def __init__(self, config: Optional[CrusherConfig] = None):
        self.config = config or CrusherConfig()

    def compress(self, content: str, query: str = "") -> Tuple[str, int]:
        """压缩文本，返回 (压缩后文本, 节省的字符数)"""
        original_len = len(content)

        stripped = content.strip()
        if not stripped:
            return content, 0

        is_json = False
        try:
            parsed = json.loads(stripped)
            is_json = True
        except (json.JSONDecodeError, ValueError):
            parsed = None

        if isinstance(parsed, list):
            return self._compress_list(parsed, query, original_len)
        elif isinstance(parsed, dict):
            return self._compress_dict(parsed, query, original_len)

        lines = stripped.splitlines()
        if len(lines) < 10:
            return content, 0

        return self._compress_lines(lines, query, original_len)

    def _compress_list(self, data: list, query: str, original_len: int) -> Tuple[str, int]:
        if len(data) <= self.config.first_n + self.config.last_n + 2:
            return json.dumps(data, ensure_ascii=False), 0

        cfg = self.config
        kept = []

        seen_indices = set()

        for i in range(min(cfg.first_n, len(data))):
            kept.append((i, data[i]))
            seen_indices.add(i)

        if cfg.preserve_error:
            for i, item in enumerate(data):
                if i in seen_indices:
                    continue
                if isinstance(item, dict):
                    level = str(item.get("level", "")).lower()
                    msg = str(item.get("message", "") + str(item.get("error_code", ""))).lower()
                    if any(k in msg for k in ["fatal", "error", "exception", "fail", "critical"]) or level in ["fatal", "error"]:
                        kept.append((i, item))
                        seen_indices.add(i)

        if query:
            q_lower = query.lower()
            q_words = set(q_lower.split())
            for i, item in enumerate(data):
                if i in seen_indices:
                    continue
                text = json.dumps(item, ensure_ascii=False).lower()
                if q_lower in text or any(w in text for w in q_words):
                    kept.append((i, item))
                    seen_indices.add(i)

        remaining = len(data) - len(seen_indices)
        for i in range(max(0, len(data) - cfg.last_n), len(data)):
            if i not in seen_indices and remaining > 0:
                kept.append((i, data[i]))
                seen_indices.add(i)
                remaining -= 1

        kept.sort(key=lambda x: x[0])

        summary = {
            "_crusher_summary": {
                "total": len(data),
                "kept": len(kept),
                "compressed": len(data) - len(kept),
                "compression_pct": round((1 - len(kept) / len(data)) * 100, 1),
            }
        }

        result_list = [item for _, item in kept]
        compressed = json.dumps(summary, ensure_ascii=False) + "\n" + json.dumps(result_list, ensure_ascii=False)
        saved = original_len - len(compressed)
        return compressed, max(0, saved)

    def _compress_dict(self, data: dict, query: str, original_len: int) -> Tuple[str, int]:
        for key in list(data.keys()):
            val = data[key]
            if isinstance(val, list) and len(val) > 10:
                compressed_val, saved = self._compress_list(val, query, len(json.dumps(val, ensure_ascii=False)))
                data[key] = json.loads(compressed_val) if isinstance(compressed_val, str) and compressed_val.startswith("{") else json.loads(compressed_val.split("\n", 1)[1])
        compressed = json.dumps(data, ensure_ascii=False)
        saved = original_len - len(compressed)
        return compressed, max(0, saved)

    def _compress_lines(self, lines: list, query: str, original_len: int) -> Tuple[str, int]:
        if not lines:
            return "", 0
        cfg = self.config
        kept_indices = set()

        for i in range(min(cfg.first_n, len(lines))):
            kept_indices.add(i)

        if cfg.preserve_error:
            for i, line in enumerate(lines):
                if i in kept_indices:
                    continue
                lower = line.lower()
                if any(k in lower for k in ["fatal", "error", "exception", "fail", "critical"]):
                    kept_indices.add(i)

        if query:
            q_lower = query.lower()
            for i, line in enumerate(lines):
                if i in kept_indices:
                    continue
                if q_lower in line.lower():
                    kept_indices.add(i)

        for i in range(max(0, len(lines) - cfg.last_n), len(lines)):
            kept_indices.add(i)

        result = [lines[i] for i in sorted(kept_indices)]
        summary_line = f"# [Crusher] {len(lines)} lines → {len(result)} lines (saved {len(lines) - len(result)} lines)"
        compressed = summary_line + "\n" + "\n".join(result)
        saved = original_len - len(compressed)
        return compressed, max(0, saved)

    def compress_messages(self, messages: List[Dict], query_hint: str = "") -> Tuple[List[Dict], int]:
        """对消息列表中的大段 content 做压缩。返回 (压缩后的消息列表, 总节省字符数)"""
        total_saved = 0
        compressed = []
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, str) and len(content) > 5000:
                new_content, saved = self.compress(content, query=query_hint)
                if saved > 0:
                    total_saved += saved
                    compressed.append({**msg, "content": new_content})
                else:
                    compressed.append(msg)
            else:
                compressed.append(msg)
        return compressed, total_saved


# ═══════════════════════════════════════════════════════════════
# 后端配置
# ═══════════════════════════════════════════════════════════════

@dataclass
class Backend:
    name: str
    base_url: str
    api_key: str
    models: List[str]
    priority: int


BACKENDS = [
    Backend(
        name="nvidia-free",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key=NVIDIA_API_KEY,
        models=[
            "meta/llama-3.1-8b-instruct",
            "meta/llama-3.3-70b-instruct",
            "meta/llama-3.1-405b-instruct",
            "microsoft/phi-3.5-mini-instruct",
            "microsoft/phi-3.5-moe-instruct",
            "qwen/qwen2.5-72b-instruct",
            "mistralai/mistral-7b-instruct-v0.3",
            "google/gemma-2-27b-it",
        ],
        priority=1,
    ),
    Backend(
        name="mimo",
        base_url="https://token-plan-cn.xiaomimimo.com/v1",
        api_key=os.getenv("MIMO_API_KEY", ""),
        models=[
            "mimo-v2.5-pro",
            "mimo-v2.5",
        ],
        priority=2,
    ),
    Backend(
        name="deepseek",
        base_url="https://api.deepseek.com",
        api_key=os.getenv("DEEPSEEK_API_KEY", ""),
        models=["deepseek-chat", "deepseek-reasoner"],
        priority=3,
    ),
    Backend(
        name="ollama",
        base_url="http://localhost:11434/v1",
        api_key="ollama",
        models=[
            "nemotron3-ultra:55b-q4",
            "llama3.1:70b-q4",
            "qwen2.5:72b",
            "deepseek-r1:70b",
        ],
        priority=4,
    ),
]


# ═══════════════════════════════════════════════════════════════
# MultiLLMClient — 自动降级 + Headroom 上下文压缩
# ═══════════════════════════════════════════════════════════════

class MultiLLMClient:
    def __init__(self, preferred_model: Optional[str] = None, enable_headroom: bool = True):
        self.preferred_model = preferred_model
        self.enable_headroom = enable_headroom
        self.crusher = SmartCrusher()
        self._total_tokens_saved: int = 0
        self._clients: Dict[str, openai.OpenAI] = {}
        self._init_clients()

    def _init_clients(self):
        for b in sorted(BACKENDS, key=lambda x: x.priority):
            if b.api_key:
                timeout = 30.0 if "nvidia" in b.name else 60.0
                _http = httpx.Client(proxy=None, timeout=httpx.Timeout(timeout))
                self._clients[b.name] = openai.OpenAI(
                    base_url=b.base_url,
                    api_key=b.api_key,
                    http_client=_http,
                )

    def _resolve_model(self, model: str, has_tools: bool = False) -> List[Tuple[str, str]]:
        results = []
        non_nvidia_fallback = []
        for b in sorted(BACKENDS, key=lambda x: x.priority):
            if b.name not in self._clients:
                continue
            if b.name == "nvidia-free":
                for m in b.models:
                    results.append((b.name, m))
                continue
            if model in b.models:
                results.append((b.name, model))
            elif model.split("/")[-1] in [m.split("/")[-1] for m in b.models]:
                for m in b.models:
                    if m.split("/")[-1] == model.split("/")[-1]:
                        results.append((b.name, m))
                        break
            else:
                non_nvidia_fallback.append((b.name, b.models[0]))
        if has_tools:
            results = [r for r in results if "nvidia" not in r[0]]
            if not results and non_nvidia_fallback:
                results = non_nvidia_fallback
        if not results and self._clients:
            first_backend = next(iter(self._clients))
            if has_tools and "nvidia" in first_backend:
                for b in sorted(BACKENDS, key=lambda x: x.priority):
                    if b.name in self._clients and "nvidia" not in b.name:
                        results.append((b.name, b.models[0]))
                        break
                if not results:
                    raise RuntimeError("没有支持工具调用的后端可用 (NVIDIA 已被排除)")
            else:
                results.append((first_backend, model))
        return results

    def _extract_query_hint(self, messages: List[Dict]) -> str:
        for msg in reversed(messages):
            if msg.get("role") == "user":
                content = msg.get("content", "")
                if isinstance(content, str):
                    return content[:200]
        return ""

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
        raw_stream: bool = False,
        **kwargs,
    ) -> Any:
        import time
        
        model = model or self.preferred_model or "meta/llama-3.1-8b-instruct"

        # Headroom: compress before sending
        clean_messages = messages
        if self.enable_headroom:
            query_hint = self._extract_query_hint(messages)
            clean_messages, saved = self.crusher.compress_messages(messages, query_hint=query_hint)
            if saved > 0:
                self._total_tokens_saved += saved // 4
                if self._total_tokens_saved % 1000 == 0:
                    print(f"[Headroom] 累计节省约 {self._total_tokens_saved:,} tokens")

        candidates = self._resolve_model(model, has_tools=("tools" in kwargs or "tool_choice" in kwargs))
        last_err = None
        
        for backend_name, actual_model in candidates:
            client = self._clients[backend_name]
            try:
                call_kwargs = kwargs.copy()
                if "nvidia" in backend_name.lower() and ("tools" in kwargs or "tool_choice" in kwargs):
                    print(f"[MultiLLM] {actual_model} 不支持工具调用，跳过")
                    continue
                
                resp = client.chat.completions.create(
                    model=actual_model,
                    messages=clean_messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=stream,
                    **call_kwargs,
                )
                if stream:
                    if raw_stream:
                        return resp
                    return self._stream_with_backend(resp, backend_name, actual_model)
                return resp
            except Exception as e:
                last_err = e
                err_str = str(e)
                
                # 429 限流：跳过此模型，尝试下一个
                if "429" in err_str:
                    print(f"[MultiLLM] {actual_model} 限流(429)，尝试下一个模型")
                    continue
                
                # 403 余额不足：跳过此 backend 所有模型
                if "403" in err_str or "balance" in err_str.lower():
                    print(f"[MultiLLM] {backend_name} 余额不足(403)，跳过")
                    # 跳过同一 backend 的其他模型
                    candidates = [(b, m) for b, m in candidates if b != backend_name]
                    continue
                
                # 其他错误：跳过此模型
                print(f"[MultiLLM] {actual_model} 失败: {e}")
                continue

        raise RuntimeError(f"所有后端均失败，最后错误: {last_err}")

    def _stream_with_backend(self, stream, backend_name: str, model: str):
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    def list_models(self) -> Dict[str, List[str]]:
        return {b.name: b.models for b in BACKENDS if b.name in self._clients}

    @property
    def tokens_saved(self) -> int:
        return self._total_tokens_saved

    def chat_simple(self, user_msg: str, system_msg: str = "You are a helpful assistant.", **kwargs) -> str:
        resp = self.chat(
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            **kwargs,
        )
        if not resp.choices:
            return ""
        return resp.choices[0].message.content

    def compress(self, content: str, query: str = "") -> Tuple[str, int]:
        """对外暴露的压缩接口"""
        return self.crusher.compress(content, query)


def get_client(preferred_model: Optional[str] = None, enable_headroom: bool = True) -> MultiLLMClient:
    return MultiLLMClient(preferred_model, enable_headroom=enable_headroom)


# ═══════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="MultiLLM Client with Headroom compression")
    parser.add_argument("--no-headroom", action="store_true", help="禁用 Headroom 压缩")
    parser.add_argument("--compress", type=str, help="测试压缩: --compress <json_string>")
    parser.add_argument("--model", type=str, default=None, help="指定模型")
    parser.add_argument("--prompt", type=str, default=None, help="直接发消息")
    args = parser.parse_args()

    enable = not args.no_headroom
    client = get_client(args.model, enable_headroom=enable)

    if args.compress:
        compressed, saved = client.compress(args.compress)
        print(f"节省: {saved:,} 字符 (~{saved//4:,} tokens)")
        print(f"压缩后:\n{compressed[:500]}")
    elif args.prompt:
        print(client.chat_simple(args.prompt))
    else:
        print(f"Headroom: {'ON' if enable else 'OFF'}")
        print("=== 可用后端 ===")
        for name, models in client.list_models().items():
            print(f"  {name}: {models[:3]}...")

        print("\n=== 测试对话 ===")
        try:
            print(client.chat_simple("用 Python 写个快速排序"))
        except Exception as e:
            print(f"失败: {e}")

        print("\n=== 测试流式 ===")
        try:
            for chunk in client.chat(
                messages=[{"role": "user", "content": "写一首关于 AI 的短诗"}],
                stream=True,
            ):
                print(chunk, end="", flush=True)
            print()
        except Exception as e:
            print(f"失败: {e}")