# spec.json 字段说明

所有时间为秒，所有颜色为 RGB 数组或 `theme.colors` 中的键名。

## 顶层结构

```json
{
  "meta": {},
  "theme": {},
  "voice": {},
  "bgm": {},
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

通用字段：`type`、`start`、`end`。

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
| lines | 文本行数组：`at`（相对场景开始的秒数）、`text`、`y`、`size`、`color`、`font`、`emoji`、`box`、`border` |

### outro（结尾）

| 字段 | 说明 |
|---|---|
| title / subtitle | 结尾标语 |
| badge | 徽章卡片文字 |
| emoji | 结尾表情 |
| cta | 行动号召 |
| footnote | 脚注 |

## narration

数组，每项 `{"at": 秒, "text": "旁白文本"}`。`at` 必须落在对应场景时间段内；下一句出现前会按时间预算自动微调语速，避免与画面切换重叠。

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
