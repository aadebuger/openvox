#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["httpx>=0.27"]
# ///
"""固化 Voice Design → 稳定的 voice_id。

流程:
  1. 用 design 描述 + 一段参考文本合成一段 wav
  2. 上传这段 wav 到 OpenVox voice cache,拿 voice_id
  3. 后续所有合成用 --voice <voice_id>,音色完全一致

用法:
  # 最简(用默认参考文本)
  ./freeze_voice.py "young American female teacher, warm and clear"

  # 自定义 voice_id (否则自动生成)
  ./freeze_voice.py "young female teacher" --voice-id teacher_v1

  # 自定义参考文本 (越长越稳,30-60 词推荐)
  ./freeze_voice.py "young teacher" --ref-text "Hello everyone, welcome to today's English class. Let's learn some new words together."

  # 指定服务地址
  ./freeze_voice.py "young teacher" --base http://192.168.3.25:8013

  # 多跑几次,人工挑最好的那个 (生成 seed_1.wav ... seed_3.wav 让你听)
  ./freeze_voice.py "young teacher" --seeds 3

  # 挑好第 2 个,固化
  ./freeze_voice.py "young teacher" --seeds 3 --pick 2

跑完会打印 voice_id,直接用:
  ./batch_tts.py prompts_dir/ --voice <voice_id> --format wav ...
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import httpx


# 默认参考文本:覆盖多种音素,让 voice cache 里的声纹更鲁棒
DEFAULT_REF_TEXT = (
    "Hello everyone, welcome to today's English lesson. "
    "Today we will learn many new words together. "
    "I hope you enjoy learning and have a wonderful time. "
    "Let's start our journey into the world of English."
)


async def synth_design(client, base, description, text, fmt="wav") -> bytes:
    """调 /v1/design 生成一段 wav。"""
    payload = {"text": text, "description": description, "format": fmt}
    r = await client.post(urljoin(base, "/v1/design"), json=payload, timeout=180)
    r.raise_for_status()
    return r.content


async def upload_voice(client, base, voice_id, name, wav_bytes, transcript) -> dict:
    """上传到 OpenVox voice cache。"""
    files = {"audio": (f"{voice_id}.wav", wav_bytes, "audio/wav")}
    data = {"voice_id": voice_id, "name": name, "transcript": transcript}
    r = await client.post(urljoin(base, "/v1/voices"),
                          files=files, data=data, timeout=60)
    if r.status_code == 409:
        raise RuntimeError(f"voice_id '{voice_id}' 已存在,换一个或先删掉")
    r.raise_for_status()
    return r.json()


async def delete_voice(client, base, voice_id):
    await client.delete(urljoin(base, f"/v1/voices/{voice_id}"), timeout=30)


def pick_interactive(seeds_dir: Path, n: int) -> int:
    print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  请试听 {seeds_dir}/seed_1.wav ... seed_{n}.wav")
    print(f"  挑一个你最喜欢的")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    while True:
        try:
            s = input(f"  输入编号 (1-{n}, 0 退出): ").strip()
            if s == "0":
                sys.exit(0)
            idx = int(s)
            if 1 <= idx <= n:
                return idx
        except (ValueError, EOFError, KeyboardInterrupt):
            sys.exit(1)
        print(f"  无效,请输入 1-{n}")


async def main_async(args):
    desc = args.description
    ref_text = args.ref_text or DEFAULT_REF_TEXT
    voice_id = args.voice_id or f"frozen_{int(time.time())}"
    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    print(f"描述:      {desc}")
    print(f"voice_id:  {voice_id}")
    print(f"参考文本:  {ref_text[:60]}...")
    print(f"种子数:    {args.seeds}")
    print()

    async with httpx.AsyncClient() as client:
        # 健康检查
        try:
            r = await client.get(urljoin(args.base, "/health"), timeout=10)
            info = r.json()
            print(f"服务: backend={info.get('backend')} sr={info.get('sample_rate')}\n")
        except Exception as e:
            print(f"⚠ /health 失败: {e}\n继续...\n")

        # 第一步:生成 N 个候选
        seeds_dir = out_root / "seeds"
        seeds_dir.mkdir(exist_ok=True)
        print(f"[1/3] 生成 {args.seeds} 个候选到 {seeds_dir}/ ...")
        wavs: list[bytes] = []
        for i in range(1, args.seeds + 1):
            t0 = time.time()
            wav = await synth_design(client, args.base, desc, ref_text)
            dt = time.time() - t0
            path = seeds_dir / f"seed_{i}.wav"
            path.write_bytes(wav)
            wavs.append(wav)
            print(f"      [{i}/{args.seeds}] {path}  ({len(wav)/1024:.1f} KB, {dt:.1f}s)")

        # 第二步:挑
        if args.seeds == 1:
            pick = 1
        elif args.pick is not None:
            pick = args.pick
            if not (1 <= pick <= args.seeds):
                print(f"✗ --pick {pick} 越界 (1-{args.seeds})")
                sys.exit(1)
        else:
            pick = pick_interactive(seeds_dir, args.seeds)

        chosen_wav = wavs[pick - 1]
        print(f"\n[2/3] 选中 seed_{pick}  ({len(chosen_wav)/1024:.1f} KB)")

        # 第三步:上传固化
        print(f"[3/3] 上传到 voice cache: {voice_id}")
        info = await upload_voice(
            client, args.base, voice_id,
            name=f"Frozen: {desc[:40]}",
            wav_bytes=chosen_wav,
            transcript=ref_text,
        )
        print(f"      时长 {info['duration_seconds']:.2f}s, sr {info['sample_rate']}")

        # 顺便把选中的 wav 另存一份
        final_wav = out_root / f"{voice_id}.wav"
        final_wav.write_bytes(chosen_wav)

        # 验证:用新 voice_id 合成一段测试,确认工作
        print(f"\n验证:用 voice_id={voice_id} 合成一段测试...")
        test_payload = {
            "text": "This is a test of the frozen voice. 这是固化音色的测试。",
            "voice_id": voice_id,
            "format": "wav",
        }
        r = await client.post(urljoin(args.base, "/v1/clone"),
                              json=test_payload, timeout=120)
        r.raise_for_status()
        test_path = out_root / f"{voice_id}_verify.wav"
        test_path.write_bytes(r.content)
        print(f"      {test_path}  ({len(r.content)/1024:.1f} KB)")

    print(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  ✅ 固化完成")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print(f"  voice_id:  {voice_id}")
    print(f"  参考音频:  {final_wav}")
    print(f"  验证音频:  {test_path}")
    print(f"")
    print(f"  现在可以用这个 voice_id 批量合成,音色完全一致:")
    print(f"")
    print(f"  ./batch_tts.py prompts_dir/ \\")
    print(f"    --base {args.base} \\")
    print(f"    --voice {voice_id} \\")
    print(f"    --format wav --concurrency 4 --skip-existing")
    print(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")


def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=__doc__)
    ap.add_argument("description",
                    help='Voice Design 描述,例如 "young female teacher, warm and clear"')
    ap.add_argument("--voice-id", default=None,
                    help="固化后的 voice_id(留空则自动生成 frozen_<timestamp>)")
    ap.add_argument("--ref-text", default=None,
                    help="参考文本(越长越稳,留空用默认教学风格)")
    ap.add_argument("--seeds", type=int, default=1,
                    help="生成几个候选让你挑(默认 1,直接用)")
    ap.add_argument("--pick", type=int, default=None,
                    help="配合 --seeds N 使用,直接指定用第几个(1-indexed),跳过交互")
    ap.add_argument("--base", default="http://localhost:8013")
    ap.add_argument("--out-dir", default="voices_frozen",
                    help="候选和验证音频输出目录")
    args = ap.parse_args()

    try:
        asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print("\n(中断)")
        sys.exit(1)
    except httpx.HTTPStatusError as e:
        print(f"\n✗ HTTP {e.response.status_code}: {e.response.text[:300]}")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ {type(e).__name__}: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
