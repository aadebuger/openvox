# API 文档

基础 URL: `http://localhost:8013`

Swagger UI: `http://localhost:8013/docs`

## 概览

OpenVox 提供两组路由:

| 路由组 | 前缀 | 鉴权 | 说明 |
|---|---|---|---|
| 原生 | `/v1/` | 无 | 暴露 VoxCPM2 全部能力 |
| OpenAI 兼容 | `/v1/audio/speech`, `/v1/models` | Bearer token | 给 openai-python SDK 和外部应用用 |

## 系统

### GET /health

健康检查。

**响应**:
```json
{
  "status": "ok",
  "backend": "nano",
  "model": "openbmb/VoxCPM2",
  "sample_rate": 48000,
  "voices": 3
}
```

---

## 原生路由

### POST /v1/tts

基础 TTS,无参考音色,模型自选声音。

**请求**:
```json
{
  "text": "Hello world",
  "format": "mp3",
  "cfg_value": 2.0,
  "inference_timesteps": 10
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| text | string | ✅ | 要合成的文本,支持 `(style)text` 格式 |
| format | string | — | wav / mp3 / opus / flac / pcm,默认 wav |
| cfg_value | float | — | CFG 引导强度,默认 2.0 |
| inference_timesteps | int | — | 推理步数,默认 10 |

**响应**: 音频二进制流,Content-Type 对应格式。

### POST /v1/design

Voice Design:用自然语言描述生成新音色,无需参考音频。

**请求**:
```json
{
  "text": "你好世界",
  "description": "young woman, gentle and warm voice",
  "format": "mp3"
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| text | string | ✅ | 合成内容 |
| description | string | ✅ | 音色描述(性别、年龄、语调、情绪、语速等) |
| format | string | — | 同 /v1/tts |

### POST /v1/clone

用缓存音色克隆。需先 POST /v1/voices 上传参考音频。

**请求**:
```json
{
  "text": "Hello from the cloned voice.",
  "voice_id": "teacher_v1",
  "format": "mp3"
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| voice_id | string | ✅ | 已上传的音色 ID |

支持 style 控制,在 text 里用括号前缀:
```json
{"text": "(cheerful, slightly faster)Hello!", "voice_id": "teacher_v1"}
```

### POST /v1/ultimate

高保真克隆,音色必须有 transcript。

**请求**:
```json
{
  "text": "高保真克隆测试",
  "voice_id": "teacher_v1",
  "format": "wav"
}
```

### WS /v1/stream

WebSocket 流式合成。

**Client → Server** (JSON):
```json
{
  "text": "流式合成测试",
  "voice_id": "teacher_v1",
  "ultimate": false,
  "cfg_value": 2.0
}
```

**Server → Client**:
- 音频帧: binary (PCM int16 LE @ sample_rate)
- 结束帧: text `{"type": "done", "sample_rate": 48000}`

---

## Voice 管理

### POST /v1/voices

上传参考音频,创建音色。

**请求** (multipart/form-data):

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| audio | file | ✅ | 参考音频 (wav/mp3 等) |
| voice_id | string | ✅ | 唯一标识 |
| name | string | ✅ | 显示名 |
| transcript | string | — | 音频对应文字(ultimate 必需) |

**响应**:
```json
{
  "voice_id": "teacher_v1",
  "name": "Teacher V1",
  "has_transcript": true,
  "duration_seconds": 8.5,
  "sample_rate": 48000,
  "created_at": 1744765432.0
}
```

### GET /v1/voices

列出所有缓存音色。

### GET /v1/voices/{voice_id}

查询单个音色。

### DELETE /v1/voices/{voice_id}

删除音色。

---

## OpenAI 兼容路由

### GET /v1/models

```json
{
  "object": "list",
  "data": [
    {"id": "voxcpm2", "object": "model", "owned_by": "openvox"},
    {"id": "voxcpm2-hd", "object": "model", "owned_by": "openvox"}
  ]
}
```

### POST /v1/audio/speech

兼容 [OpenAI TTS API](https://platform.openai.com/docs/api-reference/audio/createSpeech)。

**请求**:
```json
{
  "model": "voxcpm2",
  "voice": "default",
  "input": "Hello world",
  "response_format": "mp3",
  "instructions": "speak slowly"
}
```

**voice 字段编码**:

| 值 | 行为 |
|---|---|
| `default` | 普通 TTS,模型自选音色 |
| `design:<描述>` | Voice Design |
| `<voice_id>` | 缓存音色克隆 |
| `ultimate:<voice_id>` | 高保真克隆 |

**instructions 字段**: 作为 style 控制,自动转成 VoxCPM2 的 `(描述)` 语法。

**鉴权**: 需要 `Authorization: Bearer <API_KEY>`,`.env` 中 `API_KEY` 留空则关闭。

**响应**: 音频二进制流。

---

## 错误格式

```json
{"detail": "voice 'xxx' not found"}
```

HTTP 状态码: 400(参数错误) / 401(鉴权) / 404(资源不存在) / 409(冲突) / 500(服务器错误)
