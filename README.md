# local-video-renderer

一个 WorkBuddy skill：在本机用 Python/Pillow 逐帧绘制 + ffmpeg 生成竖屏动画短视频，可选 edge-tts 旁白与本地合成 BGM。视频渲染不依赖云端视频生成 API、不消耗积分、不需要 API Key；只有 edge-tts 旁白需要联网，不可用时自动降级。

[演示视频](examples/demo.mp4)（14 秒竖屏科普短视频，含旁白与 BGM）

## 两种出片模式

| | 模式一：spec 分镜（默认） | 模式二：整表高亮跟读 |
|---|---|---|
| 输入 | `spec.json` | 一份 TSV 词表 |
| 画面 | 多个场景依次切换，卡片逐个占屏 | **整份清单始终一屏铺开**，当前条目在顶部放大发亮 |
| 适合 | 科普讲解、概念动画、宣传短片 | 单词、生字、乘法口诀、古诗逐句、知识点跟读 |
| 入口 | `render_frames.py` + `add_audio.py` | `make_study_video.py` |
| 文档 | `references/spec_schema.md` | `references/wordlist_mode.md` |

两种模式共用 `scripts/av_utils.py`（字体、TTS、混音），所以稳定性修复对两边同时生效。

## 画面预览

以下都是脚本**实际渲染出来的帧**（720×1280 竖屏），不是设计稿。完整动态效果见 [演示视频](examples/demo.mp4)。

### 模式一：spec 分镜

<table>
  <tr>
    <td align="center"><img src="examples/previews/mode1-intro.png" width="220" alt="开场 intro" /><br><sub>开场 · intro</sub></td>
    <td align="center"><img src="examples/previews/mode1-root-card.png" width="220" alt="词根概念卡 root-card" /><br><sub>词根概念卡 · root-card</sub></td>
    <td align="center"><img src="examples/previews/mode1-outro.png" width="220" alt="结尾 outro" /><br><sub>结尾 · outro</sub></td>
  </tr>
</table>

### 模式二：整表高亮跟读

<table>
  <tr>
    <td align="center"><img src="examples/previews/mode2-wordlist-01.png" width="220" alt="读到第 1 条" /><br><sub>读到第 1 条</sub></td>
    <td align="center"><img src="examples/previews/mode2-wordlist-04.png" width="220" alt="读到第 4 条" /><br><sub>读到第 4 条</sub></td>
    <td align="center"><img src="examples/previews/mode2-wordlist-10.png" width="220" alt="读到第 10 条" /><br><sub>读到第 10 条</sub></td>
  </tr>
</table>

模式二的三张图分别是同一份 10 词词表的第 1 / 4 / 10 条：**整份清单始终一屏铺开**，只有当前条目在顶部放大发亮，进度与上下文都不会丢。

## 功能

- 纯本地逐帧渲染：渐变背景、粒子、卡片、公式、彩色 emoji、进度条
- 数据驱动：场景、旁白、配色、字体全部写在 `spec.json` 中
- 四种场景类型：`intro` 开场、`root-card` 概念/词根卡、`text` 通用图文、`outro` 结尾
- 旁白按画面卡片时间点对齐；edge-tts 不可用时自动降级为仅 BGM
- 整表高亮模式：TSV 直接出片，5 个学科预设，自适应列数与长文本自动缩放
- edge-tts 并发合成 + 失败重试 + 内容寻址缓存；numpy 时间轴混音支持 200+ 段旁白
- 提供环境检查、关键帧预览、完整渲染、混音四个独立脚本

## v1.2.0 新增（2026-12-07）

- **整表高亮跟读模式**：新增 `scripts/make_study_video.py` 与 4 份学科词表模板。把词表做成「整表一屏 + 读到哪条哪条放大发亮」的竖屏跟读视频，一条命令出片，换词表即换内容。
- **混音引擎升级**：`add_audio.py` 默认改用 numpy 时间轴混音（`--engine timeline`），ffmpeg 输入数恒为 2，旁白段数再多也不会触发 Windows 命令行 206 错误；原 `filter_complex` 路径保留为 `--engine ffmpeg`，BGM 算法与音质不变。
- **旁白稳定性**：从「串行、无重试、按序号缓存」升级为「有界并发 + 指数退避重试 + 按 `md5(voice|rate|text)` 内容寻址缓存」。单条 503 不再让整批旁白失效，同目录换词表重跑也不会串音。
- **共享工具模块 `av_utils.py`**：三平台递归字体查找、按字符自动选中文字体/拉丁字体、`fit_size` 长文本缩放、文字瓦片缓存、`utf-8-sig` 读取、ffmpeg 定位、时间轴混音与 mux 全部收敛到一处。
- **向后兼容的小改进**：`text` 场景的行与标题可加 `max_width` 自动缩字号（不填则渲染结果与 v1.1.0 完全一致）；JSON/TSV 读取容忍 Excel/记事本 BOM；`narration[]` 支持可选 `voice` 覆盖顶层音色。

细节与踩坑记录见 `references/wordlist_mode.md`、`references/troubleshooting.md`。

## v1.1.0 新增

- **场景背景图**：任意场景可配置 `image` 指向一张图片（相对 `spec.json` 所在目录），配 `image_dim` 控制暗化程度。可把 ComfyUI / AI 生成的人物或场景图直接作为画面主体，文字自动叠在上层并加深描边保证可读。
- **通用角色图层**：顶层 `characters` 定义角色（内置 `ancient` / `modern` / `zaojun` 三种本地绘制的国风剪影，或指向自定义透明 PNG），场景里用 `characters` 数组控制出现时间、淡入淡出、位置与轻微浮动。人物固定绘制在文字下层，任何场景类型都能叠加。
- `preview.py` 同步支持背景图与角色预览。

字段细节见 `references/spec_schema.md`。

## v1.2.1（2026-12-08）

- **上架元数据补齐**：`SKILL.md` frontmatter 按 WorkBuddy 技能市场要求补上 `display_name` / `display_name_en` / `description_zh` / `description_en` / `version` / `author` / `visibility` 与中英文 `examples`（「试试这样用」三条）。纯元数据变更，脚本与渲染行为与 v1.2.0 完全一致。
- 重新打包 `local-video-renderer.zip`（16 文件），经官方 `quick_validate.py` + `package_skill.py` 校验，包内文件与仓库源码逐字节一致。

## 安装

### 方式一：下载 zip（推荐）

从 [Releases](../../releases) 下载 `local-video-renderer.zip`，解压后把 `local-video-renderer` 目录放到 WorkBuddy 用户级 skill 目录：

```bash
# Windows
C:/Users/<用户名>/.workbuddy/skills/

# macOS / Linux
~/.workbuddy/skills/
```

重启 WorkBuddy 后即可使用。

### 方式二：克隆仓库

```bash
git clone https://github.com/ericfjl/local-video-renderer.git
cp -r local-video-renderer/local-video-renderer ~/.workbuddy/skills/
```

## 依赖

- Python 3.9+
- `pip install pillow numpy edge-tts`
- ffmpeg / ffprobe 加入 PATH（Windows 常见位置 `C:\Program Files\ffmpeg\bin`）

运行 `python scripts/check_env.py` 可检查依赖、字体和工具是否齐全。

## 使用

安装后直接对 WorkBuddy 说：

> 用本地视频 skill 做一个「光合作用」主题的 14 秒竖屏科普视频

或：

> 把这份英语词表做成整表高亮跟读视频

### 模式一：spec 分镜（手动调用）

```bash
python scripts/check_env.py
python scripts/preview.py spec.json --out _preview
python scripts/render_frames.py spec.json --out silent.mp4
python scripts/add_audio.py spec.json --video silent.mp4 --out final.mp4
```

`assets/example_spec.json` 是一个 60 秒英语词根教学视频的完整配置，可直接复制修改。字段说明见 `references/spec_schema.md`。

### 模式二：整表高亮跟读（手动调用）

```bash
python scripts/make_study_video.py \
  --input assets/wordlist_english.tsv --preset english --preview

python scripts/make_study_video.py \
  --input assets/wordlist_english.tsv --preset english \
  --title "三年级英语" --out study.mp4
```

TSV 格式、5 个预设、参数与边界见 `references/wordlist_mode.md`。

## 说明

- edge-tts 旁白需要联网；网络不可用时成片仅含 BGM，脚本会给出提示
- 中文字体默认使用 Windows 微软雅黑，emoji 默认使用 Segoe UI Emoji；字体查找为三平台递归，其他系统在 `assets/theme_default.json` 的候选列表中按顺序查找
- 逐帧渲染耗时与分辨率、帧率、时长成正比；快速验证可用 `--fps 12 --duration 8`
- 未指定开源许可证，如需商用请先联系作者
