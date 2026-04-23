# OpenVox

VoxCPM2 的生产级 FastAPI 包装,带 **OpenAI 兼容路由** 和 **双后端可切换**。

## 特性

- **完整覆盖 VoxCPM2 能力**:基础 TTS、Voice Design(纯文本描述生新音色)、声音克隆、高保真克隆、流式合成
- **OpenAI 兼容**:`/v1/audio/speech`、`/v1/models`,直接用 `openai-python` SDK
- **双后端**:vanilla(官方 `voxcpm`)和 nano(`nano-vllm-voxcpm`),`.env` 一行切换
- **Voice cache**:上传一次参考音频拿 `voice_id`,后续只传 ID;nano 后端自动预编码到 GPU
- **48kHz studio quality**(VoxCPM2 自带超分)
- **批量工具链**:`batch_tts.py`(批量合成)、`freeze_voice.py`(固化音色)、`test_client.py`(端到端测试)

## 后端对比

| Backend | 引擎 | RTF (4090) | 并发 | 适用场景 |
|---|---|---|---|---|
| `vanilla` | 官方 `voxcpm` | ~0.30 | 串行 | 开发、低流量 |
| `nano` | `nano-vllm-voxcpm` | ~0.13 | 原生并发 | 生产、高吞吐 |

## 快速开始

```bash
# 克隆
git clone https://github.com/hua/openvox.git
cd openvox

# 安装(默认装到 /mnt/modelall/openvox,自动检测/安装 uv)
./install.sh                          # vanilla 后端
BACKEND=nano ./install.sh             # nano 后端(CUDA ≥12)
BACKEND=both ./install.sh             # 两个都装

# 启动
cd /mnt/modelall/openvox
./start.sh
# → http://localhost:8013/docs
```

## 合成示例

### curl

```bash
# 基础 TTS
curl -X POST http://localhost:8013/v1/tts \
  -H "Content-Type: application/json" \
  -d '{"text": "Hello world", "format": "mp3"}' \
  --output hello.mp3

# Voice Design — 纯文本描述生成新音色,无需任何参考音频
curl -X POST http://localhost:8013/v1/design \
  -H "Content-Type: application/json" \
  -d '{"text": "你好世界", "description": "young woman, gentle", "format": "mp3"}' \
  --output design.mp3
```

### OpenAI SDK

```python
from openai import OpenAI
client = OpenAI(base_url="http://localhost:8013/v1", api_key="not-needed")

client.audio.speech.create(
    model="voxcpm2",
    voice="design:young female teacher, warm",
    input="Hello from OpenVox!",
    response_format="mp3",
).stream_to_file("out.mp3")
```

### 批量合成

```bash
# 单文件
./tools/batch_tts.py prompts.json --voice default --format wav

# 整个目录
./tools/batch_tts.py prompts_dir/ --voice teacher_v1 --format wav --concurrency 4

# 带风格控制
./tools/batch_tts.py prompts_dir/ --voice teacher_v1 \
  --style "slow and clear, for children" --format wav
```

## 文档

| 文档 | 内容 |
|---|---|
| [部署指南](docs/DEPLOY.md) | 安装、启动、Nginx、升级、卸载、FAQ |
| [API 文档](docs/API.md) | 所有接口详细说明 + 请求/响应示例 |
| [工具链](docs/TOOLS.md) | batch_tts / freeze_voice / test_client 使用说明 |

## 项目结构

```
openvox/
├── pyproject.toml                # uv 依赖定义
├── install.sh                    # uv 安装脚本
├── .env.example                  # 配置模板
├── main.py                       # FastAPI 入口
├── app/
│   ├── config.py                 # pydantic-settings
│   ├── schemas.py                # Pydantic 模型
│   ├── voice_cache.py            # 文件型 voice cache
│   ├── api_native.py             # 原生路由
│   ├── api_openai.py             # OpenAI 兼容路由
│   └── engines/
│       ├── __init__.py           # factory + audio 编码
│       ├── base.py               # BaseEngine 抽象
│       ├── vanilla.py            # voxcpm 包装
│       └── nano.py               # nano-vllm-voxcpm 包装
├── tools/
│   ├── batch_tts.py              # 批量合成(单文件/目录)
│   ├── freeze_voice.py           # 固化 Voice Design → voice_id
│   └── test_client.py            # 端到端测试
└── docs/
    ├── DEPLOY.md
    ├── API.md
    └── TOOLS.md
```

## 系统要求

| 项目 | vanilla | nano |
|---|---|---|
| OS | Ubuntu 20.04+ / Debian 11+ | 同左 |
| Python | 3.10 | 3.10 |
| GPU | NVIDIA ≥6GB | NVIDIA ≥10GB |
| CUDA | ≥11.8 | ≥12.0 |
| 额外 | — | flash-attn |

## License

Apache-2.0
