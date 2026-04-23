#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "requests>=2.31",
#   "openai>=1.50",
#   "websockets>=12.0",
# ]
# ///
"""OpenVox 测试客户端(uv 自包含,无需手动装依赖)。

用法:
  ./test_client.py                                          # 跑核心测试(无参考音频)
  ./test_client.py --base http://server:8013                # 远程
  ./test_client.py --voice-wav alice.wav                    # 带克隆测试
  ./test_client.py --voice-wav alice.wav \\
      --voice-transcript "参考音频里说的话"                   # 含 ultimate
  ./test_client.py tts design                               # 单跑某些项
  ./test_client.py --list                                   # 列出所有测试

无参考音频(默认):  health tts design formats openai sdk stream
需要参考音频:        voice clone ultimate

第一次跑会自动用 uv 装依赖,几秒搞定。
"""
import argparse
import json
import sys
import time
import wave
from pathlib import Path
from urllib.parse import urljoin

import requests

OUT = Path("out")
OUT.mkdir(exist_ok=True)


def banner(name: str):
    print(f"\n{'━' * 60}")
    print(f"  ▶ {name}")
    print(f"{'━' * 60}")


def check(resp, label):
    ok = resp.status_code < 400
    sym = "✓" if ok else "✗"
    print(f"  [{sym}] {label}: {resp.status_code}")
    if not ok:
        print(f"      body: {resp.text[:300]}")
    return ok


def save(resp, fname):
    p = OUT / fname
    p.write_bytes(resp.content)
    kb = len(resp.content) / 1024
    print(f"  → {p}  ({kb:.1f} KB)")
    return p


# ───────────────────────────── 无参考音频测试 ─────────────────────────────

def test_health(base, **_):
    banner("health check")
    r = requests.get(urljoin(base, "/health"), timeout=10)
    if check(r, "GET /health"):
        info = r.json()
        for k in ("backend", "model", "sample_rate", "voices"):
            print(f"      {k:12s} = {info.get(k)}")


def test_tts(base, **_):
    """纯 TTS,完全无参考音频,模型自己选音色。"""
    banner("基础 TTS (无参考音色)")
    cases = [
        ("中文短句", "你好,我是 OpenVox。今天天气不错。", "01_tts_zh.mp3"),
        ("英文短句", "Hello, this is OpenVox running with VoxCPM2.", "02_tts_en.mp3"),
        ("混合长句", "我们今天测试 OpenVox 的 multilingual 功能,it works really well 嗯。",
         "03_tts_mix.mp3"),
    ]
    for label, text, fname in cases:
        print(f"\n  {label}: {text[:40]}...")
        payload = {"text": text, "format": "mp3"}
        t0 = time.time()
        r = requests.post(urljoin(base, "/v1/tts"), json=payload, timeout=120)
        if check(r, f"POST /v1/tts ({time.time()-t0:.1f}s)"):
            save(r, fname)


def test_design(base, **_):
    """Voice Design — VoxCPM2 杀手锏:纯文本描述生成新音色。"""
    banner("Voice Design (文本描述生成新音色,无需任何参考音频)")
    cases = [
        ("一位年轻女性,声音温柔甜美",
         "你好,欢迎来到 OpenVox。希望你喜欢这个声音。",
         "04_design_zh_woman_gentle.mp3"),
        ("一位中年男性,声音低沉有磁性",
         "晚上好,这里是新闻播报。今天的头条是 OpenVox 上线了。",
         "05_design_zh_man_deep.mp3"),
        ("elderly Cantonese man, warm and slow",
         "今日天气几好,出去行下街啦。",
         "06_design_cantonese.mp3"),
        ("an excited young man speaking American English, fast pace",
         "Welcome to the OpenVox demo! This voice is generated entirely from a text description!",
         "07_design_en_excited.mp3"),
        ("a calm female news anchor, professional tone",
         "Good evening. Tonight's top story: zero-shot voice synthesis has reached a new milestone.",
         "08_design_en_anchor.mp3"),
    ]
    for desc, text, fname in cases:
        print(f"\n  描述: {desc}")
        payload = {"text": text, "description": desc, "format": "mp3"}
        t0 = time.time()
        r = requests.post(urljoin(base, "/v1/design"), json=payload, timeout=120)
        if check(r, f"POST /v1/design ({time.time()-t0:.1f}s)"):
            save(r, fname)


def test_formats(base, **_):
    banner("输出格式测试 (wav / mp3 / opus / flac / pcm)")
    text = "Format test."
    for fmt in ["wav", "mp3", "opus", "flac", "pcm"]:
        payload = {"text": text, "format": fmt}
        r = requests.post(urljoin(base, "/v1/tts"), json=payload, timeout=60)
        if check(r, f"format={fmt}"):
            ext = fmt if fmt != "pcm" else "raw"
            save(r, f"09_format.{ext}")


def test_openai_compat(base, **_):
    banner("OpenAI 兼容路由")

    r = requests.get(urljoin(base, "/v1/models"))
    if check(r, "GET /v1/models"):
        models = r.json()
        print(f"      {[m['id'] for m in models.get('data', [])]}")

    cases = [
        ("voice=default", {
            "model": "voxcpm2", "voice": "default",
            "input": "Hello from the OpenAI compatible endpoint.",
            "response_format": "mp3",
        }, "10_openai_default.mp3"),
        ("voice=design:...", {
            "model": "voxcpm2",
            "voice": "design:young woman, gentle and warm",
            "input": "你好,我是通过 OpenAI 协议调用的 Voice Design 音色。",
            "response_format": "mp3",
        }, "11_openai_design.mp3"),
        ("with instructions", {
            "model": "voxcpm2", "voice": "default",
            "input": "This is spoken with explicit instructions.",
            "instructions": "speak slowly with a sad tone",
            "response_format": "mp3",
        }, "12_openai_instructions.mp3"),
    ]
    for label, payload, fname in cases:
        t0 = time.time()
        r = requests.post(urljoin(base, "/v1/audio/speech"), json=payload, timeout=120)
        if check(r, f"POST /v1/audio/speech ({label}, {time.time()-t0:.1f}s)"):
            save(r, fname)


def test_openai_sdk(base, **_):
    banner("openai-python SDK 调用")
    from openai import OpenAI
    client = OpenAI(base_url=urljoin(base, "/v1"), api_key="not-needed")

    models = client.models.list()
    print(f"  [✓] models.list: {[m.id for m in models.data]}")

    out = OUT / "13_openai_sdk.mp3"
    t0 = time.time()
    with client.audio.speech.with_streaming_response.create(
        model="voxcpm2",
        voice="design:professional male news anchor",
        input="This audio was generated using the official OpenAI Python SDK pointing to OpenVox.",
        response_format="mp3",
    ) as resp:
        resp.stream_to_file(out)
    print(f"  [✓] speech.create ({time.time()-t0:.1f}s) → {out}")


def test_websocket_stream(base, **_):
    banner("WebSocket 流式 (/v1/stream)")
    import asyncio
    import websockets

    ws_url = base.replace("http://", "ws://").replace("https://", "wss://") + "/v1/stream"

    async def run():
        chunks = []
        sample_rate = 0
        t0 = time.time()
        ttfb = None
        try:
            async with websockets.connect(ws_url, max_size=None) as ws:
                await ws.send(json.dumps({
                    "text": "这是一个流式合成测试。每一个 chunk 都通过 WebSocket 推过来。",
                }))
                while True:
                    msg = await asyncio.wait_for(ws.recv(), timeout=120)
                    if isinstance(msg, bytes):
                        if ttfb is None:
                            ttfb = time.time() - t0
                            print(f"  [✓] TTFB: {ttfb*1000:.0f}ms")
                        chunks.append(msg)
                    else:
                        info = json.loads(msg)
                        sample_rate = info.get("sample_rate", 24000)
                        print(f"  [✓] done: sample_rate={sample_rate}")
                        break
        except Exception as e:
            print(f"  [✗] WS 失败: {e}")
            return

        if chunks:
            pcm = b"".join(chunks)
            out = OUT / "14_stream.wav"
            with wave.open(str(out), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sample_rate)
                w.writeframes(pcm)
            print(f"  → {out}  PCM {len(pcm)/1024:.1f} KB,共 {len(chunks)} chunks")

    asyncio.run(run())


# ───────────────────────────── 需要参考音频的测试 ─────────────────────────────

def test_voice(base, voice_wav, **_):
    banner("Voice 管理 (上传/列表/删除)")
    if not voice_wav or not Path(voice_wav).exists():
        print(f"  ⚠ 跳过:--voice-wav 未提供或文件不存在")
        return None

    voice_id = f"test_{int(time.time())}"
    with open(voice_wav, "rb") as f:
        files = {"audio": (Path(voice_wav).name, f, "audio/wav")}
        data = {"voice_id": voice_id, "name": "Test Voice", "transcript": ""}
        r = requests.post(urljoin(base, "/v1/voices"), files=files, data=data, timeout=60)
    if check(r, f"POST /v1/voices ({voice_id})"):
        info = r.json()
        print(f"      duration: {info['duration_seconds']:.2f}s, sr: {info['sample_rate']}")

    r = requests.get(urljoin(base, "/v1/voices"))
    if check(r, "GET /v1/voices"):
        voices = r.json()
        print(f"      共 {len(voices)} 个: {[v['voice_id'] for v in voices]}")

    return voice_id


def test_clone(base, voice_id=None, **_):
    banner(f"Controllable Cloning (voice_id={voice_id})")
    if not voice_id:
        print("  ⚠ 跳过:无 voice_id (先跑 voice 测试)")
        return

    cases = [
        ("基础克隆",
         "这是用上传音色克隆出来的声音。Hello from the cloned voice.",
         "15_clone.mp3"),
        ("带情绪控制",
         "(slightly faster, cheerful tone)And this is the same voice with style control.",
         "16_clone_styled.mp3"),
    ]
    for label, text, fname in cases:
        payload = {"text": text, "voice_id": voice_id, "format": "mp3"}
        t0 = time.time()
        r = requests.post(urljoin(base, "/v1/clone"), json=payload, timeout=120)
        if check(r, f"POST /v1/clone ({label}, {time.time()-t0:.1f}s)"):
            save(r, fname)


def test_ultimate(base, voice_wav, voice_transcript, **_):
    banner("Ultimate Cloning (高保真,需 transcript)")
    if not voice_wav or not Path(voice_wav).exists() or not voice_transcript:
        print("  ⚠ 跳过:需要 --voice-wav 和 --voice-transcript")
        return

    voice_id = f"test_ult_{int(time.time())}"
    with open(voice_wav, "rb") as f:
        files = {"audio": (Path(voice_wav).name, f, "audio/wav")}
        data = {"voice_id": voice_id, "name": "Test Ultimate", "transcript": voice_transcript}
        r = requests.post(urljoin(base, "/v1/voices"), files=files, data=data, timeout=60)
    if not check(r, f"POST /v1/voices (with transcript)"):
        return

    payload = {
        "text": "这是 ultimate cloning 模式合成的声音,保真度最高。",
        "voice_id": voice_id, "format": "mp3",
    }
    t0 = time.time()
    r = requests.post(urljoin(base, "/v1/ultimate"), json=payload, timeout=180)
    if check(r, f"POST /v1/ultimate ({time.time()-t0:.1f}s)"):
        save(r, "17_ultimate.mp3")


# ───────────────────────────── orchestration ─────────────────────────────

NO_AUDIO_TESTS = ["health", "tts", "design", "formats", "openai", "sdk", "stream"]
AUDIO_TESTS = ["voice", "clone", "ultimate"]
ALL_TESTS = NO_AUDIO_TESTS + AUDIO_TESTS

DISPATCH = {
    "health": test_health, "tts": test_tts, "design": test_design,
    "formats": test_formats, "openai": test_openai_compat,
    "sdk": test_openai_sdk, "stream": test_websocket_stream,
    "voice": test_voice, "clone": test_clone, "ultimate": test_ultimate,
}


def main():
    ap = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description=__doc__)
    ap.add_argument("--base", default="http://localhost:8013")
    ap.add_argument("--voice-wav", default=None)
    ap.add_argument("--voice-transcript", default=None)
    ap.add_argument("--list", action="store_true", help="列出所有测试项")
    ap.add_argument("tests", nargs="*",
                    help=f"测试项,留空跑核心: {' '.join(NO_AUDIO_TESTS)}")
    args = ap.parse_args()

    if args.list:
        print("无参考音频(默认运行):")
        for t in NO_AUDIO_TESTS:
            print(f"  - {t}")
        print("需要 --voice-wav:")
        for t in AUDIO_TESTS:
            print(f"  - {t}")
        return

    print(f"OpenVox test client → {args.base}")
    print(f"输出目录: {OUT.absolute()}")

    if args.tests:
        selected = args.tests
    else:
        selected = NO_AUDIO_TESTS[:]
        if args.voice_wav:
            selected += ["voice", "clone"]
            if args.voice_transcript:
                selected += ["ultimate"]

    # clone 依赖 voice
    if "clone" in selected and "voice" not in selected:
        selected.insert(selected.index("clone"), "voice")

    voice_id = None
    for name in selected:
        if name not in DISPATCH:
            print(f"\n  ⚠ 未知测试: {name}")
            continue
        try:
            kwargs = {
                "voice_wav": args.voice_wav,
                "voice_transcript": args.voice_transcript,
                "voice_id": voice_id,
            }
            ret = DISPATCH[name](args.base, **kwargs)
            if name == "voice":
                voice_id = ret
        except KeyboardInterrupt:
            print("\n  (中断)")
            sys.exit(1)
        except Exception as e:
            print(f"  [✗] 测试 {name} 异常: {type(e).__name__}: {e}")

    print(f"\n{'━' * 60}")
    print(f"  完成。生成 {len(list(OUT.glob('*')))} 个文件,在 {OUT.absolute()}")
    print(f"{'━' * 60}\n")


if __name__ == "__main__":
    main()
