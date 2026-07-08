"""
一键发文脚本 - DeepSeek搜索 + JSON起草 + 公众号推送 + Token计费
用法: python publish_one.py              # AI自动选题
      python publish_one.py "选题标题"    # 手动选题
"""
import sys, os, re, json, time
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# Token 计数器
TK_DIR = os.path.join(SCRIPT_DIR, "deepseek_tokenizer", "deepseek_v3_tokenizer")
_tk = None
def ct(text):
    global _tk
    if _tk is None:
        try:
            from transformers import AutoTokenizer
            _tk = AutoTokenizer.from_pretrained(TK_DIR, trust_remote_code=True)
        except: pass
    if _tk:
        try: return len(_tk.encode(text))
        except: pass
    return len(text)

def log(msg):
    print(f"  {msg}")

def main():
    topic = sys.argv[1] if len(sys.argv) > 1 else "AI编程效率提升"
    print(f"选题: {topic}")
    t0 = time.time()
    from deepseek_search import search as ds
    from gpt_search import search as gpt_search
    from pipeline_executor import PipelineExecutor, Step

    hints = {
        "搜索失败": "检查网络连接或 DeepSeek 搜索服务状态",
        "起草失败": "AI 生成异常，重试可能成功",
        "JSONDecode": "AI 输出格式异常，自动回退到纯文本",
    }
    ex = PipelineExecutor("一键发文", hints=hints)
    ctx = {}
    steps = []

    # Step 0: 自动选题 (如果需要)
    ctx["topic"] = topic
    def do_topic_selection():
        if len(sys.argv) <= 1:
            tp = "你是公众号「美好需要创造」的主编。定位：AI提效实战派。列出3个今天最适合发的选题。每行格式：1. 标题（<=9字）- 理由"
            tr = ds(tp)
            if tr.get("ok"):
                m = re.search(r'(?:^|\n)\s*1[.、]?\s*(.+?)(?:\s*[-–—]|\n|$)', tr["answer"])
                ctx["topic"] = m.group(1).strip()[:20] if m else tr["answer"].strip().split("\n")[0][:20]
                log(f"AI选题: {ctx['topic']}")
            else:
                raise RuntimeError(f"AI选题失败: {tr.get('error')}")
        return ctx["topic"]

    if len(sys.argv) <= 1:
        steps.append(Step("AI自动选题", do_topic_selection, retry=2, skip_on_failure=False))

    # Step 1: 搜索
    def do_search():
        topic = ctx["topic"]
        sp = f'搜索"{topic}"相关的最新观点、数据、案例。找出这个话题下面最反常识或最实用的3个发现。'
        r1 = gpt_search(sp, edge=True)
        if not r1.get("ok"):
            raise RuntimeError(f"搜索失败: {r1.get('error')}")
        ctx["search_prompt"] = sp
        ctx["intel"] = r1["answer"]
        log(f"GPT搜索 ({len(ctx['intel'])}字, in={ct(sp)} out={ct(ctx['intel'])} tok)")
        return "GPT搜索成功"
    steps.append(Step("GPT搜索", do_search, retry=2, skip_on_failure=False))

    # Step 2: 起草 (JSON输出)
    def do_draft():
        topic = ctx["topic"]
        intel = ctx["intel"]
        dp = f"""你是公众号作者「美好需要创造」。定位：AI提效实战派。选题：「{topic}」。参考资料：{intel[:600]}

直接输出一个JSON（不要```标记）：
{{"title":"标题<=9字","digest":"摘要<=17字","body":"## 壹 · 标题\n正文\n✦ 金句\n\n## 贰 · 标题\n正文\n✦ 金句\n\n## 叁 · 标题\n正文\n✦ 金句\n\n关注公众号「美好需要创造」，闲鱼搜「AI编程踩坑清单」"}}

语调接地气，不教学不说教。body中用##壹贰叁做章节，每章配✦金句独占一行。"""
        r2 = ds(dp)
        if not r2.get("ok"):
            raise RuntimeError(f"起草失败: {r2.get('error')}")
        raw = r2["answer"]
        ctx["draft_prompt"] = dp
        ctx["raw"] = raw
        log(f"起草 ({len(raw)}字, in={ct(dp)} out={ct(raw)} tok)")

        # 解析 JSON（V2：更健壮的提取 + 回退处理）
        raw_text = raw.strip()
        clean = re.sub(r'^```(?:json)?\s*\n?', '', raw_text)
        clean = re.sub(r'\n?```\s*$', '', clean)
        if not clean.startswith('{'):
            mj = re.search(r'\{[\s\S]*\}', clean)
            if mj: clean = mj.group(0)
            else: clean = raw_text

        title = ctx["topic"][:9]
        digest = title[:17]
        article = raw_text
        try:
            data = json.loads(clean)
            title = data.get('title', title)[:9]
            digest = data.get('digest', digest)[:17]
            body = data.get('body', '')
            if body:
                article = body
                log(f"JSON解析 OK | 标题:{title} | 摘要:{digest}")
            else:
                log("JSON解析 OK 但 body 为空")
        except json.JSONDecodeError:
            log("JSON解析失败，尝试修复...")
            unescaped = raw_text.replace('\\n', '\n').replace('\\t', '\t')
            if unescaped != raw_text:
                article = unescaped
                log(f"已转义 \\n (修复后 {len(article)}字)")
            else:
                log("无法修复，使用原始文本")

        ctx["title"] = title
        ctx["digest"] = digest
        ctx["article"] = article
        return title
    steps.append(Step("AI起草", do_draft, retry=2, skip_on_failure=False))

    # Step 3: 推送公众号
    def do_publish():
        from platforms.wechat import WechatPlatform
        wc = WechatPlatform()
        meta = {"title": ctx["title"], "description": ctx["digest"]}
        pub = wc.publish(meta, ctx["article"])
        mid = pub.get("media_id", "")
        if mid:
            ctx["media_id"] = mid
            log(f"草稿: {mid} (手动发布)")
        else:
            raise RuntimeError(f"推送失败: {pub}")
        return mid
    steps.append(Step("推送公众号", do_publish, retry=3, skip_on_failure=False))

    # Step 4: 登记
    def do_register():
        try:
            from content_dashboard import RegistryManager
            reg = RegistryManager()
            title = ctx["title"]
            existing = reg.find_by_title(title)
            mid = ctx.get("media_id", "")
            if existing:
                reg.update_platform(existing["id"], "wechat", "published" if mid else "failed")
                log(f"更新已有: {existing['id']}")
            else:
                new_id = reg.add_piece({"title": title, "digest": ctx["digest"], "type": "article"})
                reg.update_platform(new_id, "wechat", "published" if mid else "failed")
                log(f"新增: {new_id}")
        except Exception as e:
            log(f"登记失败: {e}")
    steps.append(Step("登记", do_register, retry=2))

    try:
        ex.run_steps(steps)
    finally:
        ex.print_report()
        # 计费汇总（即使某步失败也要执行）
        title = ctx.get("title", topic[:9])
        digest = ctx.get("digest", "")
        article = ctx.get("article", "")
        sp = ctx.get("search_prompt", "")
        dp = ctx.get("draft_prompt", "")
        intel = ctx.get("intel", "")
        raw = ctx.get("raw", "")
        elapsed = time.time() - t0
        ti = ct(sp) + ct(dp); to = ct(intel) + ct(raw)
        print(f"\n搞定 ({elapsed:.0f}s)")
        print(f"标题: {title} | 摘要: {digest} | 正文: {len(article)}字")
        print(f"Token: in={ti} out={to} total={ti+to}")
        print(f"费用: $0 (网页版免费) | 等效API费用: ${ti/1e6*0.14 + to/1e6*0.28:.6f}")

        # 写入仪表盘日志
        try:
            tlog = os.path.join(os.path.expanduser("~"), "token-usage.jsonl")
            with open(tlog, "a", encoding="utf-8") as f:
                json.dump({"timestamp": datetime.now(timezone.utc).isoformat(),
                            "model": "gpt-web", "input_tokens": ti, "output_tokens": to,
                            "cost_usd": 0, "topic": title}, f, ensure_ascii=False)
                f.write("\n")
        except: pass

if __name__ == "__main__":
    main()
