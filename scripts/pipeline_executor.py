#!/usr/bin/env python3
"""
pipeline_executor.py — 通用管线执行引擎
=========================================

把任何步骤序列包装成带以下能力的执行管线：
  - 🔄 自动重试（默认 3 次）
  - ⏭️ 超过重试次数自动跳过，不阻塞后续步骤
  - 📝 错误自动记入 error-tracker（达到阈值自动生成踩坑记忆）
  - 📊 最终报告（成功/失败/跳过/待人工处理）
  - 🧑 失败项最后汇总询问人工处理
  - 👁️ 自动集成 PipelineTracker 可视化

用法:
    from pipeline_executor import PipelineExecutor

    ex = PipelineExecutor(title="多平台发布", hints={"HTTP 500": "检查代理"})

    # 方式一：顺序步骤
    ex.run_steps([
        Step("生成封面", generate_cover, retry=2),
        Step("发B站", lambda: publish_to("bilibili", meta, body), retry=3, skip=True),
        Step("发抖音", lambda: publish_to("douyin", meta, body), retry=3, skip=True),
    ])

    # 方式二：平台循环
    ex.run_platform_loop("发布视频", publish_video_to,
        platforms=["bilibili", "douyin", "kuaishou"],
        per_platform={"path": "video.mp4", "title": t, "desc": d},
        retry=3, skip=True)

    # 方式三：装饰器
    @ex.step(retry=3, skip=True)
    def upload_to_bilibili():
        ...

    ex.print_report()   # 打印报告
    ex.handle_failures()  # 询问用户处理失败项
"""
import os, sys, inspect, time, subprocess, json
from datetime import datetime
from dataclasses import dataclass, field
from typing import Callable, Optional, Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

ERROR_TRACKER = os.path.expanduser("~/.claude/skill-automation/error-tracker.py")


@dataclass
class Step:
    """一个可执行步骤"""
    name: str                              # 步骤名
    fn: Callable                           # 执行函数
    retry: int = 3                         # 最大重试次数
    skip_on_failure: bool = True           # 失败后跳过（不阻塞后续）
    args: tuple = ()                       # 传给 fn 的位置参数
    kwargs: dict = field(default_factory=dict)  # 传给 fn 的关键字参数
    timeout: Optional[int] = None          # 单次超时（秒）


@dataclass
class StepResult:
    """一个步骤的执行结果"""
    name: str
    status: str           # success / failed / skipped / pending
    attempts: int = 0
    error: str = ""
    fix_hint: str = ""
    duration: float = 0.0
    skip_after_retries: bool = False  # 因超重试次数而跳过


class PipelineExecutor:
    """通用管线执行引擎。

    usage:
        ex = PipelineExecutor("发布管线")
        ex.add_step(Step("封面", fn, retry=3))
        ex.run()
        ex.print_report()
    """

    RUN_CONTEXT = "run"       # 顺序步骤模式
    PLATFORM_CONTEXT = "platform"  # 平台循环模式

    def __init__(self, title: str = "", hints: dict = None):
        self.title = title
        self.hints = hints or {}
        self._steps: list[Step] = []
        self._results: dict[str, StepResult] = {}
        self._platforms_map: dict[str, str] = {}  # step_name -> platform_name
        self._pt = None
        self._pt_integrated = False

    # ── 步骤注册 ────────────────────────────────────────

    def add_step(self, step: Step):
        self._steps.append(step)
        return self

    def step(self, retry: int = 3, skip: bool = True):
        """装饰器：把函数注册为步骤。"""
        def decorator(fn):
            name = fn.__name__.replace("_", " ").title()
            self._steps.append(Step(name=name, fn=fn, retry=retry, skip_on_failure=skip))
            return fn
        return decorator

    # ── 执行核心 ────────────────────────────────────────

    def run_steps(self, steps: list[Step] = None, context: str = RUN_CONTEXT):
        """执行步骤序列。"""
        if steps:
            self._steps = steps
        return self._run(context=context)

    def run_platform_loop(self, name: str, fn: Callable,
                          platforms: list[str],
                          per_platform: dict = None,
                          retry: int = 3, skip: bool = True,
                          label_fn: Callable = None):
        """为多个平台重复执行同一函数。

        Args:
            name: 步骤基础名
            fn: 执行函数，被调用为 fn(platform, **per_platform)
            platforms: 平台列表
            per_platform: 传给 fn 的固定参数
            retry: 每个平台重试次数
            skip: 失败后是否跳到下一个平台
            label_fn: 步骤名生成函数，默认 "名称(platform)"
        """
        self._steps = []
        for platform in platforms:
            step_name = label_fn(platform) if label_fn else f"{name}({platform})"
            kwargs = dict(per_platform or {})
            step = Step(
                name=step_name,
                fn=fn,
                retry=retry,
                skip_on_failure=skip,
                args=(platform,),
                kwargs=kwargs,
            )
            self._steps.append(step)
            self._platforms_map[step_name] = platform
        return self._run(context=self.PLATFORM_CONTEXT)

    def _run(self, context: str = RUN_CONTEXT):
        """内部：执行所有步骤。"""
        # 集成 PipelineTracker
        self._init_tracker()

        total = len(self._steps)
        for i, step in enumerate(self._steps):
            result = StepResult(name=step.name, status="pending")
            self._results[step.name] = result

            if self._pt:
                self._pt.start(step.name)

            if not step.skip_on_failure and self._has_previous_fatal():
                result.status = "skipped"
                result.error = "前置步骤失败，不继续执行"
                if self._pt:
                    self._pt.done(step.name, "⏭️ 跳过")
                continue

            success = False
            for attempt in range(1, step.retry + 1):
                result.attempts = attempt
                t0 = time.time()
                try:
                    if step.timeout:
                        ret = self._run_with_timeout(step, attempt)
                    else:
                        ret = step.fn(*step.args, **step.kwargs)
                    elapsed = time.time() - t0
                    result.status = "success"
                    result.duration = elapsed
                    success = True
                    msg = f"✅ ({elapsed:.1f}s)" if attempt == 1 else f"✅ 第{attempt}次重试成功 ({elapsed:.1f}s)"
                    if self._pt:
                        self._pt.progress(step.name, 100, msg)
                        self._pt.done(step.name, msg)
                    break
                except Exception as e:
                    elapsed = time.time() - t0
                    err_msg = str(e)[:200]
                    fix_hint = self._match_hint(err_msg)
                    result.error = err_msg
                    result.fix_hint = fix_hint
                    is_last = attempt >= step.retry

                    msg = f"❌ 第{attempt}次失败 ({elapsed:.1f}s): {err_msg[:60]}"
                    if self._pt:
                        self._pt.log(step.name, msg)

                    # 自动记录到 error-tracker
                    self._auto_log_error(step.name, err_msg, fix_hint)

                    if not is_last:
                        wait = min(attempt * 2, 10)
                        retry_msg = f"⏳ {wait}s 后第{attempt+1}次重试..."
                        if self._pt:
                            self._pt.log(step.name, retry_msg)
                        else:
                            print(f"  {retry_msg}")
                        time.sleep(wait)

            if not success:
                if step.skip_on_failure:
                    result.status = "failed"
                    result.skip_after_retries = True
                    if self._pt:
                        ctx = f"{result.error[:80]}..." if len(result.error) > 80 else result.error
                        self._pt.error(step.name, ctx)
                    else:
                        print(f"  ⏭️ 跳过 {step.name}（{step.retry}次均失败）")
                else:
                    result.status = "failed"
                    if self._pt:
                        self._pt.error(step.name, result.error[:120])
                    # 不跳过——抛出异常
                    raise RuntimeError(
                        f"[pipeline] {step.name} 失败（{step.retry}次），"
                        f"skip_on_failure=False，终止管线。\n  {result.error}"
                    )

        if self._pt:
            self._pt.stop()
        return self

    def _run_with_timeout(self, step: Step, attempt: int):
        """带超时的执行（备用）。"""
        # 简单实现：用 subprocess 或 signal
        # 当前 fallback 到直接执行
        return step.fn(*step.args, **step.kwargs)

    def _has_previous_fatal(self) -> bool:
        """检查前面是否有失败的、且不允许跳过的步骤。"""
        for step in self._steps:
            if step.name in self._results:
                r = self._results[step.name]
                if r.status == "failed" and not r.skip_after_retries:
                    return True
        return False

    # ── 可视化集成 ──────────────────────────────────────

    def _init_tracker(self):
        """尝试集成 PipelineTracker。"""
        try:
            from pipeline_tracker import PipelineTracker
            self._pt = PipelineTracker(
                [s.name for s in self._steps],
                title=self.title or "管线执行",
                hints=self.hints,
            )
            self._pt.__enter__()
            self._pt_integrated = True
        except ImportError:
            self._pt = None

    # ── 错误追踪 ────────────────────────────────────────

    def _auto_log_error(self, step_name: str, err_msg: str, fix_hint: str):
        """自动记录到 error-tracker。"""
        if not os.path.exists(ERROR_TRACKER):
            return
        signature = f"pipeline-{slugify(step_name)}-{slugify(err_msg[:40])}"
        context = f"{self.title} > {step_name}"
        failed = err_msg[:200] if err_msg else "unknown"
        fix = fix_hint[:200] if fix_hint else "manual investigation needed"
        try:
            subprocess.run(
                ["python", ERROR_TRACKER, "log", signature, context, failed, fix, "auto"],
                capture_output=True, text=True, timeout=10,
            )
        except Exception:
            pass

    def _match_hint(self, message: str) -> str:
        """用 hints 字典匹配错误消息。"""
        msg_lower = message.lower()
        for pattern, hint in self.hints.items():
            if pattern.lower() in msg_lower:
                return hint
        return ""

    # ── 报告系统 ────────────────────────────────────────

    def print_report(self):
        """打印最终报告。"""
        self._print_report_internal()

    def _print_report_internal(self):
        """打印纯文本报告。"""
        results = self._results
        success = [n for n, r in results.items() if r.status == "success"]
        failed = [n for n, r in results.items() if r.status == "failed"]
        skipped = [n for n, r in results.items() if r.status == "skipped"]

        print()
        print("=" * 60)
        print(f"  📊 管线报告: {self.title or 'Untitled'}")
        print("=" * 60)

        if success:
            print(f"\n  ✅ 成功 ({len(success)}):")
            for n in success:
                r = results[n]
                plat = self._platforms_map.get(n, "")
                plat_tag = f" [{plat}]" if plat else ""
                print(f"    • {n}{plat_tag}  ({r.duration:.1f}s)")

        if skipped:
            print(f"\n  ⏭️ 跳过 ({len(skipped)}):")
            for n in skipped:
                r = results[n]
                print(f"    • {n}: {r.error}")

        if failed:
            print(f"\n  ❌ 需要人工处理 ({len(failed)}):")
            for n in failed:
                r = results[n]
                plat = self._platforms_map.get(n, "")
                plat_tag = f" [{plat}]" if plat else ""
                print(f"    • {n}{plat_tag}")
                print(f"      错误: {r.error[:120]}")
                if r.fix_hint:
                    print(f"      建议: {r.fix_hint}")

        total = len(results)
        ok = len(success)
        print(f"\n  {'─'*40}")
        if ok == total:
            print(f"  ✅ 全部完成 ({ok}/{total})")
        elif ok > 0:
            print(f"  ⚠️  部分完成 ({ok}/{total})，{len(failed)}个失败，{len(skipped)}个跳过")
        else:
            print(f"  ❌ 全部失败 ({ok}/{total})")
        print()

    def to_dict(self) -> dict:
        """返回结构化报告。"""
        return {
            "title": self.title,
            "timestamp": datetime.now().isoformat(),
            "results": {
                n: {
                    "status": r.status,
                    "attempts": r.attempts,
                    "error": r.error,
                    "duration": r.duration,
                    "platform": self._platforms_map.get(n, ""),
                }
                for n, r in self._results.items()
            },
            "summary": {
                "total": len(self._results),
                "success": sum(1 for r in self._results.values() if r.status == "success"),
                "failed": sum(1 for r in self._results.values() if r.status == "failed"),
                "skipped": sum(1 for r in self._results.values() if r.status == "skipped"),
            }
        }

    def handle_failures(self):
        """汇总失败项，询问用户如何处理。"""
        failed = [
            n for n, r in self._results.items()
            if r.status == "failed"
        ]
        if not failed:
            return

        print()
        print("=" * 60)
        print("  🧑 以下步骤需要人工处理：")
        print("=" * 60)
        for n in failed:
            r = self._results[n]
            print(f"\n  [{n}]")
            print(f"    错误: {r.error}")
            if r.fix_hint:
                print(f"    建议: {r.fix_hint}")
            try:
                choice = input(f"  [r]重试 / [s]跳过 / [m]手动修复 / [默认跳过]: ").strip().lower()
            except (EOFError, OSError):
                choice = "s"
            if choice == "r":
                print(f"  重新执行 {n}...")
                step = next((s for s in self._steps if s.name == n), None)
                if step:
                    try:
                        step.fn(*step.args, **step.kwargs)
                        r.status = "success"
                        print(f"  ✅ {n} 重试成功")
                    except Exception as e:
                        print(f"  ❌ 重试失败: {e}")
            elif choice == "m":
                print(f"  ⏸️ 请手动修复后按 Enter 继续...")
                try:
                    input()
                except (EOFError, OSError):
                    pass
                r.status = "success"
            else:
                print(f"  ⏭️ 跳过 {n}")

# ── 工具函数 ────────────────────────────────────────────

def slugify(s: str) -> str:
    import re
    s = s.lower().strip()
    s = re.sub(r'[^\w\s-]', '', s)
    s = re.sub(r'[-\s]+', '-', s)
    return s[:60]


def check_error_tracker():
    """检查 error-tracker 是否有待处理的踩坑记忆。"""
    if not os.path.exists(ERROR_TRACKER):
        return {"ready": [], "message": "error-tracker not found"}
    try:
        r = subprocess.run(
            ["python", ERROR_TRACKER, "check"],
            capture_output=True, text=True, timeout=10,
        )
        return json.loads(r.stdout)
    except Exception as e:
        return {"ready": [], "error": str(e)}


def generate_pitfall_memory(signature: str, context: str,
                            failed: str, fix: str, notes: str = ""):
    """生成踩坑记忆文件到 ~/claude-memory/pitfalls/。

    返回 (slug, filepath) 或 None。
    """
    pitfall_dir = os.path.expanduser("~/claude-memory/pitfalls")
    os.makedirs(pitfall_dir, exist_ok=True)

    slug = slugify(signature)
    filepath = os.path.join(pitfall_dir, f"{slug}.md")

    content = f"""---
title: "{context}"
category: pitfalls
tags: ["pipeline", "auto-recorded"]
symptom: "{failed[:200]}"
root_cause: "自动记录（来自 pipeline_executor）"
fix: "{fix[:200]}"
avoid: "参考 error-tracker"
date: {datetime.now().strftime("%Y-%m-%d")}
---

## 症状
> {failed[:300]}

## 修复
> {fix[:300]}

## 怎么避免
- 参考 pipeline_executor 的 hints 和 error-tracker
- 如果此错误反复出现，考虑加入 hints
"""

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"[pitfall] 已创建: {filepath}")
    return slug, filepath


# ── 快捷入口 ────────────────────────────────────────────

def run_pipeline(title: str, steps: list[Step],
                 hints: dict = None, auto_handle: bool = False) -> dict:
    """快捷函数：创建、执行、报告、返回结果。"""
    ex = PipelineExecutor(title, hints=hints)
    ex.run_steps(steps)
    ex.print_report()
    if auto_handle:
        ex.handle_failures()
        ex.print_report()
    return ex.to_dict()


def run_platforms(title: str, fn: Callable, platforms: list[str],
                  per_platform: dict = None,
                  retry: int = 3, skip: bool = True,
                  hints: dict = None, auto_handle: bool = False) -> dict:
    """快捷函数：平台循环模式。"""
    ex = PipelineExecutor(title, hints=hints)
    ex.run_platform_loop(title, fn, platforms,
                         per_platform=per_platform,
                         retry=retry, skip=skip)
    ex.print_report()
    if auto_handle:
        ex.handle_failures()
        ex.print_report()
    return ex.to_dict()


# ── 演示 ────────────────────────────────────────────────

def _demo():
    """模拟多平台发布管线。"""
    import random, time

    def mock_publish(platform: str, **kwargs):
        time.sleep(random.uniform(0.3, 1.2))
        if random.random() < 0.4:
            raise ConnectionError(f"HTTP 500: {platform} upload timeout")
        return {"success": True, "url": f"https://{platform}.com/video1"}

    ex = PipelineExecutor("多平台视频分发",
        hints={"HTTP 500": "检查图片尺寸是否超过 10MB，或网络代理是否正常"})

    ex.run_platform_loop("发布视频", mock_publish,
        platforms=["bilibili", "douyin", "kuaishou", "channels", "xiaohongshu"],
        per_platform={"path": "demo.mp4", "title": "Demo"},
        retry=3, skip=True)

    ex.print_report()
    if ex._results:
        ex.handle_failures()


if __name__ == "__main__":
    import sys
    if "--check-tracker" in sys.argv:
        print(json.dumps(check_error_tracker(), ensure_ascii=False, indent=2))
    elif "--demo" in sys.argv:
        _demo()
    else:
        print(__doc__)
