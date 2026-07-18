# video-reach

把一条 B站视频链接，变成两份可反复学习的资料：

1. **带时间轴逐字稿** — 可回查原文的完整文字底稿
2. **QA 精读文档** — 按主题分组的问答对，配金句摘录和学习标注

适合处理播客、访谈、行业对谈类长视频：一两个小时的内容，转写几分钟完成，再由 AI 按你的学习目标（面试准备 / 行业调研 / 通用学习）提炼成结构化笔记。

这是一个 [Claude Code Skill](https://code.claude.com/docs/en/skills)，也可以脱离 Claude 单独使用转写脚本。

## 工作原理

```
B站链接
  │
  ├─ 有 CC 字幕 ──────────────► 直接下载字幕（零成本）
  │                                    │
  └─ 无字幕                             │
       │                               │
       bili-cli 下载音频、切分 25s WAV    │
       │                               │
       SiliconFlow SenseVoice          │
       8 路并发转写（带重试）              │
       │                               │
       ▼                               ▼
  <标题>-逐字稿.md（时间轴分块） + <标题>-segments.json
       │
       ▼（Claude 按 references/qa-distill.md 加工）
  <标题>-QA精读.md（主题分组 + 💬金句 + 🎯学习标注 + 表达模式总结 + 速记卡）
```

## 安装

### 依赖

```bash
# 1. bili-cli（B站音频下载与切分，必须带 --with av）
uv tool install bilibili-cli --with av --python 3.12

# 2. SiliconFlow API key（免费注册送额度：https://cloud.siliconflow.cn）
mkdir -p ~/.agent-reach
printf '%s' 'sk-你的key' > ~/.agent-reach/siliconflow.key
chmod 600 ~/.agent-reach/siliconflow.key
```

> 为什么用 uv 而不是 pipx：bilibili-cli 需要 Python ≥3.10，uv 会自动管理 Python 版本。
> 为什么用 SiliconFlow：国内网络直连稳定，SenseVoice 转写中文播客质量好、价格低。已有 Groq key 也可以自行改脚本走 Groq Whisper。

### 作为 Claude Code Skill 安装

```bash
git clone https://github.com/juniliu0314-spec/video-reach.git
ln -s "$(pwd)/video-reach" ~/.claude/skills/video-reach
```

之后在 Claude Code 里直接丢一个 B站链接说"帮我转成逐字稿和 QA 精读"即可自动触发。

## 单独使用转写脚本

```bash
python3 scripts/bili_transcribe.py "https://www.bilibili.com/video/BVxxxxxxxxxx/" --outdir ./output

# 常用参数
#   --workers 8        并发转写路数（默认 8）
#   --max-segments 5   只转前 N 段，测试用
```

输出：

```
output/
├── <标题>-逐字稿.md        # 每 ~100 秒一个时间轴块
├── <标题>-segments.json    # 每 25 秒一条的原始分段文本
└── .segments-BVxxx/        # 音频切分缓存（重跑不重复下载，可删）
```

## 逐字稿效果示例

```markdown
## [00:00]

这个世间万物很多两个极端的东西，你会发现它是一体。只是我们在没发现它
一体之前以为它是对立的……现在海量的视频 Agent 的出现，到底是需求爆发
还是资本催生的？我觉得是一种妄想……
```

## QA 精读效果示例

```markdown
### QA-12 ｜ Agent 链路上到底做了什么？ [00:50:00]

**Q**：基于模型的应用，你到底有什么"人无我有"的？
**A**：做 Agent 时，第一步 plan 就是语言模型——不是市面上 plan 最好的
模型在我们场景下就最好，我们要自己做 benchmark 测出哪个在这个场景下
最好……每个环节往下拆，每个环节的 benchmark 都是自建的。

💬 金句："不是选市面上最好的模型，是测出在我们场景下最好的模型。"
🎯 复刻：这就是"意图分发、工作流模板选择、多模型选型调度"的展开版……
```

## 常见问题

**为什么不用 yt-dlp 下载 B站？**
B站风控对 yt-dlp 全面 412 拦截（直连/代理/带 Cookie 均无效），bili-cli 是目前稳定的只读方案。

**转写偶尔有几段失败？**
脚本对每段有 3 次重试，个别段仍失败会打印警告但不中断——少量缺段不影响 QA 精读质量。

**支持 YouTube 吗？**
主路径是 B站。YouTube 建议先用 `yt-dlp --write-sub --write-auto-sub` 取字幕；无字幕的视频可复用本脚本的转写逻辑（见 SKILL.md）。

**转写质量如何？**
SenseVoice 对中文口语效果不错，但专有名词（模型名/公司名/人名）常错，QA 精读环节会按上下文修正；引用原话前建议回听原片核对。

## 目录结构

```
video-reach/
├── SKILL.md                    # Claude Code skill 入口：工作流编排
├── scripts/
│   └── bili_transcribe.py      # 转写流水线（可独立运行）
└── references/
    └── qa-distill.md           # QA 精读的输出格式规范
```

## License

MIT
