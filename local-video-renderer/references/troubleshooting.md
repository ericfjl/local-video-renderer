# 常见问题处理

## ffmpeg / ffprobe 未找到

- 检查 `PATH` 是否包含 ffmpeg 的 `bin` 目录
- Windows 常见安装位置：`C:\Program Files\ffmpeg\bin`
- 也可设置环境变量 `VIDEO_FFMPEG` 指向 ffmpeg 可执行文件
- 安装后重新运行 `scripts/check_env.py`

## 中文显示为方框或乱码

- 运行检查脚本查看 `fonts` 报告，对应字体组是否为 `missing`
- Windows 默认使用 `msyh.ttc` / `msyhbd.ttc`；缺失时安装微软雅黑或把中文字体文件名加入 `theme.fonts.cn` / `cn_bold` 候选列表
- Linux/macOS 可使用 Noto Sans CJK 系列，并把文件名加入候选列表

## emoji 显示为黑白或方框

- Windows 需要 `seguiemj.ttc`；Linux 需要 Noto Color Emoji
- 脚本使用 RAQM 布局与 `embedded_color` 渲染彩色 emoji，字体缺失时会自动回退到默认字体，可能只显示轮廓

## edge-tts 旁白失败

- 确认 `pip install edge-tts` 且网络可访问微软 TTS 服务
- 脚本在合成失败时会自动降级为仅 BGM，并在终端输出警告；交付时必须向用户说明
- 用户不需要旁白时直接加 `--no-tts`

## 渲染速度慢

- 逐帧渲染耗时与 `width × height × fps × duration` 成正比
- 快速验证用 `render_frames.py --fps 12 --duration 8`
- 降低分辨率或帧率可显著提速；正式交付建议保持 720×1280 / 24fps

## 画面与旁白不同步

- 检查 `narration[].at` 是否落在对应场景的时间段内
- 旁白时长超过下一句预算时脚本会把语速压到 0.88 倍；仍不同步则需缩短文案或调整 `at` 时间点

## 输出文件为空或 ffmpeg 退出码非 0

- 检查磁盘空间与输出目录写权限
- 确认 spec 的宽高为偶数（H.264 yuv420p 要求）
- 重新运行 `check_env.py` 验证依赖
