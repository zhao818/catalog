"""
推文：OfficeCLI — 给AI装上操作办公文件的手
管线：润色→Markdown→HTML→封面→Token→上传→草稿箱
"""
import requests, json, os, re, sys
from PIL import Image, ImageDraw, ImageFont

# 管线追踪
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_tracker import PipelineTracker

HINTS = {
    "HTTP 500": "检查图片尺寸是否超过10MB，或网络代理是否正常",
    "timeout": "上传超时通常因为文件过大或网络不稳定",
    "SSL": "SSL失败 → git config --global http.proxy http://127.0.0.1:7897",
    "encoding": "中文乱码 → 用 json.dumps(data, ensure_ascii=False).encode('utf-8')",
    "access_token": "Token获取失败，检查 ~/.env_wx 中的 appsecret",
}

STEPS = ["读取文章", "转HTML排版", "生成封面", "获取Token", "上传封面", "创建草稿"]

# ── 1. Markdown → WeChat HTML ──
MD_PATH = os.path.expanduser(r'~\claude-memory\projects\draft-officecli.md')

with PipelineTracker(STEPS, title="公众号发布：OfficeCLI", hints=HINTS) as pt:
    # ── Step 1: 读取文章 ──
    pt.start("读取文章")
    with open(MD_PATH, 'r', encoding='utf-8') as f:
        md = f.read()
    pt.done("读取文章", f"{len(md)} 字符")

    # ── Step 2: 转HTML排版 ──
    pt.start("转HTML排版")

    # 提取 meta 信息（YAML 注释行）
    digest_match = re.search(r'<!-- 公众号推送标题：(.+?)\|摘要：(.+?)\|', md)
    title_str = digest_match.group(1).strip() if digest_match else "AI办公新神器"
    digest_str = digest_match.group(2).strip() if digest_match else "让AI直接读写Office文件"

    # 去掉 frontmatter 注释行
    md = re.sub(r'<!--.*?-->', '', md, flags=re.DOTALL)
    md = re.sub(r'^# .+?\n', '', md)
    md = re.sub(r'^> \*\*.*?\*\*\n', '', md, flags=re.MULTILINE)
    md = re.sub(r'^> .+?\n', '', md, flags=re.MULTILINE)

    lines = md.split('\n')
    html_parts = []
    in_section = False
    section_buf = []

    for line in lines:
        # 保留已有 HTML section 块
        if '<section' in line:
            in_section = True
            section_buf = [line]
            continue
        if in_section:
            section_buf.append(line)
            if '</section>' in line:
                html_parts.append('\n'.join(section_buf))
                in_section = False
                section_buf = []
            continue

        stripped = line.strip()
        if not stripped:
            continue

        # 忽略注释
        if stripped.startswith('### '):
            continue
        if stripped.startswith('<!--'):
            continue

        # 行内块引用（> 开头）
        if stripped.startswith('> '):
            text = stripped[2:].strip()
            text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
            html_parts.append(
                f'<blockquote style="border-left:4px solid #c8a03c;padding:12px 16px;margin:16px 0;background:#faf8f2;color:#333;font-size:14px;line-height:1.8;">{text}</blockquote>'
            )
            continue

        # 金句（✦ 开头）
        if stripped.startswith('✦ '):
            text = stripped[2:].strip()
            text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
            html_parts.append(
                f'<p style="color:#c8a03c;font-size:15px;line-height:2.0;margin:16px 0;text-align:center;text-indent:0;">✦ {text}</p>'
            )
            continue

        # ## → 分区标题（品牌风格：蓝底白字+金左边框）
        if stripped.startswith('## '):
            title_text = stripped[3:].strip().replace('**', '')
            html_parts.append(
                f'<section style="margin:32px 0 16px 0;padding:10px 0 10px 16px;background:#1a1a2e;border-left:5px solid #c8a03c;">'
                f'<p style="color:#ffffff;font-size:17px;font-weight:bold;margin:0;letter-spacing:2px;">{title_text}</p>'
                f'</section>'
            )
            continue

        # --- 分隔线
        if stripped == '---' or stripped.startswith('---'):
            html_parts.append('<p style="text-align:center;color:#c8a03c;margin:24px 0;">· · ·</p>')
            continue

        # 无序列表
        if stripped.startswith('- '):
            text = stripped[2:].strip()
            text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
            html_parts.append(
                f'<p style="color:#333;font-size:15px;line-height:2.0;margin:0 0 8px 0;padding-left:1em;text-indent:0;">• {text}</p>'
            )
            continue

        # 普通段落
        text = stripped
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
        text = re.sub(r'\[(.+?)\]\(.+?\)', r'\1', text)
        html_parts.append(
            f'<p style="color:#333;font-size:15px;line-height:2.0;margin:0 0 12px 0;text-indent:2em;">{text}</p>'
        )

    body_html = '\n'.join(html_parts)

    # ── 2. 完整文章 HTML ──
    FULL_HTML = f'''<section style="background:#1a1a2e;padding:32px 20px 28px 20px;margin-bottom:24px;">
<p style="color:#c8a03c;font-size:12px;letter-spacing:6px;text-align:center;margin:0 0 20px 0;">AI 提效实战派</p>
<p style="color:#ffffff;font-size:16px;line-height:2.2;text-align:center;margin:0;">
13K人星标的免费工具<br>
让AI替你填表、写报告、做PPT<br>
<span style="color:#c8a03c;font-weight:bold;">直接读写Word/Excel/PPT，连Office都不用装</span>
</p>
</section>

{body_html}

<section style="background:#1a1a2e;padding:32px 20px 28px 20px;margin:24px 0;">
<p style="color:#c8a03c;font-size:12px;letter-spacing:6px;text-align:center;margin:0 0 20px 0;">AI 提效实战派</p>
<p style="color:#ffffff;font-size:16px;line-height:2.2;text-align:center;margin:0;">
管线跑通一条，省一块时间<br>
跑通十条，加班这两个字就可以删了<br>
<span style="color:#c8a03c;font-weight:bold;">今晚就从第一条管线开始</span>
</p>
</section>

<section style="text-align:center;padding:24px 0 12px 0;">
<p style="color:#c8a03c;font-size:18px;margin:0 0 6px 0;">✦</p>
<p style="color:#999;font-size:13px;margin:0;line-height:1.8;">
<b style="color:#666;">美好需要创造</b><br>
一个会写代码的工地工程师<br>
研究AI提效，只写我用过的工具和踩过的坑<br>
2026年7月
</p>
</section>

<p style="color:#888;font-size:13px;line-height:1.8;margin:24px 0 0 0;padding:16px;border-top:1px solid #eee;">
📌 我整理了一份《AI办公管线起步指南》<br>
加我个人微信 tianbing818（备注：管线），免费发给你。
</p>'''

    pt.done("转HTML排版", f"共 {len(FULL_HTML)} 字符 HTML")

    # ── 3. 生成封面 ──
    pt.start("生成封面")
    cover_path = os.path.expanduser(r'~\claude-memory\projects\cover-officecli.jpg')

    img = Image.new('RGB', (900, 383), '#1a1a2e')
    draw = ImageDraw.Draw(img)

    # 微软雅黑
    font_paths = [
        r'C:\Windows\Fonts\msyh.ttc',
        r'C:\Windows\Fonts\msyhbd.ttc',
    ]
    font_title = None
    font_sub = None
    for fp in font_paths:
        if os.path.exists(fp):
            font_title = ImageFont.truetype(fp, 44)
            font_sub = ImageFont.truetype(fp, 18)
            break

    # 标题
    title = 'AI办公新神器'
    if font_title:
        bbox = draw.textbbox((0, 0), title, font=font_title)
        tw = bbox[2] - bbox[0]
        draw.text(((900 - tw) // 2, 110), title, fill='#c8a03c', font=font_title)

    # 副标题
    sub = '给AI装上操作办公文件的手'
    if font_sub:
        bbox = draw.textbbox((0, 0), sub, font=font_sub)
        sw = bbox[2] - bbox[0]
        draw.text(((900 - sw) // 2, 190), sub, fill='#ffffff', font=font_sub)

    # 荣誉徽章
    badge = '⭐ 13K GitHub Stars'
    if font_sub:
        draw.text((60, 290), badge, fill='#dcc05e', font=font_sub)

    # 署名
    author = '美好需要创造 · 2026.07'
    if font_sub:
        draw.text((670, 320), author, fill='#dcc05e', font=font_sub)

    img.save(cover_path, 'JPEG', quality=92)
    pt.done("生成封面", f"已保存 cover-officecli.jpg ({os.path.getsize(cover_path)//1024}KB)")

    # ── 4. 获取 access_token ──
    pt.start("获取Token")
    env_file = os.path.expanduser('~/.env_wx')
    secret = ''
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if line.startswith('WX_APPSECRET'):
                secret = line.split('=', 1)[1].strip().strip('"').strip("'")
                break

    if not secret:
        pt.error("获取Token", "WX_APPSECRET not found in ~/.env_wx")
        sys.exit(1)

    appid = 'wx331b651c8159fdcb'
    url = f'https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid={appid}&secret={secret}'
    r = requests.get(url)
    token_data = r.json()

    if 'access_token' not in token_data:
        pt.error("获取Token", f"微信API返回: {token_data}")
        sys.exit(1)

    access_token = token_data['access_token']
    pt.done("获取Token", f"{access_token[:15]}...")

    # ── 5. 上传封面 ──
    pt.start("上传封面")
    with open(cover_path, 'rb') as f:
        r2 = requests.post(
            f'https://api.weixin.qq.com/cgi-bin/material/add_material?access_token={access_token}&type=image',
            files={'media': f}
        )
    cover_result = r2.json()
    pt.log("上传封面", f"返回: {cover_result}")

    if 'media_id' not in cover_result:
        pt.error("上传封面", f"失败: {cover_result.get('errmsg', 'unknown')}")
        sys.exit(1)

    thumb_media_id = cover_result['media_id']
    pt.done("上传封面", f"media_id: {thumb_media_id[:15]}...")

    # ── 6. 创建草稿 ──
    pt.start("创建草稿")
    draft_url = f'https://api.weixin.qq.com/cgi-bin/draft/add?access_token={access_token}'
    article = {
        'title': title_str,
        'author': '美好需要创造',
        'digest': digest_str,
        'content': FULL_HTML,
        'content_source_url': '',
        'thumb_media_id': thumb_media_id,
        'need_open_comment': 1,
        'only_fans_can_comment': 0,
        'show_cover_pic': 1,
    }
    data = {'articles': [article]}
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    r3 = requests.post(draft_url, data=json.dumps(data, ensure_ascii=False).encode('utf-8'), headers=headers)
    result = r3.json()
    pt.log("创建草稿", f"返回: {json.dumps(result, ensure_ascii=False)}")

    if 'media_id' in result:
        pt.done("创建草稿", f"✅ 成功！media_id: {result['media_id'][:20]}...")
        print(f'\n🎉 草稿推送成功！media_id: {result["media_id"]}')
    else:
        pt.error("创建草稿", f"失败: {result.get('errmsg', 'unknown')}")
        sys.exit(1)

print("\n✅ 管线运行完毕！草稿已存入微信公众号后台，登录公众平台编辑即可发布。")
