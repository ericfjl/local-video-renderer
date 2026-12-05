---
name: local-video-renderer
description: 在本机用 Python/Pillow 逐帧绘制 + ffmpeg 生成竖屏动画短视频，可选 edge-tts 中文旁白与本地合成 BGM。当用户要求「本地生成视频」「本地渲染短视频」「把文案/主题做成视频」「做个词根/科普动画」「离线做短视频」且希望不依赖云端视频生成服务时使用。
agent_created: true
---

# 本地视频生成

## 概述

本 skill 把一条已验证的本地视频流水线固化为可复用流程：主题/文案 → `spec.json` 分镜配置 → 逐帧渲染成无声 MP4 → 旁白与 BGM 混音成片。全程使用本机资源，不调用云端视频生成 API；仅 edge-tts 旁白需要联网，不可用时自动降级为仅 BGM。

## 何时使用

- 用户要求在本机生成竖屏动画短视频（教育讲解、概念科普、词根教学等）
- 用户希望把一段文案/主题做成带旁白和音乐的视频
- 用户明确不希望使用云端视频生成服务

## 工作流

按顺序执行；所有生成物写入用户当前工作目录，不要写回 skill 目录。

### 1. 检查环境

```bash
python <skill-dir>/scripts/check_env.py
```

输出 JSON 报告。`ok=false` 时按 `missing` 列表提示用户安装依赖（ffmpeg、`pip install pillow numpy edge-tts`）；`warnings` 中的字体/TTS 问题继续流程但需在交付时说明。

### 2. 生成 spec.json

读取 `references/spec_schema.md` 了解字段。复制 `assets/example_spec.json` 到工作目录作为起点，按用户主题改写 `meta`、`scenes`、`narration`；配色只需在 `theme` 中覆盖要改的键，其余继承 `assets/theme_default.json`。

约束：
- `scenes` 的 `start`/`end` 从 0 连续覆盖到 `meta.duration`，不重叠
- `narration` 的 `at` 必须落在对应场景时间段内
- 典型时长 30–60 秒；每段 `root-card` 场景建议 16 秒，`intro`/`outro` 各 6 秒

### 3. 预览关键帧

```bash
python <skill-dir>/scripts/preview.py <spec.json> --out <workdir>/_preview
```

用 `present_files` 展示生成的 PNG，请用户确认画面后再渲染。用户明确要求跳过时可直接进入下一步。

### 4. 渲染无声视频

```bash
python <skill-dir>/scripts/render_frames.py <spec.json> --out <workdir>/silent.mp4
```

快速测试可加 `--fps 12 --duration 8` 缩短耗时；正式交付使用 spec 中的完整参数。

### 5. 混音成片

```bash
python <skill-dir>/scripts/add_audio.py <spec.json> --video <workdir>/silent.mp4 --out <workdir>/final.mp4
```

旁白按 `narration[].at` 与画面卡片节奏对齐。edge-tts 失败时脚本会输出警告并仅混入 BGM，需在最终交付中如实说明。用户要求无旁白时加 `--no-tts`。

### 6. 校验与交付

```bash
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height -of default=noprint_wrappers=1 <final.mp4>
```

确认时长与 spec 一致后，用 `present_files` 交付 MP4。

## 场景类型

- `intro`：开场标题 + 提问 + 解决方案 + emoji 序列
- `root-card`：词根/概念大字 + 三张公式卡片 + 标语（英语词根教学场景）
- `text`：通用图文，用 `lines` 自定义文本、位置、颜色、emoji
- `outro`：结尾标语 + 徽章 + 行动号召

详细字段与示例见 `references/spec_schema.md`；异常排查见 `references/troubleshooting.md`。

## 资源

- `scripts/check_env.py`：依赖与字体检查
- `scripts/preview.py`：关键帧预览
- `scripts/render_frames.py`：数据驱动渲染器
- `scripts/add_audio.py`：旁白与 BGM 混音
- `assets/theme_default.json`：默认配色、字体候选、粒子配置
- `assets/example_spec.json`：850 词先导片完整示例（可直接复用）
- `references/spec_schema.md`：spec 字段说明
- `references/troubleshooting.md`：常见问题处理
