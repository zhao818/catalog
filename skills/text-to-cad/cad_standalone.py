#!/usr/bin/env python3
# ============================================================
# cad_standalone.py — 独立文本转 2D CAD（无需 FreeCAD）
# ============================================================
# 用法：
#   pip install ezdxf matplotlib requests
#   python cad_standalone.py                          # 交互模式
#   python cad_standalone.py "画一个3米×4米的矩形"     # 单次模式
#   python cad_standalone.py --bridge                 # 文件桥接监听模式
#
# 输出：output.dxf（任何 CAD 软件都能打开）
# ============================================================

import os
import sys
import json
import re
import math
import time
import signal
import traceback
from pathlib import Path
from typing import Optional, Tuple, List

# ---- 配置目录 ----
CONFIG_DIR = Path.home() / ".text_to_cad"
CONFIG_FILE = CONFIG_DIR / "config.json"
BRIDGE_DIR = CONFIG_DIR / "bridge"
BRIDGE_INPUT = BRIDGE_DIR / "input.txt"
BRIDGE_OUTPUT = BRIDGE_DIR / "output.py"
BRIDGE_DONE = BRIDGE_DIR / "done.txt"

DEFAULT_CONFIG = {
    "provider": "deepseek",
    "api_key": "",
    "api_base": "https://api.deepseek.com/v1",
    "model": "deepseek-chat",
    "temperature": 0.0,
    "max_tokens": 2048,
    "language": "zh",
    "units": "mm",
    "dxf_output": "output.dxf",
    "system_prompt_zh": """你是一个 2D CAD 制图专家。用户用自然语言描述图形，你输出 ezdxf Python 代码生成 DXF 文件。

## 环境
```python
import ezdxf
import math

# 创建文档
doc = ezdxf.new("R2010")  # DXF R2010 格式
msp = doc.modelspace()     # 模型空间

# 图层
layer = "0"  # 默认图层

# === 基本图形 ===
msp.add_line((x1, y1), (x2, y2))                     # 直线
msp.add_lwpolyline([(x1,y1), (x2,y2), ...])           # 多段线
msp.add_circle((cx, cy), radius)                       # 圆
msp.add_arc((cx, cy), radius, start_angle, end_angle)  # 弧（角度是度）
msp.add_ellipse((cx, cy), (major_axis_x, major_axis_y), ratio, start=0, end=360)  # 椭圆
msp.add_text("文字", height=100).set_placement((x, y))  # 文字

# 矩形用多段线 (封闭)
msp.add_lwpolyline([(x,y), (x+w,y), (x+w,y+h), (x,y+h)], close=True)

# === 标注 ===
msp.add_aligned_dim(p1=(x1,y1), p2=(x2,y2), distance=offset).render()

# === 图层 ===
doc.layers.add(name="墙壁", color=1)  # 颜色: 1=红 2=黄 3=绿 4=青 5=蓝 6=粉 7=白
msp.add_line(...).dxf.layer = "墙壁"

# === 保存 ===
doc.saveas("output.dxf")

## 规则
1. 单位: 毫米。用户说"米"=1000，"厘米"=10
2. 只输出 Python 代码，不要解释、不要 markdown
3. 代码最后必须包含 doc.saveas("output.dxf")
4. 用 lwpolyline 画矩形、多边形，不要逐条画线（除非用户明确要求）
5. 所有坐标从 (0, 0) 开始，除非用户指定其他位置
6. 保持代码简洁清晰
""",
}


# ---- 工具函数 ----
def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    BRIDGE_DIR.mkdir(parents=True, exist_ok=True)
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        for k, v in DEFAULT_CONFIG.items():
            cfg.setdefault(k, v)
        return cfg
    else:
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)


def save_config(cfg):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def call_llm(prompt: str, cfg: dict) -> str:
    """调用 LLM API"""
    import requests

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['api_key']}",
    }
    body = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": cfg["system_prompt_zh"]},
            {"role": "user", "content": prompt},
        ],
        "temperature": cfg["temperature"],
        "max_tokens": cfg["max_tokens"],
    }
    url = f"{cfg['api_base'].rstrip('/')}/chat/completions"
    resp = requests.post(url, headers=headers, json=body, timeout=60)
    resp.raise_for_status()
    code = resp.json()["choices"][0]["message"]["content"].strip()
    # 清理 markdown
    code = re.sub(r'^```(?:python)?\s*\n?', '', code)
    code = re.sub(r'\n?```\s*$', '', code)
    return code


def execute_dxf_code(code: str, output_path: str = "output.dxf") -> Tuple[bool, str]:
    """执行 ezdxf 代码"""
    try:
        exec_globals = {"__builtins__": __builtins__}
        exec(code, exec_globals)
        return True, f"✅ DXF 已保存到 {output_path}"
    except Exception as e:
        return False, f"❌ 错误: {traceback.format_exc()}"


def preview_dxf(filepath: str):
    """用 matplotlib 预览 DXF"""
    try:
        import ezdxf
        from ezdxf.addons.drawing import RenderContext, Frontend
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
        import matplotlib.pyplot as plt

        doc = ezdxf.readfile(filepath)
        msp = doc.modelspace()

        fig, ax = plt.subplots(figsize=(10, 8))
        ctx = RenderContext(doc)
        backend = MatplotlibBackend(ax)
        Frontend(ctx, backend).draw_layout(msp, finalize=True)

        ax.set_aspect("equal")
        ax.set_title(f"预览: {filepath}")
        ax.grid(True, alpha=0.3)
        plt.tight_layout()
        plt.show()
    except ImportError:
        print("⚠ matplotlib 未安装，跳过预览。pip install matplotlib")


def check_deps():
    """检查依赖"""
    missing = []
    try:
        import ezdxf
    except ImportError:
        missing.append("ezdxf")
    try:
        import requests
    except ImportError:
        missing.append("requests")

    if missing:
        print(f"⚠ 缺少依赖: {', '.join(missing)}")
        print(f"  安装: pip install {' '.join(missing)}")
        return False
    return True


# ---- 交互模式 ----
def interactive_mode(cfg: dict):
    """交互式命令行循环"""
    print("\n" + "=" * 60)
    print("  🎨 Text-to-CAD (Standalone) — 自然语言生成 DXF")
    print("=" * 60)
    print(f"  模式: {cfg['provider']} | 模型: {cfg['model']}")
    print(f"  输出: {cfg['dxf_output']}")
    print()
    print("  输入描述开始画图（输入 /help 查看帮助，/quit 退出）")
    print("  例如: 画一个 4 米 × 3 米的矩形")
    print("=" * 60 + "\n")

    while True:
        try:
            user_input = input("📐 > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n👋 再见！")
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            cmd = user_input[1:].lower()
            if cmd in ("q", "quit", "exit"):
                print("👋 再见！")
                break
            elif cmd in ("h", "help"):
                print("""
命令:
  /quit, /q    退出
  /preview     预览上次生成的 DXF
  /export 路径  导出到指定路径
  /clear       清空上下文
  /config      显示当前配置
  /mode api    切换到 API 模式
  /mode bridge 切换到桥接模式
输入描述直接画图，如：
  画一个 6m×4m 的矩形，中心在原点
  在矩形右上角画一个半径 500mm 的圆
  给所有边加上尺寸标注
""")
                continue
            elif cmd == "preview":
                preview_dxf(cfg["dxf_output"])
                continue
            elif cmd.startswith("export "):
                dest = cmd[7:].strip()
                import shutil
                shutil.copy(cfg["dxf_output"], dest)
                print(f"✅ 已导出到 {dest}")
                continue
            elif cmd == "config":
                print(json.dumps({k: v for k, v in cfg.items() if k != "api_key"}, indent=2, ensure_ascii=False))
                continue
            elif cmd == "clear":
                print("✅ 上下文已清空")
                continue
            else:
                print(f"未知命令: {cmd}，输入 /help 查看帮助")
                continue

        # 调用 LLM
        print("⏳ 思考中...", end="\r")
        try:
            code = call_llm(user_input, cfg)
            print(" " * 20, end="\r")  # 清除状态行
            print("📋 生成的代码:")
            print("-" * 40)
            print(code)
            print("-" * 40)

            success, msg = execute_dxf_code(code, cfg["dxf_output"])
            print(msg)

            if success:
                # 尝试预览
                try:
                    preview_dxf(cfg["dxf_output"])
                except:
                    pass

        except Exception as e:
            print(f"\n❌ 错误: {e}")


# ---- 文件桥接监听模式 ----
def bridge_listen_mode(cfg: dict):
    """监听文件桥接，处理输入并写回输出（供 AI Agent 调用）"""
    print("\n🔗 桥接监听模式启动")
    print(f"  监听目录: {BRIDGE_DIR}")
    print(f"  等待 {BRIDGE_INPUT} 出现...")
    print("  (Ctrl+C 退出)\n")

    processed = set()

    try:
        while True:
            if BRIDGE_INPUT.exists():
                mtime = BRIDGE_INPUT.stat().st_mtime
                if mtime not in processed:
                    processed.add(mtime)
                    # 只保留最近 20 个
                    if len(processed) > 20:
                        processed = set(sorted(processed)[-20:])

                    with open(BRIDGE_INPUT, "r", encoding="utf-8") as f:
                        prompt = f.read().strip()

                    if prompt:
                        print(f"📩 收到: {prompt[:80]}...")
                        try:
                            code = call_llm(prompt, cfg)
                            with open(BRIDGE_OUTPUT, "w", encoding="utf-8") as f:
                                f.write(code)
                            with open(BRIDGE_DONE, "w") as f:
                                f.write("ok")
                            print(f"✅ 代码已写回 {BRIDGE_OUTPUT}")
                        except Exception as e:
                            print(f"❌ 错误: {e}")
                            with open(BRIDGE_DONE, "w") as f:
                                f.write(f"error: {e}")

            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n👋 桥接监听已停止")


# ---- 主入口 ----
def main():
    cfg = load_config()

    # 命令行参数处理
    if len(sys.argv) > 1:
        arg = sys.argv[1]

        if arg == "--bridge":
            if not check_deps():
                sys.exit(1)
            bridge_listen_mode(cfg)
            return

        elif arg == "--setup":
            setup_wizard(cfg)
            return

        else:
            # 单次模式：直接处理命令行参数
            if not check_deps():
                sys.exit(1)
            user_input = " ".join(sys.argv[1:])
            print(f"📐 输入: {user_input}")
            try:
                code = call_llm(user_input, cfg)
                print("\n📋 生成的代码:")
                print(code)
                success, msg = execute_dxf_code(code, cfg["dxf_output"])
                print(msg)
                if success:
                    preview_dxf(cfg["dxf_output"])
            except Exception as e:
                print(f"❌ 错误: {e}")
                sys.exit(1)
            return

    # 默认：交互模式
    if not check_deps():
        print("\n💡 提示: 安装依赖后重新运行:")
        print("   pip install ezdxf matplotlib requests")
        print("   然后: python cad_standalone.py")
        sys.exit(1)

    interactive_mode(cfg)


def setup_wizard(cfg: dict):
    """配置向导"""
    print("\n🔧 Text-to-CAD 配置向导\n")

    print("选择 LLM 后端:")
    print("  1. DeepSeek (推荐, 便宜)")
    print("  2. OpenAI")
    print("  3. 自定义 OpenAI 兼容 API")
    print("  4. 桥接模式 (通过文件与 AI 通信)")
    choice = input("选择 [1]: ").strip() or "1"

    if choice == "1":
        cfg["provider"] = "deepseek"
        cfg["api_base"] = "https://api.deepseek.com/v1"
        cfg["model"] = "deepseek-chat"
    elif choice == "2":
        cfg["provider"] = "openai"
        cfg["api_base"] = "https://api.openai.com/v1"
        cfg["model"] = "gpt-4o-mini"
    elif choice == "4":
        cfg["provider"] = "bridge"
        print("✅ 桥接模式 — 输入会写入文件，由 AI 处理")
        save_config(cfg)
        return
    else:
        cfg["provider"] = "custom"

    api_key = input("API Key: ").strip()
    if api_key:
        cfg["api_key"] = api_key

    # 测试连接
    if cfg["provider"] != "bridge" and cfg["api_key"]:
        print("⏳ 测试连接...")
        try:
            import requests
            headers = {
                "Authorization": f"Bearer {cfg['api_key']}",
                "Content-Type": "application/json",
            }
            url = f"{cfg['api_base'].rstrip('/')}/chat/completions"
            resp = requests.post(url, headers=headers, json={
                "model": cfg["model"],
                "messages": [{"role": "user", "content": "test"}],
                "max_tokens": 5,
            }, timeout=10)
            if resp.status_code == 200:
                print("✅ 连接成功！")
            else:
                print(f"⚠ API 返回 {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            print(f"⚠ 连接测试失败: {e}")

    save_config(cfg)
    print(f"✅ 配置已保存到 {CONFIG_FILE}")


if __name__ == "__main__":
    main()
