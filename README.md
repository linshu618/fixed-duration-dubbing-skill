# Video Dub ZH（外语视频原声克隆中配）

一个用于外语口播/教程视频原声克隆中配与同步字幕的 Agent Skill（支持 YouTube 等可下载视频链接及本地视频）。

Agent 会自动完成人声与环境音分离、转写、按原片时间轴压缩改写中文短稿、克隆原主播音色合成中文配音并混回环境音，全程**保持原片倍速与帧时长不变**，最终在本地输出带中文字幕的 MP4 成片、可编辑 SRT 字幕及短稿。

**适用场景**：

- 给外语口播/教程视频制作原声克隆中文配音与同步字幕（熟肉）
- 返工修复已有中配的语速赶读、断句卡顿、字幕与声音不同步问题
- 默认通过 Colab GPU（`google-colab-cli`）自动化执行，下载产物后自动释放算力会话

## 安装

将本仓库克隆到你的 Agent Skills 目录（例如 `~/.agents/skills/video-dub-zh`、`~/.claude/skills/video-dub-zh` 或 `~/.codex/skills/video-dub-zh`），然后开启新会话即可。

以 PowerShell 安装到 `~/.agents/skills/video-dub-zh` 为例：

```powershell
git clone https://github.com/linshu618/video-dub-zh.git (Join-Path $env:USERPROFILE '.agents/skills/video-dub-zh')
```

本机需要 Python 3.12 或更新版本、yt-dlp、FFmpeg 和 FFprobe、NumPy、SoundFile 与中文字体。Colab 路径需要已登录的 `google-colab-cli` 和可用 GPU。可执行步骤见 [从链接到成片](references/link-to-dub.md)。

## 使用

`用 video-dub-zh 把这个链接做成原声克隆中文配音，字幕和配音用同一份短稿：<视频链接>`

先验证源链接可以下载。遇到文字太长的片段，Agent 按原意缩写和重配。导出会校验视频帧显示时间和音视频轨长度。口型重绘可以作为独立步骤。

已使用实际 YouTube 链接的开头 11 秒验证下载、Colab 转写与合成、局部重配、字幕烧录和逐帧时长校验。

## 许可证

本仓库的 Skill 和脚本采用 [MIT 许可证](LICENSE)。所用工具与模型适用各自的许可证。
