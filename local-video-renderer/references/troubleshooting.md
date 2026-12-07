# 常见问题处理

## ffmpeg / ffprobe 未找到

- 检查 `PATH` 是否包含 ffmpeg 的 `bin` 目录
- Windows 常见安装位置：`C:\Program Files\ffmpeg\bin`
- 安装后重新运行 `scripts/check_env.py`（v1.2.0 起会同时检查共享模块 `av_utils.py`）
- 也可把 ffmpeg 放到 `C:/ffmpeg/bin`；`av_utils.ffmpeg_bin()` 会自动尝试常见路径

## 中文显示为方框或乱码

- 运行检查脚本查看 `fonts` 报告，对应字体组是否为 `missing`
- Windows 默认使用 `msyh.ttc` / `msyhbd.ttc`；缺失时安装微软雅黑或把中文字体文件名加入 `theme.fonts.cn` / `cn_bold` 候选列表
- Linux/macOS 可使用 Noto Sans CJK 系列，并把文件名加入候选列表
- v1.2.0 起字体查找是**三平台目录递归**（含 `~/AppData/Local/Microsoft/Windows/Fonts`、`~/.fonts`），字体放在子目录也能找到
- 整表高亮模式会按字符自动选中文字体/拉丁字体，中英混排不需要手动切字体

## emoji 显示为黑白或方框

- Windows 需要 `seguiemj.ttc`；Linux 需要 Noto Color Emoji
- 脚本使用 RAQM 布局与 `embedded_color` 渲染彩色 emoji，字体缺失时会自动回退到默认字体，可能只显示轮廓

## edge-tts 旁白失败 / 只有部分句子有声音

- 确认 `pip install edge-tts` 且网络可访问微软 TTS 服务
- v1.2.0 起单条失败会**指数退避重试 5 次**（`--retries`），仍失败则只跳过该条，其余照常出片；终端会打印失败条数
- 全部失败时自动降级为仅 BGM，交付时必须向用户说明
- 用户不需要旁白时加 `--no-tts`；想减少并发压力可调小 `--concurrency`
- 语音缓存有效时会直接复用，网络恢复后重跑同一命令即可补齐缺的段落（缓存按文本内容寻址，不会串音）

## 旁白段数很多时 ffmpeg 报错 / 命令行过长（Windows 错误 206）

- 旧版 `filter_complex` 混音器给每段旁白加一个 `-i`，约 200 段时命令行超过 Windows 32k 上限，`CreateProcess` 直接失败
- v1.2.0 默认 `--engine timeline`：先把所有旁白解码叠加到一条 numpy 时间轴，输出单个 WAV，再与无声片 mux；**ffmpeg 输入恒为 2 个**
- 只在少量旁白、需要对比旧行为时才用 `add_audio.py --engine ffmpeg`
- 整表高亮模式只用时间轴混音，无此问题

## 同目录换词表重跑后，语音播的是上一次的内容

- 旧版缓存按 cue 序号命名（如 `cue_00.mp3`），换词表后序号复用导致"串音"
- v1.2.0 缓存文件名是 `cue_<md5(voice|rate|text)[:16]>.mp3`，内容寻址：同文本同音色复用、不同文本必定重合成，调顺序也安全
- 若怀疑缓存损坏，删除输出目录下的 `_audio/`（spec 模式）或 `_study_tmp/`（整表模式）即可强制重合成
- 损坏/过小的 mp3（<800 字节）不会被保留，也不会被当成有效缓存

## TSV 首行第一个词带不可见字符 / 读不出来

- Excel、Windows 记事本另存 UTF-8 常带 BOM（`\ufeff`），用 `encoding='utf-8'` 会把它混进第一列
- 所有 JSON/TSV 读取统一走 `av_utils.load_json()` / `utf-8-sig`，带不带 BOM 都可以
- 另外确认是 **Tab** 分隔而不是空格，且每行至少 2 列；`#` 开头的行和空行会被忽略

## 画面与旁白不同步 / 长语音糊在一起

- 检查 `narration[].at` 是否落在对应场景的时间段内
- `timeline` 引擎按"本条 `at` 到下一条 `at` 的间隔减去 0.1s"给每段语音定预算，超出预算会做时间压缩（线性插值重采样，变速不变调的近似）
- 语音本身太长时增大 `--per-card`（整表模式）或拉开 `narration[].at` 间隔（spec 模式），比强行压缩更自然
- `ffmpeg` 引擎用的是 `atempo`（限制在 0.88–1.15 倍），行为与 v1.1.0 一致；两个引擎听感略有差异是正常的

## 两种混音引擎怎么选

| | `--engine timeline`（默认） | `--engine ffmpeg` |
|---|---|---|
| 旁白段数 | 不限 | 建议 <100 |
| ffmpeg 输入数 | 恒为 2 | 2 + 段数 |
| 变速方式 | numpy 时间轴重采样 | ffmpeg `atempo` + `adelay` |
| BGM | 同一套和弦垫算法，音量一致 | 同一套和弦垫算法，音量一致 |
| 用途 | 日常出片、长词表 | 与旧版结果对比、排查差异 |

## 整表模式：字号太小 / 成片太长

- 整表列数按条目数自适应（2–6 列），200+ 条时列表字号会降到约 13px；建议拆成多份词表分集出片
- 总时长 = `lead + 条目数 × per_card + tail`，默认 3 秒/条；先用 `--preview` 看画面，再用 `--per-card` 调节奏
- 长单词标签超过 10 字符会截断加省略点，顶部大字卡则用 `fit_size()` 自动缩字号，不会溢出
- 只想验证画面时用 `--no-tts`（跳过所有网络请求）或 `--preview`（连视频都不生成）

## 渲染速度慢

- 逐帧渲染耗时与 `width × height × fps × duration` 成正比
- 快速验证用 `render_frames.py --fps 12 --duration 8`；整表模式先用 `--preview` 只出 4 张帧
- 降低分辨率或帧率可显著提速；正式交付建议保持 720×1280 / 24fps
- 字体对象与文字瓦片都有缓存，重复文字不会反复加载字体

## 输出文件为空或 ffmpeg 退出码非 0

- 检查磁盘空间与输出目录写权限
- 确认 spec 的宽高为偶数（H.264 yuv420p 要求）
- 重新运行 `check_env.py` 验证依赖
- 检查 `_audio/` / `_study_tmp/` 里的 `mixed.wav` 是否生成成功，终端会打印 ffmpeg 的最后 2000 字错误输出
