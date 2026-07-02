"""
内容编排框架 — 三AI协作内容生产线（双线版）
============================================
在 publish_one.py（单AI→公众号）之上加一层：
  豆包(热点) → Gemini(架构) → DeepSeek(精加工) → 审核闸门 → 发布管线

两条内容线:
  --track ai         AI提效实战派（公众号"美好需要创造"主力方向）
  --track thinking   世界一隅·哲思（反共识深度思考）

与 publish_one.py 的关系：
  - publish_one.py = 快速发一篇（单AI→公众号），已有，不动
  - content_orchestrator.py = 精耕细作（三AI协作+审核+多平台），新框架
  - 发布时依然调 publish_one.py / publish.py，不重复实现

用法:
    # AI 方向全流程
    python content_orchestrator.py "Cursor技巧" --full --track ai

    # 哲思方向全流程
    python content_orchestrator.py "为什么越努力越焦虑" --full --track thinking

    # 只看骨架（最快出内容框架）
    python content_orchestrator.py "话题" --skeleton --track ai

    # 精加工已有文章
    python content_orchestrator.py "文章.md" --refine

    # 快速模式：跳过所有审核闸门，直接出
    python content_orchestrator.py "话题" --full --fast

架构:
    Step 1: 选题调研  → doubao_search (热点/角度)
      ↓ 👀 审核闸门
    Step 2: 骨架生成  → gemini_search (文章架构+初稿)
      ↓ 👀 审核闸门
    Step 3: 精加工    → deepseek_search (文献补充)
      ↓ 👀 审核闸门
    Step 4: 文章组装  → 时间线+封面+meta
      ↓ 👀 发布前终审
    Step 5: 管线发布  → publish_one.py (公众号) / publish.py (多平台)
    Step 6: 视频生成  → video_pipeline.py
    Step 7: 登记追踪  → content_dashboard.py
"""
import json
import os
import subprocess
import sys
import time
from argparse import ArgumentParser
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# ── 各工具路径 ──
WORLD_CORNER_BLOG = os.path.join(os.path.expanduser("~"), "world-corner-blog", "scripts")
REMOTION_PLATFORM = os.path.join(os.path.expanduser("~"), "projects", "remotion-video-platform", "scripts")

# ── 两条内容线的配置 ──

TRACKS = {
    "ai": {
        "name": "AI提效实战派",
        "brand": "美好需要创造",
        "desc": "AI工具、效率方法、编程实践、提效技巧",
        "doubao_prompt": (
            "你是公众号「美好需要创造」的AI主编。定位：AI提效实战派——讲人话、给干货、可实操。"
            "搜索以下话题的最新动态、实用技巧、反常识观点："
        ),
        "gemini_prompt": (
            "请以「AI提效实战派」的风格写一篇公众号文章。"
            "要求：说人话、给干货、可实操。开头抓人、中间有案例、结尾有行动指南。"
            "标题<=9字，摘要<=17字。标注金句（用于视频脚本）。"
        ),
    },
    "thinking": {
        "name": "世界一隅·哲思",
        "brand": "美好需要创造 / 世界一隅",
        "desc": "深度思考、反共识观点、人生哲学、社会观察",
        "doubao_prompt": (
            "你是专栏「世界一隅」的主笔。定位：反共识、有深度、可传播——不写鸡汤，写刺痛。"
            "搜索以下话题的争议性观点、最新讨论、经典文献："
        ),
        "gemini_prompt": (
            "请以「世界一隅·哲思」的风格写一篇深度文章。"
            "要求：反共识但不反智，有故事感，不做学术腔。开头有钩子，中间有推进，结尾有余韵。"
            "标题<=9字，摘要<=17字。标注金句（用于视频脚本）。"
            "品牌色参考：深海蓝 #1a1a2e + 暖金 #c8a03c"
        ),
    },
}

DEFAULT_TRACK = "ai"


def track_config(track: str = None) -> dict:
    """获取内容线配置"""
    t = track or DEFAULT_TRACK
    return TRACKS.get(t, TRACKS[DEFAULT_TRACK])


# ── 审核闸门 ──

def review_gate(label: str, content: str, max_preview: int = 500) -> bool:
    """每步生成后的人工审核闸门

    展示内容给用户，问：
    1. 满不满意？→ 继续
    2. 要修改？→ 输入修改意见
    3. 重做？→ 重新生成
    4. 跳过？→ 跳过这一步

    Returns:
        True = 继续往下走
        False = 跳过这一步（不终止整个流程）
    """
    print(f"\n{'─'*50}")
    print(f"👀 审核闸门: {label}")
    print(f"{'─'*50}")

    # 预览前几行
    preview = content[:max_preview].strip()
    if len(content) > max_preview:
        preview += "\n…（篇幅过长已截断）"
    print(f"\n{preview}\n")

    while True:
        print(f"\n{'─'*20} 请选择 {'─'*20}")
        print("  [Enter] 继续 — 满意，往下走")
        print("  [m] + 修改意见 — 比如: m 标题太长了，缩短点")
        print("  [r] — 重新生成这一步")
        print("  [s] — 跳过这一步（不终止）")
        print("  [q] — 终止整个流程")
        print(f"{'─'*50}")
        try:
            choice = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return False

        if choice == "":
            print("  ✅ 继续")
            return True
        elif choice == "q":
            print("  🛑 终止流程")
            sys.exit(0)
        elif choice == "s":
            print("  ⏭ 跳过")
            return False
        elif choice == "r":
            print("  🔄 重新生成")
            return "retry"
        elif choice.startswith("m ") or choice.startswith("m："):
            feedback = choice[2:].strip()
            print(f"  📝 修改意见已记录: {feedback}")
            return f"modify:{feedback}"
        else:
            print("  无效选择，请重新输入")


def apply_feedback_to_prompt(original_prompt: str, feedback: str) -> str:
    """把用户修改意见追加到 prompt 中重新生成"""
    return f"{original_prompt}\n\n【用户修改意见】\n{feedback}\n请按以上意见修改。"


@dataclass
class ArticleBlueprint:
    """文章的完整表示——各环节逐步填充"""
    topic: str                              # 初始话题
    hot_angles: list = field(default_factory=list)   # Step1: 豆包搜的热点角度
    skeleton: str = ""                      # Step2: Gemini 出的文章骨架
    literature: str = ""                    # Step3: DeepSeek 补的文献
    draft_path: str = ""                    # Step4: 文章文件路径
    meta: dict = field(default_factory=dict)          # 元数据(标题/摘要/标签)
    published_platforms: list = field(default_factory=list)  # Step5: 已发布平台
    video_path: str = ""                    # Step6: 视频路径
    registry_id: str = ""                   # Step7: 仪表盘登记ID


# ══════════════════════════════════════════════
#  Step 1: 选题调研 — 豆包搜热点/角度
# ══════════════════════════════════════════════

def _run_search(script_name: str, query: str, timeout: int = 180) -> dict:
    """用 subprocess 调搜索脚本（独立进程，避免 Playwright 冲突）

    搜索脚本的 log 走 stderr，JSON 走 stdout。
    注意编码：Windows 下 subprocess 可能用 GBK，强制 utf-8 解码。
    """
    script_path = os.path.join(SCRIPT_DIR, script_name)
    if not os.path.exists(script_path):
        return {"ok": False, "error": f"{script_name} 不存在"}

    cmd = [sys.executable, script_path, query, "-j"]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            # Windows 默认编码是 GBK，但脚本输出 utf-8
        )
        # 优先 utf-8，失败时降级到系统编码
        stdout = proc.stdout
        if isinstance(stdout, bytes):
            try:
                stdout = stdout.decode("utf-8")
            except UnicodeDecodeError:
                stdout = stdout.decode("gbk", errors="replace")

        stderr = proc.stderr
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")

        # 找 stdout 中的完整 JSON 对象（跨行，因为 indent=2 格式化）
        stdout_clean = stdout.strip()
        brace_start = stdout_clean.find("{")
        if brace_start >= 0:
            # 从第一个 { 到最后一个 } 才是完整 JSON
            brace_end = stdout_clean.rfind("}")
            if brace_end > brace_start:
                json_str = stdout_clean[brace_start:brace_end + 1]
                return json.loads(json_str)

        # 没找到 JSON
        err_msg = stderr.split("\n")[-1].strip() if stderr else f"退出码 {proc.returncode}"
        if "ERROR:" in err_msg or "error" in err_msg.lower():
            return {"ok": False, "error": err_msg[:200]}
        return {"ok": False, "error": f"无 JSON 输出 (exit {proc.returncode})"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"超时 ({timeout}s)"}
    except json.JSONDecodeError as e:
        return {"ok": False, "error": f"JSON解析失败: {e}"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def research_topic(topic: str, max_angles: int = 3, track: str = None) -> list:
    """用豆包搜索话题的热点角度/切入方向（带内容线风格）"""
    cfg = track_config(track)
    print(f"\n{'='*50}")
    print(f"🔍 Step 1: 豆包调研 — {topic} [{cfg['name']}]")
    print(f"{'='*50}")

    prompt = f"{cfg['doubao_prompt']}\n\n话题：{topic}\n\n"
    prompt += f"请从以下角度分析，给出{max_angles}个最有传播力的切入角度：\n"
    prompt += "1. 当前热点/最新动态\n2. 痛点/需求\n3. 反差/反常识\n4. 实战案例\n5. 未来趋势\n"
    prompt += "每个角度附一个标题建议。输出JSON格式：{\"angles\": [{\"title\": \"标题\", \"reason\": \"理由\"}]}"

    result = _run_search("doubao_search.py", prompt, timeout=180)
    if result.get("ok"):
        answer = result["answer"]
        # 尝试 JSON 解析
        try:
            data = json.loads(answer)
            angles = [a["title"] for a in data.get("angles", [])]
        except (json.JSONDecodeError, TypeError, KeyError):
            angles = [a.strip() for a in answer.split("\n") if a.strip() and len(a) > 5]
        print(f"  豆包返回 {len(angles)} 个角度")
        return angles[:max_angles * 3]
    else:
        print(f"  豆包失败: {result.get('error')}")

    return [f"深度解析{topic}的现状与未来"]


# ══════════════════════════════════════════════
#  Step 2: 骨架生成 — Gemini 出文章架构
# ══════════════════════════════════════════════

def generate_skeleton(topic: str, angles: list, track: str = None) -> str:
    """用 Gemini 生成文章骨架+初稿（带内容线风格）"""
    cfg = track_config(track)
    print(f"\n{'='*50}")
    print(f"📐 Step 2: Gemini 架构 — {topic} [{cfg['name']}]")
    print(f"{'='*50}")

    context = "\n".join(f"- {a}" for a in angles[:3])
    prompt = (
        f"请围绕「{topic}」写一篇公众号文章的完整架构和初稿。\n\n"
        f"可参考的切入角度：\n{context}\n\n"
        f"{cfg['gemini_prompt']}\n\n"
        f"结构要求：\n"
        f"1. 标题（9字以内）\n"
        f"2. 摘要（17字以内）\n"
        f"3. 文章结构（开头→正文3-4段→结尾）\n"
        f"4. 每段300-500字的初稿\n"
        f"5. 金句标注（用于视频脚本）"
    )

    result = _run_search("gemini_search.py", prompt, timeout=300)
    if result.get("ok"):
        print(f"  Gemini 返回 {len(result['answer'])} 字")
        return result["answer"]

    print(f"  Gemini 失败 ({result.get('error')})，尝试 DeepSeek...")
    result = _run_search("deepseek_search.py", prompt, timeout=180)
    if result.get("ok"):
        print(f"  DeepSeek 返回 {len(result['answer'])} 字")
        return result["answer"]

    print(f"  DeepSeek 也失败: {result.get('error')}")
    return ""


# ══════════════════════════════════════════════
#  Step 3: 精加工 — DeepSeek 补文献/资料
# ══════════════════════════════════════════════

def enrich_with_literature(topic: str, skeleton: str) -> str:
    """用 DeepSeek 补充文献/技术细节"""
    print(f"\n{'='*50}")
    print(f"🔬 Step 3: DeepSeek 精加工 — {topic}")
    print(f"{'='*50}")

    if not skeleton:
        return ""

    prompt = (
        f"我正在写一篇关于「{topic}」的文章，以下是初稿骨架：\n\n"
        f"{skeleton[:2000]}\n\n"
        f"请帮我：\n"
        f"1. 补充 2-3 个相关的研究/数据/文献支撑\n"
        f"2. 指出初稿中可能不准确的地方\n"
        f"3. 补充技术细节或最新进展\n"
        f"4. 给出优化建议（每段1-2句）\n"
        f"格式：每点标注【文献】【修正】【补充】【建议】"
    )

    result = _run_search("deepseek_search.py", prompt, timeout=180)
    if result.get("ok"):
        print(f"  DeepSeek 返回 {len(result['answer'])} 字")
        return result["answer"]

    print(f"  DeepSeek 失败: {result.get('error')}")
    return ""


# ══════════════════════════════════════════════
#  Step 4: 文章组装 — 合成最终稿+元数据
# ══════════════════════════════════════════════

def assemble_article(topic: str, skeleton: str, literature: str) -> Optional[str]:
    """组装最终文章，写入文件"""
    print(f"\n{'='*50}")
    print(f"📝 Step 4: 文章组装")
    print(f"{'='*50}")

    if not skeleton:
        print("  骨架为空，无法组装")
        return None

    # 提取标题和摘要
    title = topic[:9]  # 公众号标题限9字
    summary = ""
    for line in skeleton.split("\n"):
        line = line.strip()
        if "摘要" in line or "导语" in line:
            # 提取冒号后面的内容
            parts = line.split("：")
            if len(parts) > 1:
                summary = parts[-1][:17]
                break

    article = f"""# {title}

> {summary or f"{topic}的深度解析"}

---

## 正文

{skeleton}

---

## 文献与参考

{literature or "（本文基于公开资料整理）"}

---

<!-- meta
title: {title}
summary: {summary or f"{topic}深度解析"}
tags: {topic},{'AI' if 'AI' in topic else '科技'}
created: {datetime.now().strftime('%Y-%m-%d %H:%M')}
-->
"""

    # 写入文件
    output_dir = os.path.join(WORLD_CORNER_BLOG, "articles")
    os.makedirs(output_dir, exist_ok=True)
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M')}_{topic[:20].replace(' ', '_')}.md"
    filepath = os.path.join(output_dir, filename)

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(article)

    print(f"  文章已保存: {filepath}")
    return filepath


# ══════════════════════════════════════════════
#  Step 5: 管线发布 — 调 publish.py
# ══════════════════════════════════════════════

def publish_via_publish_one(topic: str, filepath: str = None) -> bool:
    """调 publish_one.py 一键发公众号（已有成熟管线，不动它）"""
    publish_one = os.path.join(SCRIPT_DIR, "publish_one.py")
    if not os.path.exists(publish_one):
        print(f"  未找到 publish_one.py")
        return False

    # publish_one.py 接受选题参数
    cmd = [sys.executable, publish_one, topic[:20]]
    print(f"  调 publish_one.py: {topic[:20]}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            print(f"  公众号发布成功")
            return True
        else:
            print(f"  publish_one.py 失败: {result.stderr[:200]}")
    except Exception as e:
        print(f"  publish_one.py 异常: {e}")
    return False


def publish_via_publish_py(filepath: str) -> list:
    """调 publish.py 多平台分发"""
    publish_script = os.path.join(WORLD_CORNER_BLOG, "publish.py")
    if not os.path.exists(publish_script):
        print(f"  未找到 publish.py")
        return []

    cmd = [sys.executable, publish_script, filepath]
    print(f"  调 publish.py")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            print(f"  多平台发布成功")
            return ["publish.py"]
        else:
            print(f"  publish.py 失败: {result.stderr[:200]}")
    except Exception as e:
        print(f"  publish.py 异常: {e}")
    return []


def publish_article(filepath: str, topic: str, platforms: list = None) -> list:
    """调现有管线发布"""
    print(f"\n{'='*50}")
    print(f"🚀 Step 5: 管线发布")
    print(f"{'='*50}")

    if not filepath or not os.path.exists(filepath):
        print("  文章不存在，跳过发布")
        return []

    published = []

    # 先发公众号（publish_one.py 是成熟管线，不动它）
    if publish_via_publish_one(topic, filepath):
        published.append("wechat")

    # 再发多平台
    published.extend(publish_via_publish_py(filepath))

    return published


# ══════════════════════════════════════════════
#  Step 6: 视频生成 — 调 video_pipeline
# ══════════════════════════════════════════════

def generate_video(article_path: str, topic: str) -> str:
    """调视频管线生成视频"""
    print(f"\n{'='*50}")
    print(f"🎬 Step 6: 视频生成")
    print(f"{'='*50}")

    video_script = os.path.join(REMOTION_PLATFORM, "video_pipeline.py")
    if not os.path.exists(video_script):
        print(f"  未找到 video_pipeline.py")
        return ""

    cmd = [
        sys.executable, video_script,
        topic[:30],
        "--auto",
        "--skip-assets",
    ]
    print(f"  调 video_pipeline: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if result.returncode == 0:
            print(f"  视频生成成功")
            return "(video generated)"
        else:
            print(f"  视频生成失败: {result.stderr[:200]}")
    except Exception as e:
        print(f"  视频生成异常: {e}")

    return ""


# ══════════════════════════════════════════════
#  Step 7: 登记追踪 — content_dashboard
# ══════════════════════════════════════════════

def register_content(article_path: str, topic: str, platforms: list,
                     video_path: str = "") -> str:
    """在仪表盘登记这篇文章"""
    print(f"\n{'='*50}")
    print(f"📊 Step 7: 登记追踪")
    print(f"{'='*50}")

    dashboard_script = os.path.join(WORLD_CORNER_BLOG, "content_dashboard.py")
    if not os.path.exists(dashboard_script):
        print(f"  未找到 content_dashboard.py")
        return ""

    # 用 content_dashboard.py 的注册功能
    cmd = [sys.executable, dashboard_script, "register", article_path or topic]
    print(f"  调 content_dashboard: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        print(f"  登记完成")
    except Exception as e:
        print(f"  登记异常: {e}")

    return topic


# ══════════════════════════════════════════════
#  全流程编排
# ══════════════════════════════════════════════

def full_pipeline(topic: str, skip_video: bool = False, skip_publish: bool = False,
                  fast: bool = False, track: str = None) -> ArticleBlueprint:
    """全流程：从选题到发布"""
    bp = ArticleBlueprint(topic=topic)

    try:
        from pipeline_tracker import PipelineTracker
        tracker = PipelineTracker(
            ["选题调研", "骨架生成", "精加工", "文章组装", "管线发布", "视频生成", "登记追踪"],
            title=f"内容编排: {topic[:20]}",
        )
    except ImportError:
        tracker = None

    steps = ["选题调研", "骨架生成", "精加工", "文章组装", "管线发布", "视频生成", "登记追踪"]

    # Step 1
    if tracker:
        tracker.start("选题调研")
    bp.hot_angles = research_topic(topic, track=track)
    if tracker:
        tracker.done("选题调研", f"{len(bp.hot_angles)} 个角度")

    # ── 审核闸门①: 骨架审核 ──
    if tracker:
        tracker.start("骨架生成")
    bp.skeleton = generate_skeleton(topic, bp.hot_angles, track=track)
    if tracker:
        tracker.done("骨架生成", f"{len(bp.skeleton)} 字")
    if not fast and bp.skeleton:
        gate = review_gate("文章骨架", bp.skeleton)
        if gate == "retry":
            bp.skeleton = generate_skeleton(topic, bp.hot_angles, track=track)
            review_gate("文章骨架（重制版）", bp.skeleton)
        elif isinstance(gate, str) and gate.startswith("modify:"):
            bp.skeleton = generate_skeleton(topic + "，" + gate.split(":", 1)[1], bp.hot_angles, track=track)
            review_gate("文章骨架（修改版）", bp.skeleton)

    # Step 3
    if tracker:
        tracker.start("精加工")
    bp.literature = enrich_with_literature(topic, bp.skeleton)
    if tracker:
        tracker.done("精加工", f"{len(bp.literature)} 字")

    # ── 审核闸门②: 精加工审核 ──
    if not fast and bp.literature:
        gate = review_gate("文献补充", bp.literature)
        if isinstance(gate, str) and gate.startswith("modify:"):
            bp.literature = enrich_with_literature(topic + "，" + gate.split(":", 1)[1], bp.skeleton)

    # Step 4
    if tracker:
        tracker.start("文章组装")
    bp.draft_path = assemble_article(topic, bp.skeleton, bp.literature) or ""
    if tracker:
        tracker.done("文章组装", bp.draft_path or "失败")

    # ── 审核闸门③: 发布前终审 ──
    if not fast and bp.draft_path and os.path.exists(bp.draft_path):
        with open(bp.draft_path, "r", encoding="utf-8") as f:
            final_text = f.read()
        gate = review_gate("终稿（发布前终审）", final_text, max_preview=800)
        if gate == False:
            skip_publish = True
            skip_video = True
            print("  你选择了跳过发布和视频，文章已保存到本地")

    # Step 5
    if not skip_publish:
        if tracker:
            tracker.start("管线发布")
        bp.published_platforms = publish_article(bp.draft_path, topic)
        if tracker:
            tracker.done("管线发布", f"{len(bp.published_platforms)} 平台")
    else:
        print("  跳过发布")

    # Step 6
    if not skip_video:
        if tracker:
            tracker.start("视频生成")
        bp.video_path = generate_video(bp.draft_path, topic)
        if tracker:
            tracker.done("视频生成", "完成" if bp.video_path else "跳过")
    else:
        print("  跳过视频")

    # Step 7
    if tracker:
        tracker.start("登记追踪")
    bp.registry_id = register_content(bp.draft_path, topic, bp.published_platforms, bp.video_path)
    if tracker:
        tracker.done("登记追踪", "完成")

    return bp


# ══════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════

def _build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="内容编排框架 — 三AI协作内容生产线")
    parser.add_argument("topic", help="话题或文章文件路径")
    parser.add_argument("--full", action="store_true", help="全流程：选题→发布→视频→登记")
    parser.add_argument("--draft", action="store_true", help="只出文章（不发布、不视频）")
    parser.add_argument("--skeleton", action="store_true", help="只看骨架")
    parser.add_argument("--refine", action="store_true", help="精加工已有文章")
    parser.add_argument("--no-video", action="store_true", help="跳过视频生成")
    parser.add_argument("--no-publish", action="store_true", help="跳过发布")
    parser.add_argument("--fast", action="store_true", help="跳过所有审核闸门，直接出")
    parser.add_argument("--track", choices=["ai", "thinking"], default="ai",
                        help="内容线: ai=AI提效实战派, thinking=世界一隅哲思")
    parser.add_argument("-j", "--json", action="store_true", help="JSON 输出")
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    if args.skeleton:
        # 只看骨架
        angles = research_topic(args.topic, track=args.track)
        skeleton = generate_skeleton(args.topic, angles, track=args.track)
        if args.json:
            print(json.dumps({"topic": args.topic, "skeleton": skeleton}, ensure_ascii=False, indent=2))
        else:
            print(skeleton)
    elif args.draft:
        # 只出文章
        bp = ArticleBlueprint(topic=args.topic)
        bp.hot_angles = research_topic(args.topic, track=args.track)
        bp.skeleton = generate_skeleton(args.topic, bp.hot_angles, track=args.track)
        bp.literature = enrich_with_literature(args.topic, bp.skeleton)
        bp.draft_path = assemble_article(args.topic, bp.skeleton, bp.literature) or ""
        if args.json:
            print(json.dumps(asdict(bp), ensure_ascii=False, indent=2, default=str))
        else:
            print(f"\n✅ 文章: {bp.draft_path}")
    elif args.full:
        # 全流程
        bp = full_pipeline(args.topic, skip_video=args.no_video, skip_publish=args.no_publish,
                           fast=args.fast, track=args.track)
        if args.json:
            print(json.dumps(asdict(bp), ensure_ascii=False, indent=2, default=str))
        else:
            print(f"\n{'='*50}")
            print(f"✅ 全流程完成")
            print(f"   话题: {bp.topic}")
            print(f"   文章: {bp.draft_path}")
            print(f"   发布: {len(bp.published_platforms)} 平台")
            print(f"   视频: {bp.video_path or '未生成'}")
    elif args.refine:
        # 精加工已有文章
        print(f"精加工模式 — 读取文章: {args.topic}")
        if os.path.exists(args.topic):
            with open(args.topic, "r", encoding="utf-8") as f:
                content = f.read()
            lit = enrich_with_literature(os.path.basename(args.topic), content[:2000])
            if args.json:
                print(json.dumps({"file": args.topic, "literature": lit}, ensure_ascii=False, indent=2))
            else:
                print(lit)
        else:
            print(f"文件不存在: {args.topic}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
