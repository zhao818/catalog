"""
知乎长尾引流 — 搜相关问题 → 匹配已有内容 → 生成回答草稿
============================================================
集成到「开始运营」步骤①情报采集。

用法:
  python zhihu_answer_search.py                    # 列出高价值问题
  python zhihu_answer_search.py --draft            # 生成回答草稿
"""
import sys, os, json, re, time
sys.path.insert(0, os.path.dirname(__file__))

ZHIHU_SEARCH_URL = "https://www.zhihu.com/search?type=content&q="
TARGET_QUERIES = [
    "Claude Code 踩坑",
    "AI编程 MCP 配置",
    "Cursor 使用技巧",
    "Claude Code Hooks",
    "AI编程 工程化",
    "Claude Code 规则",
    "AI编程 workflow",
    "MCP Server 搭建",
]

SOFT_TRAFFIC = """
---
💡 更多AI编程实战经验，关注公众号「美好需要创造」
📦 AI编程踩坑知识库：闲鱼搜「AI编程踩坑清单」
"""


def search_questions():
    """搜索高价值问题"""
    for query in TARGET_QUERIES:
        print(f"\n🔍 {query}")
        print("-" * 40)
        # 用元宝搜索（复用已有工具）
        import subprocess
        result = subprocess.run(
            ["python", os.path.join(SCRIPT_DIR, "yuanbao_search.py"), "-r",
             f"搜索知乎上关于'{query}'的高浏览低回答的问题，列出前5个问题标题和链接"],
            capture_output=True, text=True, timeout=120,
            cwd=os.path.join(os.path.dirname(__file__), "..")
        )
        print(result.stdout[:500] if result.stdout else "无结果")
        time.sleep(2)


def generate_draft(question_title: str):
    """为具体问题生成回答草稿"""
    print(f"\n📝 生成草稿: {question_title}")
    print("-" * 40)
    # 匹配已有踩坑内容
    memory_dir = os.path.expanduser("~/claude-memory/pitfalls")
    pitfalls = []
    if os.path.exists(memory_dir):
        for f in os.listdir(memory_dir)[:5]:
            if f.endswith(".md"):
                pitfalls.append(f.replace(".md", ""))
    print(f"可引用素材: {pitfalls}")
    print(f"\n草稿结构:\n1. 直接回答问题\n2. 引用具体踩坑案例\n3. 给出可操作方案\n4. {SOFT_TRAFFIC}")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--question", type=str)
    args = parser.parse_args()

    if args.question:
        generate_draft(args.question)
    else:
        search_questions()


if __name__ == "__main__":
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    main()
