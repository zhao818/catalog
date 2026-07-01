"""推文：微信「小微」来了！我一个工地工程师的48小时实测"""
import requests, json, os, re, sys
from PIL import Image, ImageDraw, ImageFont

# ── 1. Markdown → WeChat HTML ──
MD_PATH = os.path.expanduser(r'~\claude-memory\projects\draft-wechat-xiaowei-test.md')

with open(MD_PATH, 'r', encoding='utf-8') as f:
    md = f.read()

# 去掉开头的 YAML/标题行（--- ... --- 以及 # 标题）
md = re.sub(r'^# .+?\n', '', md)
md = re.sub(r'^> .+?\n', '', md, flags=re.MULTILINE)

lines = md.split('\n')
html_parts = []
in_section = False
section_buf = []
in_blockquote = False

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

    # ### 等 → 忽略（草稿内的注释标记）
    if stripped.startswith('### '):
        continue

    # 忽略 > 开头的注释行（如 > 公众号推送标题）
    if stripped.startswith('> ') and '公众号推送' in stripped:
        continue
    if stripped.startswith('> **') and '转发钩子' in stripped:
        continue

    # 行内块引用（> 开头）
    if stripped.startswith('> '):
        text = stripped[2:].strip()
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
        html_parts.append(
            f'<blockquote style="border-left:4px solid #c8a03c;padding:12px 16px;margin:16px 0;background:#faf8f2;color:#333;font-size:14px;line-height:1.8;">{text}</blockquote>'
        )
        continue

    # ## → 分区标题
    if stripped.startswith('## '):
        title_text = stripped[3:].strip().replace('**', '')
        html_parts.append(
            f'<section style="margin:32px 0 16px 0;padding:10px 0 10px 16px;background:#1a1a2e;border-left:5px solid #c8a03c;">'
            f'<p style="color:#ffffff;font-size:17px;font-weight:bold;margin:0;letter-spacing:2px;">{title_text}</p>'
            f'</section>'
        )
        continue

    # --- 分隔线
    if stripped == '---':
        html_parts.append('<p style="text-align:center;color:#c8a03c;margin:24px 0;">· · ·</p>')
        continue

    # 普通段落
    text = stripped
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\[(.+?)\]\(.+?\)', r'\1', text)  # 去链接
    html_parts.append(
        f'<p style="color:#333;font-size:15px;line-height:2.0;margin:0 0 12px 0;text-indent:2em;">{text}</p>'
    )

body_html = '\n'.join(html_parts)

# ── 2. 完整文章 HTML ──
FULL_HTML = f'''<section style="background:#1a1a2e;padding:32px 20px 28px 20px;margin-bottom:24px;">
<p style="color:#c8a03c;font-size:12px;letter-spacing:6px;text-align:center;margin:0 0 20px 0;">世 界 一 隅</p>
<p style="color:#ffffff;font-size:16px;line-height:2.2;text-align:center;margin:0;">
微信突然多了个绿色小图标<br>
点进去，它说「你好，我是小微」<br>
我心想：又来一个AI助手？<br>
<span style="color:#c8a03c;font-weight:bold;">测了48小时后，我收回这句话。</span>
</p>
</section>

{body_html}

<section style="background:#1a1a2e;padding:32px 20px 28px 20px;margin:24px 0;">
<p style="color:#c8a03c;font-size:12px;letter-spacing:6px;text-align:center;margin:0 0 20px 0;">世 界 一 隅</p>
<p style="color:#ffffff;font-size:16px;line-height:2.2;text-align:center;margin:0;">
绿色图标亮起来的时候<br>
很多人以为只是多了一个聊天入口<br>
<span style="color:#c8a03c;font-weight:bold;">却不知道，微信的底层逻辑已经变了。</span>
</p>
</section>

<section style="text-align:center;padding:24px 0 12px 0;">
<p style="color:#c8a03c;font-size:18px;margin:0 0 6px 0;">✦</p>
<p style="color:#999;font-size:13px;margin:0;line-height:1.8;">
<b style="color:#666;">美好需要创造</b><br>
一个会写代码的工地工程师<br>
研究AI提效，只写我用过的工具和踩过的坑<br>
2026年6月
</p>
</section>

<p style="color:#888;font-size:13px;line-height:1.8;margin:24px 0 0 0;padding:16px;border-top:1px solid #eee;">
📌 我整理了一份《微信小微GEO入门清单——公众号运营者3步准备指南》<br>
加我个人微信 zhao818（备注：GEO），免费发给你。
</p>'''

# ── 3. 生成封面 ──
def generate_cover():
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
            font_title = ImageFont.truetype(fp, 42)
            font_sub = ImageFont.truetype(fp, 18)
            break

    # 标题
    title = '小微48小时实测'
    if font_title:
        bbox = draw.textbbox((0, 0), title, font=font_title)
        tw = bbox[2] - bbox[0]
        draw.text(((900 - tw) // 2, 130), title, fill='#c8a03c', font=font_title)

    # 副标题
    sub = '工地工程师的微信AI实测手记'
    if font_sub:
        bbox = draw.textbbox((0, 0), sub, font=font_sub)
        sw = bbox[2] - bbox[0]
        draw.text(((900 - sw) // 2, 200), sub, fill='#ffffff', font=font_sub)

    # 署名
    author = '美好需要创造 · 2026.06'
    if font_sub:
        draw.text((670, 320), author, fill='#dcc05e', font=font_sub)

    cover_path = os.path.expanduser(r'~\claude-memory\projects\cover-xiaowei.jpg')
    img.save(cover_path, 'JPEG', quality=92)
    print(f'封面已生成: {cover_path}')
    return cover_path

cover_path = generate_cover()

# ── 4. 获取 access_token ──
env_file = os.path.expanduser('~/.env_wx')
secret = ''
with open(env_file) as f:
    for line in f:
        line = line.strip()
        if line.startswith('WX_APPSECRET'):
            secret = line.split('=', 1)[1].strip().strip('"').strip("'")
            break

if not secret:
    print("ERROR: WX_APPSECRET not found in ~/.env_wx")
    sys.exit(1)

appid = 'wx331b651c8159fdcb'
url = f'https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid={appid}&secret={secret}'
r = requests.get(url)
token_data = r.json()

if 'access_token' not in token_data:
    print(f"Token error: {token_data}")
    sys.exit(1)

access_token = token_data['access_token']
print('Token OK')

# ── 5. 上传封面 ──
with open(cover_path, 'rb') as f:
    r2 = requests.post(
        f'https://api.weixin.qq.com/cgi-bin/material/add_material?access_token={access_token}&type=image',
        files={'media': f}
    )
cover_result = r2.json()
print(f'封面上传: {cover_result}')

if 'media_id' not in cover_result:
    print("封面上传失败")
    sys.exit(1)

thumb_media_id = cover_result['media_id']

# ── 6. 创建草稿 ──
draft_url = f'https://api.weixin.qq.com/cgi-bin/draft/add?access_token={access_token}'
article = {
    'title': '小微48小时实测',
    'author': '美好需要创造',
    'digest': '微信AI「小微」实测，公众号运营者的GEO指南',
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
print(f'草稿推送结果: {json.dumps(result, indent=2, ensure_ascii=False)}')

if 'media_id' in result:
    print('\n✅ 草稿推送成功！media_id:', result['media_id'])
else:
    print('\n❌ 推送失败')
