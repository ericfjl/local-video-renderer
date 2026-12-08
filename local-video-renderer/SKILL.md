---
name: local-video-renderer
description: 在本机用 Python/Pillow 逐帧绘制 + ffmpeg 生成竖屏动画短视频，可选 edge-tts 旁白与本地合成 BGM；也支持把词表/知识点表做成「整表一屏、读到哪条哪条放大发亮」的跟读视频。当用户要求「本地生成视频」「本地渲染短视频」「把文案/主题做成视频」「做个词根/科普动画」「把单词表/生字表/知识点做成跟读视频」「整表高亮」「离线做短视频」且不希望依赖云端视频生成服务时使用。
display_name: 本地视频生成器
display_name_en: Local Video Renderer
description_zh: "在本机用 Python + Pillow + ffmpeg 逐帧渲染 720×1280 竖屏短视频。两种出片模式：按 spec.json 分镜做科普 / 教学 / 词根动画，或把词表、生字表、口诀、诗句做成「整表一屏铺开、读到哪条哪条放大发亮」的跟读视频。零积分、零 API Key、无需 GPU，只有旁白合成需要联网。"
description_en: "Renders 720x1280 vertical videos locally with Python + Pillow + ffmpeg. Two modes: storyboard-driven explainer clips from a spec.json, or a single-screen follow-along video built from a word list where the current row enlarges and glows. No credits, no API keys, no GPU; only narration synthesis needs the network."
version: 1.2.1
author: ericfjl
visibility: public
examples_zh:
  - 把这份三年级英语词表做成整表高亮的跟读视频，控制在 10 分钟左右
  - 用「光合作用」做个 45 秒竖屏科普动画，带旁白和背景音乐
  - 把这首古诗做成逐句高亮的跟读视频，用女声朗读
examples_en:
  - Turn this grade-3 English word list into a single-screen highlight follow-along video, about 10 minutes long
  - Make a 45-second vertical explainer about photosynthesis with narration and background music
  - Turn this classical Chinese poem into a line-by-line highlight video read by a female voice
agent_created: true
---

# 本地视频生成

## 概述

本 skill 固化了一条已验证的本地视频流水线：内容 → 逐帧渲染成无声 MP4 → 旁白与 BGM 混音成片。全程使用本机资源，不调用云端视频生成 API、不消耗积分、不需要 API Key；仅 edge-tts 旁白需要联网，不可用时自动降级为仅 BGM。

提供两种出片模式，共用 `scripts/av_utils.py` 的字体、TTS 与混音能力：

| | 模式一：spec 分镜 | 模式二：整表高亮跟读 |
|---|---|---|
| 输入 | `spec.json` | TSV 词表 |
| 画面 | 多场景依次切换 | 整份清单一屏铺开，当前条目放大发亮 |
| 适合 | 科普、概念讲解、词根教学、宣传短片 | 英语单词、语文生字、口诀、古诗逐句、知识点跟读 |
| 脚本 | `preview.py` / `render_frames.py` / `add_audio.py` | `make_study_video.py` |
| 详细文档 | `references/spec_schema.md` | `references/wordlist_mode.md` |

## 何时使用

- 用户要求在本机生成竖屏动画短视频（教育讲解、概念科普、词根教学等）
- 用户希望把一段文案/主题做成带旁白和音乐的视频
- 用户要把一份词表/知识点清单做成跟读、背诵、复习视频
- 用户明确不希望使用云端视频生成服务或消耗积分

## 模式一：spec 分镜工作流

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
- `narration` 的 `at` 必须落在对应场景时间段内；单条可用 `voice` 覆盖顶层音色
- 典型时长 30–60 秒；每段 `root-card` 场景建议 16 秒，`intro`/`outro` 各 6 秒
- 长文本可在 `lines[]` / `title_max_width` 上加 `max_width`，字号会自动缩小到不溢出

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

默认 `--engine timeline`（numpy 时间轴混音，旁白段数不限）；需要与旧版对比时用 `--engine ffmpeg`。旁白按 `narration[].at` 与画面节奏对齐，单条失败只跳过该条、其余照常出片。用户要求无旁白时加 `--no-tts`，无垫乐时加 `--no-bgm`。

### 6. 校验与交付

```bash
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height -of default=noprint_wrappers=1 <final.mp4>
```

确认时长与 spec 一致后，用 `present_files` 交付 MP4。

## 场景类型（模式一）

- `intro`：开场标题 + 提问 + 解决方案 + emoji 序列
- `root-card`：词根/概念大字 + 三张公式卡片 + 标语（英语词根教学场景）
- `text`：通用图文，用 `lines` 自定义文本、位置、颜色、emoji
- `outro`：结尾标语 + 徽章 + 行动号召

## 图片背景与人物图层（模式一，可选）

场景支持 `image` 字段指定本地图片（相对 spec 目录），铺满画面并居中裁切，`image_dim` 控制暗化程度以保证文字可读。需要在画面里出现人物时，用顶层 `characters` 定义角色（内置 `ancient` / `modern` / `zaojun` 三种国风剪影，或指向透明 PNG），再在场景中用 `characters` 数组引用，支持淡入淡出与轻微浮动。字段见 `references/spec_schema.md`。

## 模式二：整表高亮跟读

### 何时选它

用户给的是**成清单的材料**（单词表、生字表、乘法口诀、公式、诗句、知识点），希望"整表都看得见、读到哪亮哪"而不是一页一页翻卡片时，选这个模式。不需要写 spec，换词表即换片。

### 工作流

1. 把用户提供的清单整理成 TSV：`main<TAB>hint<TAB>meaning`，可选第 4/5 列覆盖朗读文本。以 `#` 开头的行为注释。可直接复制 `assets/wordlist_*.tsv` 模板；文件带不带 BOM 都行。
2. 先出预览帧确认画面：

   ```bash
   python <skill-dir>/scripts/make_study_video.py \
     --input <workdir>/words.tsv --preset english --preview
   ```

   用 `present_files` 展示 `_preview/` 里的 PNG 请用户确认。

3. 确认后出片：

   ```bash
   python <skill-dir>/scripts/make_study_video.py \
     --input <workdir>/words.tsv --preset english \
     --title "三年级英语" --out <workdir>/study.mp4
   ```

4. 用 `ffprobe` 校验时长（应为 `lead + 条目数 × per_card + tail`），连同 `build_report.json` 一起交付。

### 预设

`english` / `chinese` / `math` / `poem` / `general`。预设决定顶部标签、页脚文案、主项与释义的音色和双语节奏。英语预设主项用 `en-US-AriaNeural`、释义用中文音色。

### 注意事项

- 总时长随条目数线性增长，200+ 条时整表字号会压到约 13px；建议分集或拆表。
- 音标、括号注音、`=` 后的答案不会出现在朗读里（`clean_speak` 会去掉）；需要"所见≠所读"时用第 4/5 列显式覆盖。
- 固定 720×1280 竖屏，不带插画与字幕轨；edge-tts 不可用时用 `--no-tts` 出纯画面/垫乐版，并如实说明。
- 语音缓存在输出目录的 `_study_tmp/`，按 `md5(voice|rate|text)` 命名，重跑安全；该目录可整体删除。

## 音频与稳定性（v1.2.0，两种模式共用）

- 旁白并发合成（默认 4 路）、失败指数退避重试（默认 5 次）、部分失败容错
- 语音缓存内容寻址，换词表/调顺序不串音
- 时间轴混音把每段旁白按"到下一 cue 的间隔"压缩后叠加，ffmpeg 输入恒为 2，规避 Windows 命令行 206 错误
- BGM 为本地合成的柔和和弦垫，无外链素材；`av_utils.soft_bgm()` 是整表模式的轻量版
- 字体三平台递归查找 + 按字符自动选中文字体/拉丁字体；`fit_size()` 防止长文本溢出

## 资源

- `scripts/av_utils.py`：共享字体、TTS、混音、ffmpeg 工具（v1.2.0）
- `scripts/check_env.py`：依赖与字体检查
- `scripts/preview.py`：模式一关键帧预览
- `scripts/render_frames.py`：数据驱动渲染器
- `scripts/add_audio.py`：旁白与 BGM 混音（timeline / ffmpeg 双引擎）
- `scripts/make_study_video.py`：整表高亮跟读（v1.2.0）
- `assets/theme_default.json`：默认配色、字体候选、粒子配置
- `assets/example_spec.json`：60 秒英语词根教学示例
- `assets/wordlist_*.tsv`：4 份学科词表模板（v1.2.0）
- `references/spec_schema.md`：spec 字段说明
- `references/wordlist_mode.md`：整表模式格式、参数与踩坑记录
- `references/troubleshooting.md`：常见问题处理
