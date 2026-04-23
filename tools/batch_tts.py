#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["httpx>=0.27", "tqdm>=4.66"]
# ///
"""批量合成 vocab JSON 里的 sentence。

输入 JSON 格式:
  [{"word": "apple", "sentence": "I eat an apple.", "prompt": "..."}, ...]

输入支持单文件或目录:
  - 单文件:audio/<word>.<ext>
  - 目录:  audio/<json_basename>/<word>.<ext>  (按文件名分子目录)

用法:
  ./batch_tts.py prompts.json                                # 单文件
  ./batch_tts.py /path/to/prompts_dir                        # 目录,递归扫描 *.json
  ./batch_tts.py prompts/ --voice "design:young teacher"
  ./batch_tts.py prompts/ --concurrency 4 --skip-existing    # 断点续跑大批量
  ./batch_tts.py prompts/ --base http://server:8013

常用 voice 取值(走原生路由,无鉴权):
  default                  普通 TTS,模型自选音色
  design:<描述>            Voice Design,如 "design:young female teacher"
  <voice_id>               用上传的缓存音色
  ultimate:<voice_id>      高保真克隆
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import httpx
from tqdm import tqdm


def sanitize(word: str) -> str:
    """word 可能含 / 等不安全字符,清洗成可做文件名的字符串。"""
    bad = '/\\:*?"<>|'
    out = "".join("_" if c in bad else c for c in word.strip())
    return out or "unknown"


async def synth_one(client: httpx.AsyncClient, base: str, item: dict,
                    voice: str, fmt: str, out_dir: Path,
                    skip_existing: bool, headers: dict,
                    style: str = "") -> tuple[str, bool, str]:
    """走 OpenVox 原生路由(无鉴权,且少一层 OpenAI 协议转换)。

    voice 取值映射:
      "default"             → POST /v1/tts            (无参考音色)
      "design:<描述>"        → POST /v1/design         (Voice Design)
      "ultimate:<voice_id>" → POST /v1/ultimate       (高保真克隆)
      "<voice_id>"          → POST /v1/clone          (缓存音色)

    style: 可选,给每个 sentence 套上 (style) 前缀,控制语速/情绪/节奏。
      如 "slow and clear" / "cheerful, slightly faster"
    """
    word = item["word"]
    sentence = item["sentence"]
    # 套风格
    if style:
        s = style.strip().lstrip("(").rstrip(")")
        sentence = f"({s}){sentence}"

    fname = f"{sanitize(word)}.{fmt}"
    out_path = out_dir / fname

    if skip_existing and out_path.exists() and out_path.stat().st_size > 0:
        return word, True, "skip"

    v = (voice or "default").strip()
    if v == "default":
        endpoint = "/v1/tts"
        payload = {"text": sentence, "format": fmt}
    elif v.startswith("design:"):
        endpoint = "/v1/design"
        payload = {
            "text": sentence,
            "description": v[len("design:"):].strip(),
            "format": fmt,
        }
    elif v.startswith("ultimate:"):
        endpoint = "/v1/ultimate"
        payload = {
            "text": sentence,
            "voice_id": v[len("ultimate:"):].strip(),
            "format": fmt,
        }
    else:
        endpoint = "/v1/clone"
        payload = {"text": sentence, "voice_id": v, "format": fmt}

    try:
        r = await client.post(urljoin(base, endpoint),
                              json=payload, headers=headers, timeout=180.0)
        if r.status_code >= 400:
            return word, False, f"HTTP {r.status_code}: {r.text[:120]}"
        out_path.write_bytes(r.content)
        return word, True, f"{len(r.content)/1024:.1f}KB"
    except Exception as e:
        return word, False, f"{type(e).__name__}: {e}"


async def main_async(args):
    # 收集所有 JSON 文件
    in_path = Path(args.input)
    if in_path.is_dir():
        json_files = sorted(in_path.rglob("*.json"))
        if not json_files:
            print(f"  ⚠ 目录 {in_path} 下没有 .json 文件")
            return
        print(f"目录模式: {in_path}  ({len(json_files)} 个 JSON)")
    elif in_path.is_file():
        json_files = [in_path]
    else:
        print(f"  ✗ 路径不存在: {in_path}")
        sys.exit(1)

    # 加载所有条目,记录每条来自哪个文件 (用于按文件分目录输出)
    all_items = []
    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  ⚠ 跳过 {jf.name}: {e}")
            continue
        if not isinstance(data, list):
            print(f"  ⚠ 跳过 {jf.name}: 顶层不是 list")
            continue
        for item in data:
            if "word" not in item or "sentence" not in item:
                continue
            all_items.append((jf, item))

    if args.limit:
        all_items = all_items[:args.limit]

    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    import os
    api_key = args.api_key or os.environ.get("OPENVOX_API_KEY", "")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    print(f"目标:    {args.base}")
    print(f"音色:    {args.voice}")
    if args.style:
        print(f"风格:    ({args.style})")
    print(f"格式:    {args.format}")
    print(f"并发:    {args.concurrency}")
    print(f"鉴权:    {'已设 (Bearer ' + api_key[:6] + '...)' if api_key else '无'}")
    print(f"输出:    {out_root.absolute()}")
    print(f"任务数:  {len(all_items)} (跨 {len(set(jf for jf,_ in all_items))} 个文件)")
    print()

    sem = asyncio.Semaphore(args.concurrency)
    failed = []
    skipped = 0
    succeeded = 0
    t0 = time.time()

    async with httpx.AsyncClient() as client:
        try:
            r = await client.get(urljoin(args.base, "/health"), timeout=10)
            info = r.json()
            print(f"  服务: backend={info.get('backend')} sr={info.get('sample_rate')}\n")
        except Exception as e:
            print(f"  ⚠ /health 失败: {e}\n  继续尝试...\n")

        async def bounded(jf, item):
            async with sem:
                sub = out_root / jf.stem if in_path.is_dir() else out_root
                sub.mkdir(parents=True, exist_ok=True)
                return await synth_one(client, args.base, item, args.voice,
                                       args.format, sub, args.skip_existing,
                                       headers, args.style)

        tasks = [asyncio.create_task(bounded(jf, it)) for jf, it in all_items]
        with tqdm(total=len(tasks), unit="word") as pbar:
            for coro in asyncio.as_completed(tasks):
                word, ok, msg = await coro
                if not ok:
                    failed.append((word, msg))
                    pbar.write(f"  ✗ {word:20s} {msg}")
                elif msg == "skip":
                    skipped += 1
                else:
                    succeeded += 1
                pbar.update(1)
                pbar.set_postfix(ok=succeeded, skip=skipped, fail=len(failed))

    dt = time.time() - t0
    print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  完成: {succeeded} 成功 / {skipped} 跳过 / {len(failed)} 失败")
    print(f"  耗时: {dt:.1f}s  (平均 {dt/max(len(all_items),1):.2f}s/条)")
    print(f"  输出: {out_root.absolute()}")
    if failed:
        print(f"\n  失败列表 (前 20 条):")
        for w, m in failed[:20]:
            print(f"    - {w}: {m}")
        if len(failed) > 20:
            print(f"    ... 还有 {len(failed)-20} 条")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")


def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=__doc__)
    ap.add_argument("input", help="输入 JSON 文件路径,或包含多个 JSON 的目录(递归扫描 *.json)")
    ap.add_argument("--base", default="http://localhost:8013")
    ap.add_argument("--voice", default="default",
                    help='音色: "default" | "design:<描述>" | "<voice_id>" | "ultimate:<voice_id>"')
    ap.add_argument("--style", default="",
                    help='风格/语速/情绪控制(套在每条 sentence 前,格式 (style)sentence)。'
                         '例如 "slow and clear" / "cheerful, slightly faster" / "slow, for children"')
    ap.add_argument("--format", default="mp3", choices=["mp3", "wav", "opus", "flac"])
    ap.add_argument("--out-dir", default="audio")
    ap.add_argument("--concurrency", type=int, default=2,
                    help="并发请求数 (vanilla 后端建议 1-2,nano 可以 4-8)")
    ap.add_argument("--skip-existing", action="store_true",
                    help="已存在的文件跳过,适合断点续跑")
    ap.add_argument("--api-key", default=None,
                    help="OpenVox 鉴权 token (也可用环境变量 OPENVOX_API_KEY)")
    ap.add_argument("--limit", type=int, default=None,
                    help="只处理前 N 条 (测试用)")
    args = ap.parse_args()

    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\n  (中断)")
        sys.exit(1)


if __name__ == "__main__":
    main()
