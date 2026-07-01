import sys
sys.path.insert(0, r'C:\Users\zhaot\claude-memory\global\tools')
from wechat_cover_template import generate_cover
generate_cover(title="踩坑宝典", subtitle="16条结构化踩坑经验", category="工具", date="2026.06.13", output=r"C:\Users\zhaot\cover_pitfalls.jpg")
print("cover generated: C:\\Users\\zhaot\\cover_pitfalls.jpg")
