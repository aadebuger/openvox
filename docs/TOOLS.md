# 工具链

OpenVox 提供三个 uv 自包含脚本,放在 `tools/` 目录下。每个脚本头部有 PEP 723 inline metadata,uv 会自动安装依赖,无需手动 pip install。

## batch_tts.py — 批量合成

读 JSON 文件(或整个目录)里的 `sentence` 字段,逐条合成音频,文件名用 `word` 字段。

### 基本用法

```bash
# 单文件
./tools/batch_tts.py prompts.json --base http://192.168.3.25:8013

# 整个目录(递归扫描 *.json,按文件名分子目录输出)
./tools/batch_tts.py prompts_dir/ --base http://192.168.3.25:8013
```

### 输入 JSON 格式

```json
[
  {"word": "apple", "sentence": "I eat an apple every day.", "prompt": "..."},
  {"word": "book",  "sentence": "This is my book.",         "prompt": "..."}
]
```

必须字段: `word`(文件名) 和 `sentence`(要合成的文本)。

### 输出结构

单文件输入:
```
audio/
├── apple.wav
├── book.wav
└── ...
```

目录输入:
```
audio/
├── level2_vocab_a_prompts/
│   ├── a_an.wav
│   ├── about.wav
│   └── ...
├── level2_vocab_b_prompts/
│   └── ...
```

### 全部参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `input` | (必填) | JSON 文件路径或目录 |
| `--base` | http://localhost:8013 | OpenVox 服务地址 |
| `--voice` | default | 音色控制,见下方 |
| `--style` | (空) | 风格/语速/情绪控制 |
| `--format` | mp3 | wav / mp3 / opus / flac |
| `--out-dir` | audio | 输出目录 |
| `--concurrency` | 2 | 并发数 |
| `--skip-existing` | false | 已存在文件跳过(断点续跑) |
| `--api-key` | (空) | 鉴权 token(原生路由不需要) |
| `--limit` | (全部) | 只处理前 N 条(测试用) |

### 音色控制(--voice)

| 取值 | 接口 | 说明 |
|---|---|---|
| `default` | POST /v1/tts | 模型自选音色 |
| `design:<描述>` | POST /v1/design | 文本描述生成新音色(每次有波动) |
| `<voice_id>` | POST /v1/clone | 固化后的稳定音色 |
| `ultimate:<voice_id>` | POST /v1/ultimate | 高保真克隆(需 transcript) |

### 风格控制(--style)

在每条 sentence 前自动套上 `(style)` 前缀,控制语速/情绪/节奏(不改变音色本身):

```bash
--style "slow and clear, for children"
--style "cheerful, slightly faster"
--style "calm and warm, like reading a storybook"
--style "very slow, emphasizing each word"
```

### 示例

```bash
# 固化音色 + 风格控制,批量合成整个目录
./tools/batch_tts.py prompts_dir/ \
  --base http://192.168.3.25:8013 \
  --voice teacher_v1 \
  --style "slow and clear, for children learning English" \
  --format wav --concurrency 4 --skip-existing \
  --out-dir /path/to/output

# Voice Design(每条可能音色略有波动)
./tools/batch_tts.py prompts.json \
  --voice "design:young American female teacher, warm and clear" \
  --format mp3

# 测试 3 条
./tools/batch_tts.py prompts.json --limit 3 --voice default
```

---

## freeze_voice.py — 固化音色

用 Voice Design 描述合成一段参考音频,上传到 OpenVox voice cache,生成稳定的 `voice_id`。
后续所有合成用这个 `voice_id`,音色完全一致。

### 流程

1. 用描述合成 N 个候选音频
2. 人工试听挑选最好的
3. 自动上传到 voice cache,输出 voice_id

### 基本用法

```bash
# 直接固化(1 个候选)
./tools/freeze_voice.py "young American female teacher, warm and clear" \
  --base http://192.168.3.25:8013

# 推荐:3 个候选,人工挑
./tools/freeze_voice.py "young female teacher, warm and clear" \
  --voice-id teacher_v1 --seeds 3 --base http://192.168.3.25:8013

# 自动挑第 2 个(脚本化)
./tools/freeze_voice.py "young teacher" --seeds 3 --pick 2 --voice-id teacher_v1
```

### 全部参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `description` | (必填) | Voice Design 描述 |
| `--voice-id` | frozen_\<timestamp\> | 固化后的 ID |
| `--ref-text` | 默认教学文本 | 参考文本(越长越稳) |
| `--seeds` | 1 | 候选数量 |
| `--pick` | (交互) | 直接指定用第几个 |
| `--base` | http://localhost:8013 | 服务地址 |
| `--out-dir` | voices_frozen | 输出目录 |

### 推荐描述

适合小学英语教学场景:

```bash
"cheerful young American female, warm and patient like a kindergarten teacher"
"gentle British female reading a storybook, clear Received Pronunciation"
"warm middle-aged male English teacher, encouraging tone"
"bright young child around 8 years old, clear pronunciation"
"neutral female news anchor, standard American English, clear articulation"
```

### 完整工作流

```bash
# 1. 固化音色
./tools/freeze_voice.py "cheerful young female teacher, warm" \
  --voice-id teacher_v1 --seeds 3 --base http://192.168.3.25:8013

# 2. 批量合成
./tools/batch_tts.py prompts_dir/ \
  --voice teacher_v1 --style "slow and clear, for children" \
  --format wav --concurrency 4 --skip-existing \
  --base http://192.168.3.25:8013
```

---

## test_client.py — 端到端测试

覆盖 OpenVox 所有接口,生成测试音频到 `out/` 目录。

### 基本用法

```bash
# 跑核心测试(无参考音频)
./tools/test_client.py --base http://192.168.3.25:8013

# 含克隆测试
./tools/test_client.py --voice-wav alice.wav

# 含 ultimate
./tools/test_client.py --voice-wav alice.wav --voice-transcript "参考音频里说的话"

# 单跑某些项
./tools/test_client.py health tts design

# 列出所有测试名
./tools/test_client.py --list
```

### 测试项

无参考音频(默认运行):

| 名称 | 接口 | 输出 |
|---|---|---|
| health | GET /health | — |
| tts | POST /v1/tts | 01-03_tts_*.mp3 |
| design | POST /v1/design (×5) | 04-08_design_*.mp3 |
| formats | wav/mp3/opus/flac/pcm | 09_format_*.* |
| openai | /v1/audio/speech (×3) | 10-12_openai_*.mp3 |
| sdk | openai-python SDK | 13_openai_sdk.mp3 |
| stream | WS /v1/stream | 14_stream.wav |

需要 --voice-wav:

| 名称 | 接口 | 输出 |
|---|---|---|
| voice | POST/GET /v1/voices | — |
| clone | POST /v1/clone (×2) | 15-16_clone*.mp3 |
| ultimate | POST /v1/ultimate | 17_ultimate.mp3 |
