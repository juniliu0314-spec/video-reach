---
name: video-reach
description: 把视频链接（B站为主）变成带时间轴逐字稿 + 高价值QA精读文档，用于学习和充实认知。用户发来 B站/bilibili 视频链接（BV号）并想要 转写/逐字稿/文字稿/字幕/总结/学习/提炼观点/QA对 时必须使用本 skill；用户说"帮我学习这个视频/播客/访谈""把这期播客变成文字""提炼这个视频的认知" 时也必须使用。不适用于：只查视频元数据或搜索视频（用 agent-reach 的 bili 命令即可）、YouTube 视频（用 yt-dlp 路径）。
---

# video-reach — 视频→逐字稿→QA精读

把一条视频链接加工成两份学习资料：**带时间轴逐字稿**（原始素材，可回查）+ **QA 精读文档**（提炼后的学习资产）。整条转写流水线已固化成脚本，一条命令跑完。

## 工作流

### 第 1 步：转写

```bash
python3 "<本 skill 目录>/scripts/bili_transcribe.py" "<视频链接或BV号>" --outdir "<输出目录>"
```

- 输出目录优先用用户指定的；没说就问一句或用当前工作目录。
- 脚本自动处理：元数据 → 优先取 CC 字幕（有则免转写、零成本）→ 无字幕时 `bili audio` 下载切分 → SiliconFlow SenseVoice 8 路并发转写 → 拼装 `<标题>-逐字稿.md` 和 `<标题>-segments.json`。
- 长视频（1-2 小时）转写约几分钟，适合放后台跑。切分文件缓存在输出目录 `.segments-BVxxx/`，重跑不会重复下载；全部成功后可删掉该目录释放空间（每小时音频约 110MB）。

### 第 2 步：QA 精读

读逐字稿全文，按 `references/qa-distill.md` 的格式产出 `<标题>-QA精读.md`。动笔前先确认**学习目标**：

- 用户明确说了目标（如面试准备、行业调研、写作素材）→ 标注全部对准该目标；
- 没说 → 问一句"这期内容你主要想用来做什么？"，用户不回或说随便 → 用通用认知学习模式。

### 第 3 步：收尾

汇报两个文件路径 + 3-5 句本期最有价值的观点预览，并提示逐字稿是机器转写、引用前需核对专有名词。

## 前置依赖（本机均已装好，新环境才需要）

| 依赖 | 安装方式 | 备注 |
|------|---------|------|
| bili-cli（含 PyAV） | `uv tool install bilibili-cli --with av --python 3.12` | 必须 `--with av`，否则切分报错；pipx 的 Python 3.9 装不上，务必用 uv |
| SiliconFlow key | `printf '%s' 'sk-xxx' > ~/.agent-reach/siliconflow.key && chmod 600 ~/.agent-reach/siliconflow.key` | https://cloud.siliconflow.cn 注册（手机号，送额度）；key 让用户自己在终端写入，不要出现在聊天里 |

脚本缺依赖时会打印对应的安装指引，照做即可。

## 已踩过的坑（不要重蹈）

- **B站不要用 yt-dlp**：风控全面 412，直连/代理/带 Cookie 全部无效。B站只走 bili-cli。
- **GitHub 直连不通**（本机网络环境）：一切依赖装配走 PyPI；ffmpeg 若缺，用 `uv tool install static-ffmpeg` 或从 `imageio-ffmpeg` 轮子提取，不要从 GitHub 下二进制。
- **Groq 可用但注册页被墙**：`api.groq.com` 通、`console.groq.com` 不通，所以 ASR 默认用硅基流动；用户若已有 Groq key 可自行替换。
- **转写是概率服务**：脚本已带 3 次重试；个别段仍失败会在输出里警告，少量缺段不影响 QA 精读，无需返工。

## YouTube 链接怎么办

本 skill 主路径是 B站。用户给 YouTube 链接时：先 `yt-dlp --write-sub --write-auto-sub --sub-lang "zh-Hans,zh,en" --skip-download` 取字幕直接产出逐字稿；没字幕再考虑下载音频走同一个 SiliconFlow 转写（复用脚本里的 transcribe_one 逻辑），之后同样进入第 2 步 QA 精读。
