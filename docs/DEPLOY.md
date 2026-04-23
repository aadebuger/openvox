# 部署指南

## 环境要求

| 项目 | vanilla 后端 | nano 后端 |
|---|---|---|
| OS | Ubuntu 20.04+ / Debian 11+ | 同左 |
| Python | 3.10 | 3.10 |
| GPU | NVIDIA ≥6GB VRAM | NVIDIA ≥10GB VRAM |
| CUDA | ≥11.8 | ≥12.0 |
| 磁盘 | ≥10GB | ≥10GB |
| 额外 | — | flash-attn |

## 安装

### 1. 获取代码

```bash
git clone https://github.com/hua/openvox.git
cd openvox
```

### 2. 安装

```bash
# vanilla 后端(最稳,推荐先跑通)
./install.sh

# nano 后端(高吞吐,CUDA ≥12)
BACKEND=nano ./install.sh

# 两个都装(.env 随时切)
BACKEND=both ./install.sh
```

install.sh 会自动完成:检测/安装 uv → 创建 .venv → 装依赖 → 下载模型(~4GB) → 生成 start.sh 和 .env。

### 3. 可选参数

```bash
# 自定义安装路径(默认 /mnt/modelall/openvox)
INSTALL_DIR=/opt/openvox ./install.sh

# 国内 HF 镜像
HF_MIRROR=https://hf-mirror.com ./install.sh

# 跳过系统依赖(apt 被占用时)
SKIP_SYSTEM_DEPS=1 ./install.sh

# 跳过模型下载(模型已手动放好)
SKIP_MODEL=1 ./install.sh
```

### 4. Nano 后端 flash-attn 问题

flash-attn 编译期需要 torch,用 `--no-build-isolation`:

```bash
source .venv/bin/activate
uv pip install flash-attn --no-build-isolation
```

编译慢(20-40 分钟),推荐用 prebuilt wheel:

```bash
# 先看版本组合
python -c "import torch, sys; print(f'py{sys.version_info.major}.{sys.version_info.minor} torch{torch.__version__} cuda{torch.version.cuda}')"

# 去 https://github.com/Dao-AILab/flash-attention/releases 下匹配 wheel
uv pip install https://github.com/Dao-AILab/flash-attention/releases/download/v2.7.4.post1/flash_attn-2.7.4.post1+cuXXtorchY.Y-cp310-cp310-linux_x86_64.whl
```

### 5. torch 版本建议

推荐 torch 2.5.x + cu121(flash-attn / voxcpm / nano-vllm-voxcpm 全兼容):

```bash
source .venv/bin/activate
uv pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
```

CUDA 12+ 的 driver 向下兼容 cu121 runtime,不影响 GPU 使用。

## 启动

```bash
cd /mnt/modelall/openvox

# 前台
./start.sh

# tmux 后台
tmux new -s openvox -d './start.sh'
tmux attach -t openvox          # 看日志,Ctrl+B D 脱离

# nohup 后台
nohup ./start.sh > openvox.log 2>&1 &
```

## 健康检查

```bash
curl http://localhost:8013/health
```

期望:
```json
{"status": "ok", "backend": "nano", "model": "openbmb/VoxCPM2", "sample_rate": 48000, "voices": 0}
```

Swagger UI: `http://<ip>:8013/docs`

## 切换后端

```bash
sed -i 's/^ENGINE_BACKEND=.*/ENGINE_BACKEND=nano/' .env
# 重启服务
```

voice cache 跨后端共享(磁盘存 wav,nano 后端启动时自动预编码到 GPU)。

## 停止/重启

```bash
# tmux
tmux kill-session -t openvox
tmux new -s openvox -d './start.sh'

# nohup
kill $(pgrep -f "uvicorn main:app")
nohup ./start.sh > openvox.log 2>&1 &
```

## 配置(.env)

从 `.env.example` 生成,所有选项:

| 变量 | 默认 | 说明 |
|---|---|---|
| HOST | 0.0.0.0 | 监听地址 |
| PORT | 8013 | 端口 |
| ENGINE_BACKEND | vanilla | vanilla / nano |
| MODEL_DIR | models/VoxCPM2 | 模型本地路径 |
| DEFAULT_CFG | 2.0 | 推理 CFG 值 |
| DEFAULT_TIMESTEPS | 10 | 推理步数 |
| NANO_DEVICES | [0] | GPU 列表,如 [0,1] |
| NANO_MAX_NUM_SEQS | 16 | nano 最大并发 |
| API_KEY | (空) | 留空关闭鉴权 |

> **重要**: `.env` 中字符串字段不能有行尾注释。`API_KEY=  # comment` 会导致 `# comment` 被当成 token 值。注释请放在上一行。

## 磁盘占用

模型和 HF 缓存全部锁在安装目录内,不会污染主盘 `~/.cache`:

```
/mnt/modelall/openvox/
├── models/VoxCPM2/        # ~4GB
├── .hf-cache/             # HF 临时缓存,跑完可删
├── .venv/                 # ~3GB
├── voices/                # 用户上传的参考音色
└── outputs/
```

```bash
# 模型下完后可安全删除
rm -rf /mnt/modelall/openvox/.hf-cache
```

## 反向代理(Nginx)

```nginx
server {
    listen 443 ssl;
    server_name tts.your-domain.com;

    location /v1/stream {
        proxy_pass http://127.0.0.1:8013;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 300s;
    }

    location / {
        proxy_pass http://127.0.0.1:8013;
        proxy_set_header Host $host;
        client_max_body_size 50M;
        proxy_read_timeout 120s;
    }
}
```

## 升级

```bash
cd /mnt/modelall/openvox
# 拉最新代码
git pull
# 更新依赖
source .venv/bin/activate
uv pip install -e .
# 重启
```

`.env`、`voices/`、`models/` 不受影响。

## 卸载

```bash
rm -rf /mnt/modelall/openvox
rm -rf ~/.cache/huggingface/hub/models--openbmb--VoxCPM2
```

## 常见问题

| 现象 | 处理 |
|---|---|
| `python3.10: command not found` | `sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt install python3.10 python3.10-venv` |
| flash-attn 编译失败 | 用 prebuilt wheel,见上文 |
| nano 报 Missing parameters | 模型需 safetensors 格式,`openbmb/VoxCPM2` 默认就是 |
| `API_KEY` 鉴权意外启用 | 检查 `.env`,确保 `API_KEY=` 后没有行尾注释 |
| 端口被占 | `sudo lsof -i:8013` 或改 `.env` 里 `PORT` |
| OOM | `.env` 里降 `NANO_GPU_MEM_UTIL=0.85`、`NANO_MAX_NUM_SEQS=8` |
| 输出有杂音 | 提高 `DEFAULT_TIMESTEPS=15` 或 `20` |
