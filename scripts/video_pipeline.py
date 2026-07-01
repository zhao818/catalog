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

    steps = ["hook", "articles", "assets", "tts", "render", "registry"]
    Tracker = _get_tracker()
    pt = None
    if Tracker:
        pt = Tracker(steps, title=f"Video: {title}", hints={
            "assets": "generate cover+bg assets",
            "tts": "edge-tts fail -> check network",
            "render": "npx fail -> check node path",
        })

    try:
        if pt: pt.start("hook")
        hook_type, hook_config = pick_hook(title, subtitle, cards, feature, tags, args.auto, args.hook)
        if pt: pt.done("hook", hook_type)

        if pt: pt.start("articles")
        aid = update_articles(title, subtitle, cards, feature, platforms, args.cta, tags, hook_config)
        if pt: pt.done("articles", aid)

        if not args.skip_assets:
            if pt: pt.start("assets")
            ok = gen_assets(args.theme)
            if pt: pt.done("assets", "ok" if ok else "partial")
        else:
            if pt: pt.done("assets", "skip")

        if args.dry_run:
            for s in ["assets", "tts", "render", "registry"]:
                if pt: pt.done(s, "skip")
            print("dry-run done")
            return

        if not args.skip_audio:
            if pt: pt.start("tts")
            ok = gen_audio()
            if pt: pt.done("tts", "ok" if ok else "partial")
        else:
            if pt: pt.done("tts", "skip")

        vpath = None
        if not args.skip_render:
            if pt: pt.start("render")
            vpath = render_vid(aid)
            if pt:
                if vpath: pt.done("render", f"{os.path.getsize(vpath)/1024/1024:.1f}mb")
                else: pt.error("render", "failed")
        else:
            if pt: pt.done("render", "skip")

        if vpath:
            if pt: pt.start("registry")
            update_reg(aid, title, vpath, platforms, hook_type)
            if pt: pt.done("registry", f"{len(platforms)}p")

        print(f"done: {vpath or 'no video'}")

    finally:
        if pt: pt.__exit__(None, None, None)

if __name__ == "__main__":
    main()
