---
name: video-pipeline
description: 视频一键生成管线。Remotion 渲染，完整 6 步流程（hook→articles→assets→tts→render→registry）。内置 10 套主题配色+封面生成。脚本: video_pipeline.py。触发: 生成视频、做视频、视频管线、视频制作、remotion、素材生成、视频封面、发布视频。任何时候用户要生成视频内容，必须用此技能。
---

# 视频一键生成管线

## 一键运行

```powershell
cd $env:USERPROFILE\projects\remotion-video-platform\scripts
python video_pipeline.py "视频标题" --auto                          # 全自动
python video_pipeline.py "视频标题" --auto --theme midnight-galaxy  # 指定主题
python video_pipeline.py "视频标题" --auto --skip-assets            # 跳过素材（纯代码背景）
```

## 管线流程

```
[0/6] Hook选择 → [1/6] 文章注册 → [2/6] 素材生成 → [3/6] TTS+BGM → [4/6] Remotion渲染 → [5/6] 注册表更新
```

| 步骤 | 脚本 | 产出 |
|------|------|------|
| Hook | `suggest_hook.py` (内嵌) | 8种钩子自动匹配 |
| Articles | `video_pipeline.py` | `data/articles.json` 更新 |
| Assets | `generate_assets.py` | 封面+背景 `public/assets/{id}/` |
| TTS | `templates/generate_batch_final.py` | `public/bgm_{id}.wav` |
| Render | `npx remotion render` | `out/{id}.mp4` |
| Registry | `content_registry.json` | 发布状态登记 |

## 技术实现

| 组件 | 路径 | 备注 |
|------|------|------|
| 管线入口 | `scripts/video_pipeline.py` | 6步 PipelineTracker 可视化 |
| 素材生成 | `scripts/generate_assets.py` | Pillow 封面+背景，10套主题 |
| 视频模板 | `src/PromoVideo.tsx` | 4场景 Remotion，有素材优先用素材 |
| 钩子入口 | `src/scenes/HookIntro.tsx` | 前3秒4种视觉风格 |
| TTS音频 | `templates/generate_batch_final.py` | edge-tts + lo-fi BGM合成 |
| 注册表 | `~/world-corner-blog/scripts/content_registry.json` | 统一走 RegistryManager |
| Node.js | `~/nodejs/node-v22.14.0-win-x64/npx.cmd` | Remotion 渲染 |

## 素材生成（新增）

```powershell
cd $env:USERPROFILE\projects\remotion-video-platform
python scripts/generate_assets.py                    # 所有视频
python scripts/generate_assets.py --id article-id    # 单个
python scripts/generate_assets.py --theme ocean-depths  # 指定主题
```

**产出 (每视频 5 个文件)**：
- `cover.png` — 1080×1920 竖版封面（canvas-design 风格）
- `bg_main.png` — 点阵背景（替代代码SVG）
- `bg_gradient.png` — 渐变背景（Outro场景）
- `bg_accent_bar.png` — 金色强调线
- `theme.json` — 主题配色元数据

**10 套主题**：`midnight-galaxy` / `ocean-depths` / `sunset-boulevard` / `forest-canopy` / `modern-minimalist` / `golden-hour` / `arctic-frost` / `desert-rose` / `tech-innovation` / `botanical-garden`

钩子类型自动映射主题（如 `benefit-first→golden-hour`，`crisis→sunset-boulevard`），无钩子默认 `modern-minimalist`。

## 视频模板结构

```
PromoVideo.tsx (1080×1920, 30fps, 25s/750帧)
  ├─ Scene 1 (0-3s): HookIntro 或 标题开场
  ├─ Scene 2 (3-14.5s): 数据卡片 (4格)
  ├─ Scene 3 (14.5-20s): 金句/Feature
  └─ Scene 4 (20-25s): Outro 品牌卡

AssetBackground 组件：
  有 assetsDir → 加载 bg_main.png (静态背景)
  无 assetsDir → 回退 SVG 点阵 (兼容旧版)
```

## 品牌约束 (LOCKED)

- 笔名: 美好需要创造 | 品牌色: #1a1a2e深海蓝 + #c8a03c暖金
- 1080×1920 竖屏 | 25s/750帧/30fps
- TTS: edge-tts zh-CN-XiaoxiaoNeural +20%速率
- BGM: 合成 lo-fi 和弦进行 (Am-F-C-G)

## 视频发布

视频生成后用现有发布管线：
```powershell
# 全平台
cd ~/world-corner-blog/scripts && python publish.py video.mp4 --all

# 单平台
python upload-video.py video.mp4 --douyin
```

## 环境依赖

| 工具 | 路径 | 用途 |
|------|------|------|
| Node.js | `~/nodejs/node-v22.14.0-win-x64/` | npx remotion render |
| FFmpeg | `/h/ffmpeg-*/bin/` | TTS→WAV 转换 |
| edge-tts | pip | 中文语音合成 |
| Pillow | pip | 素材图片生成 |
| scipy | pip | BGM 音频合成 |

## 踩坑记录

- `staticFile()` 文件不存在会抛异常 → 通过 `assetsDir` 存在性做条件渲染，不存在的文件不调用
- TTS 量化钩子双单位bug → `customText` 已含单位时不重复提取
- `pipeline-tracker.py` 文件名含连字符导致 Python import 失败 → 改为 `pipeline_tracker.py`
