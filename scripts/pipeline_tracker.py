"""
管线可视化追踪器 — PipelineTracker
===================================
终端可视化管线进度追踪，借鉴 n8n 节点图 + 代码编辑器错误定位。
用 Rich 终端渲染，不需要 GUI。

四个状态：pending(○ dim) → running(◉ yellow 旋转) → done(● green) → error(✕ red)
错误区：面板底部单独列出失败步骤 + 错误信息 + 关联文件路径 + 老师傅经验提示，一眼定位。

用法:
    from pipeline_tracker import PipelineTracker

    HINTS = {
        "HTTP 500": "参考 fde-direction-guide.md §3.2.1：检查图片尺寸是否超过 10MB",
        "SSL": "SSL 失败 → git config --global http.proxy http://127.0.0.1:7897",
    }

    with PipelineTracker(["封面生成", "获取Token", "上传封面", "读取HTML", "创建草稿"],
                         title="公众号发布", hints=HINTS) as pt:
        pt.start("封面生成")
        generate_cover()
        pt.done("封面生成", "已保存 cover.jpg")

        pt.start("获取Token")
        token = get_token()
        pt.done("获取Token", f"token: {token[:20]}...")

        # 错误时自动匹配 hints + 关联文件路径
        try:
            upload_cover(token)
        except Exception as e:
            pt.error("上传封面", str(e), context="payloads/publish_20260628.json")

    # 异常自动标记当前步骤为 error，不吞异常
"""

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.text import Text
from rich.panel import Panel
from rich.box import ROUNDED
from rich import box

# ── 常量 ────────────────────────────────────────────
_SPINNER = ["◉", "◎", "◯", "◎"]

_ICON = {
    "pending": ("○", "dim"),
    "running": ("◉", "yellow"),
    "done":    ("●", "green"),
    "error":   ("✕", "red bold"),
}

_BORDER_COLOR = {
    "clean":   "cyan",
    "running": "blue",
    "error":   "red",
    "all_done": "green",
}


class PipelineTracker:
    """终端管线可视化追踪器。

    steps: ["步骤1", "步骤2", ...] — 步骤名称列表
    title: 显示在面板标题栏
    """

    def __init__(self, steps, *, title=None, console=None, hints=None):
        """hints: dict[str, str] — 错误模式→老师傅经验提示。
        例: {"HTTP 500": "参考 fde-direction-guide.md §3.2.1：检查图片尺寸是否超过 10MB"}
        错误消息包含 key 时自动显示对应提示。"""
        self._steps = [s if isinstance(s, str) else s["label"] for s in steps]
        self._title = title
        self._console = console or Console()
        self._states = {
            s: {"status": "pending", "msg": "", "context": "", "hint": ""}
            for s in self._steps
        }
        self._hints = hints or {}
        self._running_step = None
        self._tick = 0
        self._live = None

    # ── 核心 API ────────────────────────────────────

    def start(self, step, message=""):
        """标记步骤为 running。"""
        self._states[step]["status"] = "running"
        self._states[step]["msg"] = message
        self._running_step = step

    def done(self, step, message=""):
        """标记步骤为 done。"""
        self._states[step]["status"] = "done"
        if message:
            self._states[step]["msg"] = message
        if self._running_step == step:
            self._running_step = None

    def error(self, step, message, *, context=""):
        """标记步骤为 error，错误信息会显示在底部汇总区。

        context: 关联文件路径（如 "payloads/publish_20260628.json"），渲染为可点击引用。
        自动匹配 hints 字典，命中时显示老师傅经验提示。"""
        msg = str(message)[:120]
        self._states[step]["status"] = "error"
        self._states[step]["msg"] = msg
        self._states[step]["context"] = str(context)[:200] if context else ""
        # 自动匹配老师傅经验
        self._states[step]["hint"] = self._match_hint(msg)
        if self._running_step == step:
            self._running_step = None

    def _match_hint(self, message):
        """用 hints 字典的 key 去匹配错误消息，返回匹配到的提示。"""
        msg_lower = message.lower()
        for pattern, hint in self._hints.items():
            if pattern.lower() in msg_lower:
                return hint
        return ""

    def log(self, step, message):
        """更新步骤的状态消息，不改状态。适合在 running 期间显示进度。"""
        self._states[step]["msg"] = str(message)[:120]

    def progress(self, step, pct, message=""):
        """更新步骤百分比 + 消息。"""
        pct_str = f"{min(100, max(0, int(pct)))}%"
        msg = f"{pct_str} {message}" if message else pct_str
        self._states[step]["msg"] = msg

    def callback_for(self, step):
        """返回 (text, color) -> None 回调，适配 t2cad 旧接口。

        用法:
            pipeline.run(progress_callback=pt.callback_for("生成代码"))
        """
        def cb(text, color=None):
            self.log(step, text)
        return cb

    # ── 上下文管理器 ────────────────────────────────

    def __enter__(self):
        self._live = Live(
            self._render(),
            console=self._console,
            refresh_per_second=4,
            transient=False,
        )
        self._live.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # 如果有未捕获异常，把当前 running 步骤标 error
        if exc_type is not None and self._running_step:
            self.error(self._running_step, str(exc_val))

        if self._live:
            self._live.stop()

        # 打印最终摘要
        self._print_summary()
        return False  # 不吞异常

    def stop(self):
        """手动停止 Live 显示（用于非上下文管理器场景）。"""
        if self._live:
            self._live.stop()
        self._print_summary()

    # ── 渲染核心 ────────────────────────────────────

    def _render(self):
        self._tick += 1
        inner = Table.grid(padding=(0, 0, 0, 0))

        # 标题行
        if self._title:
            inner.add_row(Text(f" {self._title}", style="bold white"))

        # 步骤列表
        step_table = Table(box=None, show_header=False, padding=(0, 1, 0, 0))
        step_table.add_column("icon", width=4, justify="center")
        step_table.add_column("label", width=14)
        step_table.add_column("detail", ratio=1)

        for i, step in enumerate(self._steps):
            state = self._states[step]
            status = state["status"]
            msg = state["msg"]

            icon_char, icon_style = _ICON[status]
            # running 时用 spinner 动画帧
            if status == "running":
                icon_char = _SPINNER[self._tick % 4]

            # 图标列
            icon = Text(icon_char, style=icon_style)

            # 标签列 — 根据状态着色
            if status == "done":
                label = Text(step, style="green")
            elif status == "running":
                label = Text(step, style="yellow bold")
            elif status == "error":
                label = Text(step, style="red bold")
            else:
                label = Text(step, style="dim")

            # 详情列
            if status == "done" and msg:
                detail = Text(f"✓ {msg}", style="green")
            elif status == "running" and msg:
                detail = Text(msg, style="yellow")
            elif status == "error":
                detail = Text(msg, style="red")
            elif status == "pending" and msg:
                detail = Text(msg, style="dim")
            else:
                detail = Text("待执行", style="dim") if status == "pending" else Text()

            step_table.add_row(icon, label, detail)

        inner.add_row(step_table)

        # 进度条
        inner.add_row(Text())  # spacer
        done_count = sum(
            1 for s in self._steps
            if self._states[s]["status"] in ("done", "error")
        )
        total = len(self._steps)
        pct = done_count / total if total else 0
        filled = int(20 * pct)
        bar = "█" * filled + "░" * (20 - filled)
        bar_text = Text(f" {bar} [{done_count}/{total}] {int(pct*100)}%")
        inner.add_row(bar_text)

        # 错误汇总 — 只在有 error 时显示
        errors = [
            (s, self._states[s]["msg"], self._states[s].get("context", ""),
             self._states[s].get("hint", ""))
            for s in self._steps
            if self._states[s]["status"] == "error"
        ]
        if errors:
            inner.add_row(Text())  # spacer
            inner.add_row(Text(" 错误详情", style="red bold underline"))
            for step, msg, context, hint in errors:
                inner.add_row(Text(f" ✕ {step}", style="red bold"))
                inner.add_row(Text(f"   {msg}", style="red"))
                if context:
                    inner.add_row(Text(f"   📂 {context}", style="cyan"))
                if hint:
                    inner.add_row(Text(f"   💡 {hint}", style="yellow"))

        # 选择边框色
        has_error = any(
            self._states[s]["status"] == "error" for s in self._steps
        )
        all_done = all(
            self._states[s]["status"] in ("done", "error")
            for s in self._steps
        )
        if has_error:
            border_style = "red"
        elif all_done:
            border_style = "green"
        elif self._running_step:
            border_style = "blue"
        else:
            border_style = "cyan"

        return Panel(
            inner,
            box=ROUNDED,
            border_style=border_style,
            padding=(0, 1),
        )

    def _print_summary(self):
        """打印最终汇总。"""
        done = sum(
            1 for s in self._steps
            if self._states[s]["status"] == "done"
        )
        failed = sum(
            1 for s in self._steps
            if self._states[s]["status"] == "error"
        )
        pending = sum(
            1 for s in self._steps
            if self._states[s]["status"] == "pending"
        )
        total = len(self._steps)

        parts = []
        if done:
            parts.append(f"[green]{done} 完成[/]")
        if failed:
            parts.append(f"[red]{failed} 失败[/]")
        if pending:
            parts.append(f"[dim]{pending} 未执行[/]")
        status = " | ".join(parts)

        self._console.print(
            f"\n{'─'*40}\n"
            f"  Pipeline{f' [bold]{self._title}[/]' if self._title else ''} 结束："
            f" {status}  (共 {total} 步)"
        )


# ── 内置 Demo ───────────────────────────────────────
def _demo():
    """模拟一个 5 步发布管线，展示可视化效果（含错误上下文+老师傅经验）。"""
    import time
    import random

    # 老师傅经验库
    EXPERT_HINTS = {
        "HTTP 500": "检查图片尺寸是否超过 10MB，或网络代理是否正常",
        "timeout": "上传超时通常因为文件过大或网络不稳定，尝试压缩后重试",
        "SSL": "SSL 握手失败 → git config --global http.proxy http://127.0.0.1:7897",
        "encoding": "中文乱码 → 用 json.dumps(data, ensure_ascii=False).encode('utf-8')",
    }

    with PipelineTracker(
        ["封面生成", "获取Token", "上传封面", "读取HTML", "创建草稿"],
        title="公众号发布 Demo",
        hints=EXPERT_HINTS,
    ) as pt:
        # Step 1: 封面生成
        pt.start("封面生成", "Pillow 渲染中...")
        time.sleep(0.6)
        pt.done("封面生成", "已保存 cover_demo.jpg (89KB)")

        # Step 2: 获取 Token
        pt.start("获取Token", "请求微信 API...")
        time.sleep(0.4)
        pt.done("获取Token", "b'62_abc123def456...'")

        # Step 3: 上传封面 — 模拟失败，带 context + 自动 hint
        pt.start("上传封面", "上传中...")
        for pct in [20, 50, 80]:
            time.sleep(0.35)
            pt.progress("上传封面", pct)
        time.sleep(0.3)
        if random.random() < 0.5:
            pt.error(
                "上传封面",
                "HTTP 500 — media upload timeout (3.2s)",
                context="payloads/publish_20260628.json",
            )
        else:
            pt.done("上传封面", "media_id: 8xK9mP2vQ...")

        # Step 4: 读取 HTML
        pt.start("读取HTML", "从磁盘读取...")
        time.sleep(0.3)
        pt.done("读取HTML", "3,847 字符")

        # Step 5: 创建草稿
        pt.start("创建草稿", "推送中...")
        time.sleep(0.7)
        pt.done("创建草稿", "draft_id: dr_20260628_001")

    print("\n✅ Demo 完成！再次运行可能触发随机错误演示。")


if __name__ == "__main__":
    _demo()
