# local-video-renderer

一个 WorkBuddy skill：在本机用 Python/Pillow 逐帧绘制 + ffmpeg 生成竖屏动画短视频，可选 edge-tts 中文旁白与本地合成 BGM。视频渲染不依赖云端视频生成 API，内容由 `spec.json` 配置，换主题即可复用。

[演示视频](examples/demo.mp4)（14 秒竖屏科普短视频，含旁白与 BGM）

## 功能

- 纯本地逐帧渲染：渐变背景、粒子、卡片、公式、彩色 emoji、进度条
- 数据驱动：场景、旁白、配色、字体全部写在 `spec.json` 中
- 四种场景类型：`intro` 开场、`root-card` 概念/词根卡、`text` 通用图文、`outro` 结尾
- 旁白按画面卡片时间点对齐；edge-tts 不可用时自动降级为仅 BGM
- 提供环境检查、关键帧预览、完整渲染、混音四个独立脚本

## v1.1.0 新增

- **场景背景图**：任意场景可配置 `image` 指向一张图片（相对 `spec.json` 所在目录），配 `image_dim` 控制暗化程度。可把 ComfyUI / AI 生成的人物或场景图直接作为画面主体，文字自动叠在上层并加深描边保证可读。
- **通用角色图层**：顶层 `characters` 定义角色（内置 `ancient` / `modern` / `zaojun` 三种本地绘制的国风剪影，或指向自定义透明 PNG），场景里用 `characters` 数组控制出现时间、淡入淡出、位置与轻微浮动。人物固定绘制在文字下层，任何场景类型都能叠加。
- `preview.py` 同步支持背景图与角色预览。

字段细节见 `references/spec_schema.md`。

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

WorkBuddy 会加载 skill，生成 `spec.json`，预览关键帧，渲染并交付 MP4。

也可以手动调用脚本：

```bash
python scripts/check_env.py
python scripts/preview.py spec.json --out _preview
python scripts/render_frames.py spec.json --out silent.mp4
python scripts/add_audio.py spec.json --video silent.mp4 --out final.mp4
```

`assets/example_spec.json` 是一个 60 秒英语词根教学视频的完整配置，可直接复制修改。字段说明见 `references/spec_schema.md`，常见问题见 `references/troubleshooting.md`。

## 说明

- edge-tts 旁白需要联网；网络不可用时成片仅含 BGM，脚本会给出提示
- 中文字体默认使用 Windows 微软雅黑，emoji 默认使用 Segoe UI Emoji；其他系统会在 `assets/theme_default.json` 的字体候选列表中按顺序查找
- 逐帧渲染耗时与分辨率、帧率、时长成正比；快速验证可用 `--fps 12 --duration 8`
- 未指定开源许可证，如需商用请先联系作者
