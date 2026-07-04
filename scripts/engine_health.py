"""
引擎健康监控 — 记录每次调用，异常超标自动降级，防封号

数据存 ~/.claude/engine-health.json
每引擎追踪：总调用/成功/失败/验证码/连续失败/最后调用时间
连续失败 ≥3 → 自动禁用，24小时后自动恢复
"""
import json
import os
import time
from datetime import datetime

HEALTH_FILE = os.path.join(os.path.expanduser("~"), ".claude", "engine-health.json")

DEFAULT = {
    "total": 0,          # 总调用次数
    "success": 0,        # 成功次数
    "failure": 0,        # 失败总次数
    "captcha": 0,        # 验证码拦截次数
    "short_answer": 0,   # 回答过短 (<50字) 次数
    "consecutive_fail": 0,  # 连续失败次数
    "last_call": None,   # 最后调用时间
    "last_error": "",    # 最后错误
    "disabled": False,   # 是否被禁用
    "disabled_at": None, # 禁用时间
}

CONSECUTIVE_FAIL_LIMIT = 3    # 连续失败3次自动禁用
RECOVERY_HOURS = 24           # 24小时后自动恢复
SHORT_ANSWER_THRESHOLD = 50   # 少于50字视为"短回答"


def _load() -> dict:
    """加载所有引擎健康数据"""
    if os.path.exists(HEALTH_FILE):
        try:
            with open(HEALTH_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # 补全缺失的引擎
                for engine in ["豆包", "Gemini", "DeepSeek"]:
                    if engine not in data:
                        data[engine] = dict(DEFAULT)
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {e: dict(DEFAULT) for e in ["豆包", "Gemini", "DeepSeek"]}


def _save(data: dict):
    """保存健康数据"""
    os.makedirs(os.path.dirname(HEALTH_FILE), exist_ok=True)
    with open(HEALTH_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def record_call(engine: str, ok: bool, error: str = "", char_count: int = 0,
                is_captcha: bool = False):
    """记录一次引擎调用结果"""
    data = _load()
    if engine not in data:
        data[engine] = dict(DEFAULT)
    e = data[engine]
    e["total"] += 1
    e["last_call"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if ok:
        e["success"] += 1
        e["consecutive_fail"] = 0  # 成功后重置连续失败
        if char_count < SHORT_ANSWER_THRESHOLD:
            e["short_answer"] += 1
    else:
        e["failure"] += 1
        e["consecutive_fail"] += 1
        e["last_error"] = error[:120]
        if is_captcha:
            e["captcha"] += 1
        # 连续失败超标 → 自动禁用
        if e["consecutive_fail"] >= CONSECUTIVE_FAIL_LIMIT:
            e["disabled"] = True
            e["disabled_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"  🚫 {engine} 连续失败 {CONSECUTIVE_FAIL_LIMIT} 次，已自动禁用（{RECOVERY_HOURS}h后恢复）")

    _save(data)


def is_healthy(engine: str) -> bool:
    """检查引擎是否健康可用"""
    data = _load()
    if engine not in data:
        return True  # 没记录过就当健康
    e = data[engine]

    if not e.get("disabled", False):
        return True

    # 已禁用 → 检查是否过了恢复期
    disabled_at = e.get("disabled_at")
    if disabled_at:
        try:
            dt = datetime.strptime(disabled_at, "%Y-%m-%d %H:%M:%S")
            elapsed = (datetime.now() - dt).total_seconds()
            if elapsed >= RECOVERY_HOURS * 3600:
                # 恢复
                e["disabled"] = False
                e["disabled_at"] = None
                e["consecutive_fail"] = 0
                _save(data)
                print(f"  🔄 {engine} 已自动恢复（禁用超过{RECOVERY_HOURS}h）")
                return True
        except ValueError:
            pass
    return False


def status(engine: str = None) -> dict:
    """查看引擎健康状态
    不传 engine 返回全部
    """
    data = _load()
    if engine:
        return data.get(engine, dict(DEFAULT))
    return data


def print_status():
    """打印所有引擎健康状况"""
    data = _load()
    print(f"\n{'='*50}")
    print(f"🔋 引擎健康状态 ({HEALTH_FILE})")
    print(f"{'='*50}")
    for engine in ["豆包", "Gemini", "DeepSeek"]:
        e = data.get(engine, dict(DEFAULT))
        if e["total"] == 0:
            print(f"  {engine}: 未使用")
            continue
        success_rate = e["success"] / e["total"] * 100 if e["total"] > 0 else 0
        flag = "🚫" if e.get("disabled") else "✅" if success_rate >= 80 else "⚠️"
        print(f"  {flag} {engine}: {e['success']}/{e['total']} ({success_rate:.0f}%) "
              f"| 连续失败:{e['consecutive_fail']} | 验证码:{e['captcha']} "
              f"| 短回答:{e['short_answer']}"
              + (" 🚫已禁用" if e.get("disabled") else ""))
    print()


if __name__ == "__main__":
    # 直接运行查看状态
    print_status()
