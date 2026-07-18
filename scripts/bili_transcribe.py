#!/usr/bin/env python3
"""video-reach 转写流水线：B站视频链接 → 带时间轴逐字稿.

流程：取元数据 → 查 CC 字幕（有则直接用，免转写）→ bili audio 下载切分
→ SiliconFlow SenseVoice 并发转写 → 拼装 markdown 逐字稿 + segments.json。

依赖（本机已验证的安装方式，全部走 PyPI，不依赖 GitHub 直连）：
  uv tool install bilibili-cli --with av --python 3.12
  key 文件: ~/.agent-reach/siliconflow.key  (https://cloud.siliconflow.cn 注册后创建)

用法：
  python3 bili_transcribe.py <B站链接或BV号> [--outdir DIR] [--workers 8]
                             [--max-segments N]   # 冒烟测试用，只转前 N 段
"""
import argparse
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")
KEY_FILE = Path.home() / ".agent-reach" / "siliconflow.key"
SF_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
SF_MODEL = "FunAudioLLM/SenseVoiceSmall"
SEGMENT_SECONDS = 25  # bili audio 默认切分时长


def die(msg: str) -> None:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def find_bili() -> str:
    for cand in (shutil.which("bili"), str(Path.home() / ".local/bin/bili")):
        if cand and os.access(cand, os.X_OK):
            return cand
    die("找不到 bili 命令。安装: uv tool install bilibili-cli --with av --python 3.12")


def api_session():
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", UA), ("Referer", "https://www.bilibili.com/")]
    opener.open("https://www.bilibili.com/", timeout=15).read()  # 预热拿 cookie
    return opener


def api_get(opener, url: str) -> dict:
    with opener.open(url, timeout=20) as r:
        d = json.loads(r.read().decode())
    if d.get("code") != 0:
        die(f"B站 API 返回错误 {d.get('code')}: {d.get('message')} ({url})")
    return d["data"]


def fmt_ts(sec: int) -> str:
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def try_cc_subtitles(opener, bvid: str, cid: int):
    """有 CC 字幕就直接下载，跳过整个音频转写环节。"""
    data = api_get(opener, f"https://api.bilibili.com/x/player/wbi/v2?bvid={bvid}&cid={cid}")
    subs = (data.get("subtitle") or {}).get("subtitles") or []
    if not subs:
        return None
    url = subs[0].get("subtitle_url", "")
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    with opener.open(url, timeout=20) as r:
        body = json.loads(r.read().decode())
    return [{"start": int(x["from"]), "text": x["content"].strip()} for x in body.get("body", [])]


def transcribe_one(wav: Path, key: str) -> str:
    for attempt in range(1, 4):
        p = subprocess.run(
            ["curl", "-s", "--max-time", "90", SF_URL,
             "-H", f"Authorization: Bearer {key}",
             "-F", f"model={SF_MODEL}", "-F", f"file=@{wav}"],
            capture_output=True, text=True)
        try:
            resp = json.loads(p.stdout)
            if "text" in resp:
                # SenseVoice 会混入 🎼😊 等音频事件符号，剔除
                return re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", resp["text"]).strip()
        except json.JSONDecodeError:
            pass
        if attempt < 3:
            import time
            time.sleep(attempt * 2)
    raise RuntimeError(f"{wav.name} 转写失败: {p.stdout[:200]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url", help="B站链接或 BV 号")
    ap.add_argument("--outdir", default=".", help="输出目录，默认当前目录")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-segments", type=int, default=0, help="仅转前 N 段（测试用）")
    args = ap.parse_args()

    m = re.search(r"(BV[0-9A-Za-z]{10})", args.url)
    if not m:
        die(f"无法从输入中解析 BV 号: {args.url}")
    bvid = m.group(1)
    outdir = Path(args.outdir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    opener = api_session()
    meta = api_get(opener, f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")
    title, cid = meta["title"], meta["cid"]
    duration = meta["duration"]
    safe_title = re.sub(r'[/\\:*?"<>|]', "_", title)[:60]
    print(f"视频: {title}\nUP主: {meta['owner']['name']}  时长: {fmt_ts(duration)}")

    # 路径一：CC 字幕直取
    entries = None
    cc = try_cc_subtitles(opener, bvid, cid)
    if cc:
        print(f"发现 CC 字幕（{len(cc)} 条），跳过音频转写。")
        entries = cc
    else:
        # 路径二：音频转写
        if not KEY_FILE.is_file() or not KEY_FILE.read_text().strip():
            die(f"缺少 SiliconFlow key（无 CC 字幕，需要 ASR 转写）。\n"
                f"  1. https://cloud.siliconflow.cn 注册并新建 API 密钥\n"
                f"  2. printf '%s' 'sk-xxx' > {KEY_FILE} && chmod 600 {KEY_FILE}")
        key = KEY_FILE.read_text().strip()
        bili = find_bili()

        seg_dir = outdir / f".segments-{bvid}"
        wavs = sorted(seg_dir.glob("seg_*.wav"))
        if not wavs:  # 已有切分结果则复用（重跑不重复下载）
            print("下载并切分音频…")
            p = subprocess.run([bili, "audio", bvid, "-o", str(seg_dir)],
                               capture_output=True, text=True)
            wavs = sorted(seg_dir.glob("**/seg_*.wav"))
            if not wavs:
                die(f"bili audio 未产出分片。输出:\n{p.stdout[-500:]}\n{p.stderr[-500:]}")
        if args.max_segments:
            wavs = wavs[: args.max_segments]
        print(f"共 {len(wavs)} 段，开始 {args.workers} 路并发转写…")

        results, failed = {}, []
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(transcribe_one, w, key): w for w in wavs}
            done = 0
            for fut in as_completed(futs):
                w = futs[fut]
                idx = int(re.search(r"seg_(\d+)", w.name).group(1))
                try:
                    results[idx] = fut.result()
                except RuntimeError as e:
                    failed.append(str(e))
                done += 1
                if done % 25 == 0 or done == len(wavs):
                    print(f"  进度 {done}/{len(wavs)}")
        if failed:
            print(f"警告: {len(failed)} 段转写失败:\n  " + "\n  ".join(failed[:5]))
        entries = [{"start": i * SEGMENT_SECONDS, "text": t}
                   for i, t in sorted(results.items()) if t]

    # 拼装输出：每 ~100 秒一个时间轴块，便于阅读和回查
    (outdir / f"{safe_title}-segments.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# {title} — 逐字稿\n",
             f"> UP主: {meta['owner']['name']} ｜ 时长: {fmt_ts(duration)} ｜ "
             f"来源: https://www.bilibili.com/video/{bvid}\n",
             f"> 机器转写（{'CC字幕' if cc else 'SenseVoice ASR'}），"
             f"专有名词可能有误，引用前请回听原片核对。\n"]
    block, block_start = [], 0
    for e in entries:
        if block and e["start"] - block_start >= 100:
            lines.append(f"\n## [{fmt_ts(block_start)}]\n\n" + "".join(block))
            block, block_start = [], e["start"]
        elif not block:
            block_start = e["start"]
        block.append(e["text"] if e["text"].endswith(("。", "！", "？", "…", "\"", "'"))
                     else e["text"] + " ")
    if block:
        lines.append(f"\n## [{fmt_ts(block_start)}]\n\n" + "".join(block))

    md_path = outdir / f"{safe_title}-逐字稿.md"
    md_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n完成:\n  逐字稿: {md_path}\n  分段数据: {outdir / (safe_title + '-segments.json')}")


if __name__ == "__main__":
    main()
