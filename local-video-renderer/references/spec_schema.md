# spec.json 字段说明

所有时间为秒，所有颜色为 RGB 数组或 `theme.colors` 中的键名。

## 顶层结构

```json
{
  "meta": {},
  "theme": {},
  "voice": {},
  "bgm": {},
  "characters": {},
  "scenes": [],
  "narration": []
}
```

## meta

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| title | string | 必填 | 视频标题，仅作标记 |
| width | int | 720 | 画面宽度 |
| height | int | 1280 | 画面高度 |
| fps | int | 24 | 帧率 |
| duration | float | 60 | 总时长 |
| output | string | silent.mp4 | 无声视频默认输出名 |
| final_output | string | final.mp4 | 成片默认输出名 |

## theme

只需写要覆盖的键，其余继承 `assets/theme_default.json`。

- `colors`：命名颜色表，如 `cyan`、`gold`、`panel`、`border`
- `fonts`：字体文件名候选列表，按顺序查找 Windows/macOS/Linux 常见字体目录
- `glow`：背景光晕 RGB 偏移
- `particles`：粒子数量
- `progress`：是否绘制顶部进度条（true/false）

## voice

| 字段 | 默认 | 说明 |
|---|---|---|
| name | zh-CN-XiaoxiaoNeural | edge-tts 音色 |
| rate | +8% | 语速 |

## bgm

| 字段 | 默认 | 说明 |
|---|---|---|
| enabled | true | 是否启用 BGM |
| volume | 0.14 | BGM 音量 |
| style | soft | 预留风格标记 |

## scenes

数组，按时间顺序。所有场景需覆盖 `0` 到 `meta.duration`，不重叠。

通用字段：`type`、`start`、`end`、`image`、`image_dim`。

- `image`：场景背景图片路径（相对 spec 目录解析），会铺满画面并居中裁切，适合放 ComfyUI/AI 生成的人物或场景插画
- `image_dim`：背景暗化程度 0~1，数值越大文字越清晰，建议人物场景 0.25~0.35、文字密集场景 0.5~0.6

### intro（开场）

| 字段 | 说明 |
|---|---|
| label | 顶部小标签 |
| headline | 主标题 |
| question / question_emoji | 提问行与表情 |
| solution / solution_emoji | 解决方案行与表情 |
| highlight | 高亮卡片文字 |
| emojis | 三个连续出现的表情 |
| footer | 底部提示 |

### root-card（词根/概念卡）

| 字段 | 说明 |
|---|---|
| emoji | 场景主表情 |
| root | 词根大字 |
| origin | 词源说明 |
| accent | 强调色键名，如 cyan / purple / gold |
| formulas | 最多三条：`prefix`、`root`、`word`、`meaning` |
| tagline | 底部标语 |

### text（通用图文）

| 字段 | 说明 |
|---|---|
| title | 可选标题 |
| title_max_width | 可选，标题自动缩字号的最大像素宽度（v1.2.0；不填则与 v1.1.0 行为一致） |
| lines | 文本行数组：`at`（相对场景开始的秒数）、`text`、`y`、`size`、`color`、`font`、`emoji`、`box`、`border`、`max_width` |

`max_width` / `title_max_width` 可选：当文字按 `size` 渲染会超过该宽度时自动逐步缩小字号（下限 18px），避免长句溢出。不填则完全不改变原有渲染结果；对 emoji 行不生效。

### outro（结尾）

| 字段 | 说明 |
|---|---|
| title / subtitle | 结尾标语 |
| badge | 徽章卡片文字 |
| emoji | 结尾表情 |
| cta | 行动号召 |
| footnote | 脚注 |

## characters（人物图层，可选）

人物图层在场景文字之前绘制，因此文字卡片会盖在人物上方。内置三种本地绘制的国风剪影，无需图片素材：`ancient`（古人）、`modern`（现代人）、`zaojun`（灶君）。也可用 `path` 指定透明 PNG（相对 spec 目录解析；非透明图会按四角颜色自动去背）。

顶层 `characters` 定义角色模板：

| 字段 | 说明 |
|---|---|
| kind | 内置剪影类型：ancient / modern / zaojun |
| path | 自定义 PNG 路径，优先级高于 kind |
| x / y | 角色中心点坐标（像素） |
| size | 角色高度（像素），宽度按比例 |
| alpha | 基础透明度 0~1 |
| float | 上下浮动幅度（像素） |
| mirror | 是否水平翻转 |

每个场景用 `characters` 数组引用角色：

| 字段 | 说明 |
|---|---|
| id | 顶层 `characters` 中的键名 |
| at / out | 相对本场景开始的出现/消失秒数 |
| fade | 淡入淡出秒数，默认 0.6 |
| 其他字段 | 可覆盖模板中的任意字段 |

示例：

```json
"characters": {
  "ancient": {"kind": "ancient", "x": 190, "y": 460, "size": 380},
  "modern": {"kind": "modern", "x": 530, "y": 460, "size": 380},
  "zaojun": {"kind": "zaojun", "x": 360, "y": 680, "size": 620, "alpha": 0.85}
},
"scenes": [
  {"type": "text", "start": 6, "end": 22, "characters": [
    {"id": "ancient", "at": 0, "out": 16},
    {"id": "modern", "at": 8, "out": 16}
  ]}
]
```

## narration

数组，每项 `{"at": 秒, "text": "旁白文本"}`，可选 `"voice": "音色名"` 覆盖顶层 `voice.name`（适合多角色对话）。`at` 必须落在对应场景时间段内；下一句出现前会按时间预算自动压缩语速，避免与画面切换重叠。

v1.2.0：旁白由 `add_audio.py` 并发合成 + 失败重试，缓存按 `md5(voice|rate|text)` 内容寻址；默认 `--engine timeline` 用 numpy 时间轴混音，段数不受 Windows 命令行长度限制。需要旧行为时加 `--engine ffmpeg`（`atempo` 0.88–1.15 倍）。

## 最小示例

```json
{
  "meta": {"title": "科普短视频", "width": 720, "height": 1280, "fps": 24, "duration": 12},
  "scenes": [
    {"type": "intro", "start": 0, "end": 6, "headline": "12 秒入门", "solution": "三步看懂"},
    {"type": "outro", "start": 6, "end": 12, "title": "记住三点", "cta": "开始学习"}
  ],
  "narration": [{"at": 0.7, "text": "十二秒入门。"}]
}
```
