#!/usr/bin/env python3
"""Video pipeline — text to video with PipelineTracker visualization."""
import json, os, sys, argparse, subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
ARTICLES_PATH = os.path.join(PROJECT_DIR, "data", "articles.json")
REGISTRY_PATH = os.path.expanduser("~/world-corner-blog/scripts/content_registry.json")
VIDEO_PLATFORMS = ["douyin", "kuaishou", "channels", "bilibili", "xiaohongshu"]
MEMORY_TOOLS = os.path.expanduser("~/claude-memory/global/tools")
if os.path.exists(MEMORY_TOOLS): sys.path.insert(0, MEMORY_TOOLS)
sys.path.insert(0, SCRIPT_DIR)
from suggest_hook import load_hooks, score_hooks, generate_hook_config

def _get_tracker():
    try:
        from pipeline_tracker import PipelineTracker
        return PipelineTracker
    except ImportError:
        return None

def _tool_env():
    env = os.environ.copy()
    extra = [
        os.path.expanduser("~/nodejs/node-v22.14.0-win-x64"),
        "/h/Deepseek/.venv/Scripts",
        "/h/ffmpeg-2025-03-27-git-114fccc4a5-full_build/bin",
    ]
    p = env.get("PATH", "")
    for d in extra:
        if os.path.exists(d) and d not in p: p = d + os.pathsep + p
    env["PATH"] = p
    return env

def parse_cards(s):
    cards = []
    for item in s.split(","):
        p = item.strip().split(":", 1)
        if len(p) == 2: cards.append({"label": p[0].strip(), "value": p[1].strip()})
    while len(cards) < 4: cards.append({"label": "data"+str(len(cards)+1), "value": "..."})
    return cards[:4]

def pick_hook(title, subtitle, cards, feature, tags, auto=False, forced=None):
    if forced:
        cfg = generate_hook_config("_tmp_", forced) or {"type": forced}
        return forced, cfg
    article = {"title": title, "subtitle": subtitle, "dataCards": cards, "feature": feature, "tags": tags}
    scores = score_hooks(article)
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    if auto:
        best = ranked[0]
        cfg = generate_hook_config(article, best[0])
        return best[0], cfg if cfg else {"type": best[0]}
    hooks_data = {h["id"]: h for h in load_hooks()}
    print()
    print("推荐钩子:")
    for i, (hid, sc) in enumerate(ranked[:3]):
        h = hooks_data[hid]
        icon = "⭐" if sc >= 3 else "  "
        print(f"  {i+1}. {icon} {h['name']} ({hid})")
    choice = input("选哪个？[1-3, 默认1]: ").strip()
    try: idx = int(choice) - 1 if choice else 0
    except ValueError: idx = 0
    idx = max(0, min(idx, 2))
    sel = ranked[idx][0]
    cfg = generate_hook_config(article, sel)
    return sel, cfg if cfg else {"type": sel}

def update_articles(title, subtitle, cards, feature, platforms, cta, tags, hook_config):
    aid = "".join(c if c.isalnum() or c in "-_" else "-" for c in title.strip().lower()).strip("-")[:40] or "video"
    article = {"id": aid, "title": title, "subtitle": subtitle, "dataCards": cards,
               "feature": feature, "platforms": platforms, "cta": cta, "tags": tags, "hook": hook_config}
    articles = []
    if os.path.exists(ARTICLES_PATH):
        with open(ARTICLES_PATH, "r", encoding="utf-8") as f: articles = json.load(f)
    for i, a in enumerate(articles):
        if a["id"] == aid: articles[i] = article; break
    else: articles.append(article)
    with open(ARTICLES_PATH, "w", encoding="utf-8") as f: json.dump(articles, f, ensure_ascii=False, indent=2)
    return aid

def gen_assets(theme=None):
    gen = os.path.join(SCRIPT_DIR, "generate_assets.py")
    if not os.path.exists(gen): return True  # optional, skip if missing
    cmd = ["python", gen]
    if theme: cmd += ["--theme", theme]
    r = subprocess.run(cmd, cwd=PROJECT_DIR, capture_output=True, text=True, timeout=60, env=_tool_env())
    return r.returncode == 0

def gen_audio():
    gen = os.path.join(PROJECT_DIR, "templates", "generate_batch_final.py")
    if not os.path.exists(gen): gen = os.path.join(PROJECT_DIR, "scripts", "generate_batch.py")
    r = subprocess.run(["python", gen], cwd=PROJECT_DIR, capture_output=True, text=True, timeout=120, env=_tool_env())
    return r.returncode == 0

def render_vid(aid):
    npx = os.path.expanduser("~/nodejs/node-v22.14.0-win-x64/npx.cmd")
    if not os.path.exists(npx): npx = "npx"
    out = os.path.join(PROJECT_DIR, "out", f"{aid}.mp4")
    r = subprocess.run([npx, "remotion", "render", aid, out], cwd=PROJECT_DIR, capture_output=True, text=True, timeout=300, env=_tool_env())
    if r.returncode == 0 and os.path.exists(out): return out
    return None

def update_reg(aid, title, vpath, platforms, hook_type):
    if not os.path.exists(REGISTRY_PATH): return
    sys.path.insert(0, os.path.dirname(REGISTRY_PATH))
    from content_dashboard import RegistryManager
    reg = RegistryManager(REGISTRY_PATH)
    piece = reg.get_piece(aid)
    if not piece:
        reg.add_piece({"title": title, "type": "video", "file_path": vpath, "hook_type": hook_type})
    for plat in platforms:
        if plat in VIDEO_PLATFORMS:
            reg.update_platform(aid, plat, "pending")

def main():
    parser = argparse.ArgumentParser(description="视频生成一键管线")
    parser.add_argument("title", nargs="?")
    parser.add_argument("--subtitle", default="")
    parser.add_argument("--cards", default="")
    parser.add_argument("--feature", default="")
    parser.add_argument("--platforms", default="bilibili,douyin,channels")
    parser.add_argument("--cta", default="关注我们")
    parser.add_argument("--tags", default="AI")
    parser.add_argument("--hook")
    parser.add_argument("--auto", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-assets", action="store_true")
    parser.add_argument("--skip-audio", action="store_true")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--theme", help="Force theme (midnight-galaxy, ocean-depths, etc.)")
    parser.add_argument("--list-hooks", action="store_true")
    args = parser.parse_args()

    if args.list_hooks:
        for h in load_hooks(): print(f"[{h['id']}] {h['name']}")
        return
    if not args.title: parser.print_help(); return

    title = args.title; subtitle = args.subtitle
    cards = parse_cards(args.cards) if args.cards else [
        {"label": "d1", "value": "..."}, {"label": "d2", "value": "..."},
        {"label": "d3", "value": "..."}, {"label": "d4", "value": "..."}]
    feature = args.feature or subtitle or title
    platforms = [p.strip() for p in args.platforms.split(",") if p.strip()]
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]

    from pipeline_executor import PipelineExecutor, Step
    ex = PipelineExecutor(title=f"Video: {title[:30]}", hints={
        "assets": "generate cover+bg assets — check Pillow/font",
        "tts": "edge-tts fail — check network",
        "render": "npx fail — check node path (~/nodejs/)",
    })
    ctx = {}
    pipeline_steps = []

    # Step 1: hook
    def do_hook():
        hook_type, hook_config = pick_hook(title, subtitle, cards, feature, tags, args.auto, args.hook)
        ctx["hook_type"] = hook_type
        ctx["hook_config"] = hook_config
        return hook_type

    pipeline_steps.append(Step("hook", do_hook, retry=2, skip_on_failure=False))

    # Step 2: articles
    def do_articles():
        hook_config = ctx.get("hook_config") or {}
        aid = update_articles(title, subtitle, cards, feature, platforms, args.cta, tags, hook_config)
        ctx["aid"] = aid
        return aid

    pipeline_steps.append(Step("articles", do_articles, retry=2, skip_on_failure=False))

    # Step 3: assets (optional)
    if not args.skip_assets:
        pipeline_steps.append(Step("assets", lambda: gen_assets(args.theme), retry=3, skip=True))

    # Dry run: skip remaining
    if args.dry_run:
        ex.run_steps(pipeline_steps)
        print("dry-run done")
        return

    # Step 4: tts (optional)
    if not args.skip_audio:
        pipeline_steps.append(Step("tts", gen_audio, retry=2, skip=True))

    # Step 5: render (optional)
    if not args.skip_render:
        def do_render():
            vpath = render_vid(ctx.get("aid", ""))
            if not vpath:
                raise RuntimeError("render returned None")
            ctx["vpath"] = vpath
            return vpath
        pipeline_steps.append(Step("render", do_render, retry=2, skip=True))

    # Step 6: registry
    def do_registry():
        vpath = ctx.get("vpath")
        if vpath:
            update_reg(ctx["aid"], title, vpath, platforms, ctx.get("hook_type"))
    pipeline_steps.append(Step("registry", do_registry, retry=2))

    ex.run_steps(pipeline_steps)
    ex.print_report()

    vpath = ctx.get("vpath")
    print(f"done: {vpath or 'no video'}")

if __name__ == "__main__":
    main()
