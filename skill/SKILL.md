---
name: openvox-tts
description: Deploy and use OpenVox TTS server (VoxCPM2 wrapper with OpenAI-compatible routes). Trigger when the user mentions OpenVox, VoxCPM2, batch TTS, voice design, voice cloning, freeze voice, or asks to generate speech/audio from text using their self-hosted TTS server. Also trigger when user asks about managing voices, controlling speech style/pace/emotion, or batch-processing vocabulary/sentence JSON files into audio. Do NOT trigger for general TTS questions unrelated to OpenVox/VoxCPM2, or for cloud TTS APIs like ElevenLabs/Azure.
---

# OpenVox TTS Skill

This skill covers deploying, operating, and using the OpenVox server and its CLI tools.

## What is OpenVox

OpenVox is a FastAPI wrapper around VoxCPM2 (a 2B-parameter open-source TTS model by OpenBMB), providing:
- OpenAI-compatible `/v1/audio/speech` endpoint
- Native routes for TTS, Voice Design, Clone, Ultimate Clone, WebSocket streaming
- Voice cache (upload reference audio once, get a `voice_id` for reuse)
- Dual backend: `vanilla` (voxcpm pip package) and `nano` (nano-vllm-voxcpm, high-throughput)
- CLI tools: `batch_tts.py`, `freeze_voice.py`, `test_client.py`

## Server location and config

- Default install path: `/mnt/modelall/openvox`
- Config file: `/mnt/modelall/openvox/.env`
- Model weights: `/mnt/modelall/openvox/models/VoxCPM2/`
- Voice cache: `/mnt/modelall/openvox/voices/`
- Default port: 8013
- Python environment: `/mnt/modelall/openvox/.venv/` (managed by uv)

## Starting/stopping the server

```bash
cd /mnt/modelall/openvox

# Start (foreground)
./start.sh

# Start (tmux background)
tmux new -s openvox -d './start.sh'
tmux attach -t openvox          # view logs
# Ctrl+B D to detach

# Stop
tmux kill-session -t openvox

# Restart (after changing .env)
tmux kill-session -t openvox && tmux new -s openvox -d './start.sh'
```

## Health check

```bash
curl http://localhost:8013/health
```

## Key .env settings

```bash
ENGINE_BACKEND=nano              # or vanilla
MODEL_DIR=models/VoxCPM2
DEFAULT_CFG=2.0
DEFAULT_TIMESTEPS=10
API_KEY=                         # empty = no auth on OpenAI routes
# IMPORTANT: no trailing comments on string fields
```

## API quick reference

### Native routes (no auth required)

```bash
# Basic TTS
curl -X POST http://localhost:8013/v1/tts \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello", "format": "wav"}' --output out.wav

# Voice Design (generate voice from text description, no reference audio needed)
curl -X POST http://localhost:8013/v1/design \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello", "description": "young woman, gentle", "format": "wav"}' --output out.wav

# Upload voice
curl -X POST http://localhost:8013/v1/voices \
  -F "voice_id=alice" -F "name=Alice" -F "transcript=..." -F "audio=@ref.wav"

# Clone with cached voice
curl -X POST http://localhost:8013/v1/clone \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello", "voice_id": "alice", "format": "wav"}' --output out.wav

# Ultimate clone (voice must have transcript)
curl -X POST http://localhost:8013/v1/ultimate \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello", "voice_id": "alice", "format": "wav"}' --output out.wav

# List voices
curl http://localhost:8013/v1/voices
```

### OpenAI-compatible routes (auth required if API_KEY is set)

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:8013/v1", api_key="not-needed")

client.audio.speech.create(
    model="voxcpm2",
    voice="design:young female teacher, warm",
    input="Hello world",
    response_format="mp3",
).stream_to_file("out.mp3")
```

voice field encoding:
- `"default"` → plain TTS
- `"design:<description>"` → Voice Design
- `"<voice_id>"` → cached voice clone
- `"ultimate:<voice_id>"` → high-fidelity clone

## CLI tools

All tools are uv self-contained scripts (PEP 723). First run auto-installs deps.

### batch_tts.py — Batch synthesis

```bash
# Single JSON file
./tools/batch_tts.py prompts.json \
  --base http://192.168.3.25:8013 \
  --voice default --format wav --concurrency 1

# Entire directory (recursive *.json, outputs grouped by filename)
./tools/batch_tts.py prompts_dir/ \
  --base http://192.168.3.25:8013 \
  --voice teacher_v1 --format wav --concurrency 4 \
  --style "slow and clear, for children" \
  --skip-existing --out-dir /path/to/output
```

Input JSON format: `[{"word": "apple", "sentence": "I eat an apple."}, ...]`

Key flags:
- `--voice`: `default` | `design:<desc>` | `<voice_id>` | `ultimate:<voice_id>`
- `--style`: wraps each sentence with `(style)` prefix for pace/emotion control
- `--concurrency`: 1-2 for vanilla, 4-8 for nano
- `--skip-existing`: skip already-generated files (resume after interrupt)
- `--out-dir`: output directory
- `--limit N`: only process first N items (for testing)

### freeze_voice.py — Freeze Voice Design into stable voice_id

```bash
# Generate 3 candidates, pick interactively
./tools/freeze_voice.py "young female teacher, warm and clear" \
  --voice-id teacher_v1 --seeds 3 --base http://192.168.3.25:8013

# Then use the voice_id in batch_tts
./tools/batch_tts.py prompts_dir/ --voice teacher_v1 ...
```

### test_client.py — End-to-end testing

```bash
./tools/test_client.py --base http://192.168.3.25:8013
./tools/test_client.py --list                    # show all test names
./tools/test_client.py health tts design         # run specific tests
```

## Common issues

1. **401 on batch_tts.py**: batch_tts uses native routes (no auth). If you get 401, check `.env` has `API_KEY=` with no trailing comment.
2. **torch version mismatch**: recommend torch 2.5.x + cu121 for compatibility with flash-attn and voxcpm.
3. **flash-attn build fails**: use prebuilt wheel from https://github.com/Dao-AILab/flash-attention/releases
4. **Voice Design inconsistency across words**: use `freeze_voice.py` to lock a voice_id, then use `--voice <voice_id>` in batch_tts.
5. **Model downloads to home disk**: install.sh sets `HF_HOME` to install dir. If model ended up in `~/.cache`, delete and re-run install.

## Voice style recommendations for children's English learning

```bash
--voice "design:cheerful young American female, warm and patient"
--voice "design:gentle British female, clear Received Pronunciation, slow"
--voice "design:warm middle-aged male teacher, encouraging tone"
--voice "design:bright child around 8 years old, clear pronunciation"
```

Style modifiers:
```bash
--style "slow and clear, for children"
--style "cheerful, slightly faster"
--style "very slow, emphasizing each word"
```
