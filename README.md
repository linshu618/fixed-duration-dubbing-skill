# 原长原速中文配音

一个 Codex Skill。给可下载的外语口播视频链接，Agent 会下载视频，用 Colab GPU 分离人声和转写，写出适合原时间轴的中文短稿，再用 Colab 合成中文声音。最终在本地生成带中文字幕的 MP4 和可编辑 SRT。

## 安装

在 PowerShell 中把仓库检出到 Codex 的 Skills 目录，然后打开新的 Codex 会话。

```powershell
$codexRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
git clone https://github.com/linshu618/fixed-duration-dubbing-skill.git (Join-Path $codexRoot 'skills/fixed-duration-dubbing')
```

默认安装目录是用户主目录下的 `.codex/skills/fixed-duration-dubbing`。

本机需要 Python 3.12 或更新版本、yt-dlp、FFmpeg 和 FFprobe、NumPy、SoundFile 与中文字体。Colab 路径需要已登录的 `google-colab-cli` 和可用 GPU。可执行步骤见 [从链接到成片](references/link-to-dub.md)。

## 使用

`用 $fixed-duration-dubbing 把这个链接做成原长原速中文配音，字幕和配音用同一份短稿：<视频链接>`

先验证源链接可以下载。遇到文字太长的片段，Agent 按原意缩写和重配。导出会校验视频帧显示时间和音视频轨长度。口型重绘可以作为独立步骤。

已使用实际 YouTube 链接的开头 11 秒验证下载、Colab 转写与合成、局部重配、字幕烧录和逐帧时长校验。

## 许可证

本仓库的 Skill 和脚本采用 [MIT 许可证](LICENSE)。所用工具与模型适用各自的许可证。
