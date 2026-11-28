# 从链接到成片

这套入口针对可下载的外语口播。只给视频链接时，由 Agent 完成下载、选择参考音、翻译、配音和渲染。目标产物为同名 MP4 和 SRT。当前工作目录建独立项目，所有阶段生成的 WAV、转写和短稿放进项目的任务目录。沿用用户选择的画面和音色版本。

## 本机与 Colab

本机需要 Python 3.12 或更新版本、yt-dlp、FFmpeg/FFprobe，以及 NumPy、SoundFile 和可用中文字体。FFmpeg 需支持 libx264 与 libass。上云使用已安装、已登录的 `google-colab-cli`。先用 `colab usage` 确认账号能连通。默认 T4，可通过 `--gpu L4` 更换规格。当主机需要代理时沿用本机已配置的 `HTTP_PROXY`、`HTTPS_PROXY` 或下载器设置。此前的 Windows 主机成功使用过本地代理 7897，换环境先确认代理实际可用。

云任务脚本按阶段分配独立会话。准备阶段安装 Demucs 与 OpenAI Whisper，合成阶段安装 Qwen3-TTS。脚本上传压缩包、启动后台进程、轮询日志和完成状态、下载结果，并在退出前停止自己的会话。每阶段有超时。失败时检查项目内的 `colab-error.log` 和工具退出状态。会话仍在运行时可用输出的会话名查询或停止。已有阶段输出可继续复用。GPU 分配出现短暂 503 时检查现有会话后再重试或切另一规格。认证未配置时需要该用户在当前主机完成 Colab 登录。视频无法下载时先区分网络、登录要求、地区或平台限制，仍受限就请用户提供可访问的视频文件。

## 1. 下载与准备

示例命令使用 PowerShell。把 `$scripts` 指到当前 Skill 的 scripts 目录。

```powershell
$skillRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$scripts = Join-Path $skillRoot 'skills/fixed-duration-dubbing/scripts'
$job = 'E:/projects/dub-job'
$url = '<用户给的视频链接>'
python -X utf8 "$scripts/link_dub.py" fetch $url $job
python -X utf8 -u "$scripts/colab_job.py" prepare $job
```

`fetch` 生成 `source.mp4` 母版与用于上传的 `source.m4a`。已有本地视频时可以直接建立这两个文件。准备阶段下载 `transcript.json`、`vocals.flac` 与 `background.flac`。转写同时含原语言、建议分段与逐词时间，可在原音有明显停顿或断句欠自然时重划窗口。脚本优先用有声口播的自然停顿分组。专名、数字和首尾须对照原声。

## 2. Agent 写中文短稿并选声纹

读取 `transcript.json`，按原语义和时间预算撰写完整中文。输出 `cues.json`，JSON 数组按时间排序，窗口刚好容纳这条话并且互不重叠。每项用稳定且唯一的字符串 ID，`start`、`end` 为从 0 开始的秒数，`zh` 为字幕和配音共用短句。可选 `spoken` 写等义读音，例如四位年份和易误读专名。

```json
[
  {"id": "001", "start": 0.7, "end": 2.1, "zh": "很多人以为是工具。"},
  {"id": "002", "start": 2.2, "end": 4.3, "zh": "也有人以为是模型。"}
]
```

从 `vocals.flac` 选主讲人的 5–10 秒清晰连续独白，避开多人重叠、音乐、长空白和环境声，切成 24 kHz 单声道 `reference.wav`。时间由 Agent 按当期素材选定。若有明显多讲者，先确认说话人区间，为每个声音分别选参考、分批合成，再合并逐条 WAV 与索引。

```powershell
ffmpeg -v error -ss 6.2 -i "$job/vocals.flac" -t 7 -ac 1 -ar 24000 "$job/reference.wav"
python -X utf8 -u "$scripts/colab_job.py" synthesize $job
```

合成默认 Qwen3-TTS 1.7B Base x-vector 声纹模式。短句是按实际录音时长验收的。先交叉检查专名、数字、异常重复和结尾。某句因窗口太窄被报告时，缩写同一句或在相邻窗口内重新分配。连续的三次列举可以合并为「大家以为关键是工具、模型或 AI」，减少每次单独起音的开销。随后用 `synthesize $job --only 001 002` 更新涉及的 ID，保留其余已验证录音。

## 3. 导出、回查

```powershell
python -X utf8 "$scripts/link_dub.py" render $job "$job/中文配音.mp4"
python -X utf8 "$scripts/timeline.py" verify "$job/source.mp4" "$job/中文配音.mp4"
```

导出用同一份短稿生成 SRT 和硬字幕，将中文人声混入分离的环境轨，并核对每帧显示时间、音视频轨和容器时长。如果链接画面本身有字幕，先检查是否有无字幕的同剪辑源。把新字幕叠在旧字幕上会影响可读性，应用主流程的硬字幕处理和抽帧检查。

回读或回听首段、片尾、专名和最短窗口，确认字幕换屏和语音实际落点后交付。语音与字幕同步、口型重绘是两个不同处理步骤。用户要求进一步匹配嘴型时另做样片验证。
