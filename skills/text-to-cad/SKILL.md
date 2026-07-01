---
name: text-to-cad
description: 自然语言驱动 CAD 画图 — 支持 FreeCAD 宏（实时画图）和 ezdxf 独立方案（生成 DXF）。用户描述图形 → AI 生成代码 → 自动执行出图。
---

# Text-to-CAD：自然语言转 2D CAD

用自然语言描述你想画的图，AI 自动翻译成 CAD 命令并执行。支持两种方案：

| 方案 | 引擎 | 体验 | 输出 |
|------|------|------|------|
| **🅰️ FreeCAD 宏** | FreeCAD Draft API | 边说边画，实时看到 | .FCStd / .dxf |
| **🅱️ ezdxf 独立** | ezdxf + matplotlib | 命令行交互，预览窗口 | .dxf |

---

## 🚀 快速开始

### 方案 🅰️：FreeCAD 宏（推荐）

**1. 安装 FreeCAD 1.0+**
```
下载: https://www.freecad.org/downloads.php
国内加速: https://mirrors.tuna.tsinghua.edu.cn/github-release/FreeCAD/FreeCAD/
安装到: H:\FreeCAD (或任意路径)
```

**2. 安装依赖**
```powershell
# 在 FreeCAD 的 Python 里装 requests
H:\FreeCAD\bin\python.exe -m pip install requests
```

**3. 复制宏文件**
```
将 TextToCAD.FCMacro 复制到 FreeCAD 的 Macro 目录:
  %APPDATA%\FreeCAD\Macro\
```

**4. 配置 API（三选一）**

- **DeepSeek**（推荐，国内直连，便宜）：在 `%USERPROFILE%\.text_to_cad\config.json` 填 API key
- **桥接模式**（无需 API key）：我（AI）帮你生成代码
  - 修改 config: `"provider": "bridge"`
  - FreeCAD 宏把输入写到文件，我读取后写回代码

**5. 启动**
```
打开 FreeCAD → 宏 → 执行 TextToCAD.FCMacro
右侧出现面板 → 输入描述 → 点「绘制」
```

### 方案 🅱️：ezdxf 独立方案

```powershell
pip install ezdxf matplotlib requests
python cad_standalone.py --setup    # 配置 API
python cad_standalone.py            # 交互模式
```

---

## 📐 支持的描述示例

| 你说 | 画出来 |
|------|--------|
| `画一个 4m×3m 的矩形，左下角在原点` | 矩形 (0,0) → (4000,3000) |
| `在矩形右边挨着加一个 2m 宽的矩形` | 第二个矩形紧挨着 |
| `在中心画一个半径 500mm 的圆` | 圆在矩形中心 |
| `往左 1 米，往上 2 米画一条线` | 从当前点画线 |
| `给所有边标注尺寸` | 自动标注 |
| `把右边的矩形旋转 45 度` | 旋转 |
| `清空画布重新来` | 清空 |

---

## 🏗️ 架构

```
┌──────────────┐     ┌─────────────┐     ┌──────────────┐
│  用户输入     │ ──▶ │  LLM 翻译    │ ──▶ │  CAD 引擎    │
│  (自然语言)   │     │  (DeepSeek/  │     │  (FreeCAD /  │
│              │     │   GPT/桥接)   │     │   ezdxf)     │
└──────────────┘     └─────────────┘     └──────────────┘
                            ↑
                    桥接模式：AI 助手
                    (读取文件→生成代码→写回)
```

---

## 📁 文件清单

| 文件 | 用途 |
|------|------|
| `TextToCAD.FCMacro` | FreeCAD 宏 — 停靠面板 + LLM 调用 + 代码执行 |
| `cad_standalone.py` | 独立脚本 — ezdxf 生成 DXF，无需 FreeCAD |
| `cad_bridge.py` | 桥接服务 — 轮询文件，调 LLM 写回代码 |
| `text_to_cad_config.json` | API 配置模板 |

---

## 🔧 桥接模式详解

适合不想搞 API key 的场景，由 AI 助手（我）充当 LLM：

```
1. FreeCAD 宏/独立脚本 将用户输入写到:
   %USERPROFILE%\.text_to_cad\bridge\input.txt

2. AI 助手读取 input.txt，生成代码，写到:
   %USERPROFILE%\.text_to_cad\bridge\output.py
   并创建 done.txt 表示完成

3. FreeCAD 宏/独立脚本 检测到 done.txt
   → 读取 output.py → 执行 → 出图
```

### 手动触发桥接
```powershell
# 1. 写输入
echo "画一个5米的正方形" > %USERPROFILE%\.text_to_cad\bridge\input.txt

# 2. 告诉 AI 助手处理 (或让 cad_bridge.py --once 自动处理)

# 3. AI 生成代码后，FreeCAD 自动执行
```

---

## ⚙️ 配置说明

`%USERPROFILE%\.text_to_cad\config.json`:

```json
{
  "provider": "deepseek",      // deepseek | openai | custom | bridge
  "api_key": "sk-xxx",          // API 密钥
  "api_base": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",     // 模型名
  "temperature": 0.0,           // 0=精确 1=创意
  "max_tokens": 2048,
  "language": "zh",             // 输入语言
  "units": "mm",                // 单位
  "auto_execute": true,         // 自动执行代码
  "show_code": true             // 显示生成的代码
}
```
