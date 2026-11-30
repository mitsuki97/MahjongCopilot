#!/usr/bin/env bash
# setup_and_train.sh
# 用途：GTX 3050 (8GB) + WSL2 上，一键准备天凤牌谱 + 生成 Mortal V4 配置 + 启动训练
# 用法：把本文件复制到 WSL2 的任意位置，按「可配置区」改路径后运行：
#         bash setup_and_train.sh            # 完整流程（含训练）
#         bash setup_and_train.sh --no-train  # 只准备数据和配置，不启动训练
#
# 前置条件（先手动完成一次，见 train-mortal-guide.md 第 3 节）：
#   1. Mortal 仓库已 clone、conda 环境已建立、CUDA 版 PyTorch 已安装
#   2. libriichi 已编译并复制到 mortal/libriichi.so
#   3. WSL2 里 nvidia-smi 能看到显卡

set -euo pipefail

# ====================== 可配置区（按需修改） ======================
MORTAL_ROOT="$HOME/Mortal"          # Mortal 仓库根目录（其下有 mortal/ 子目录）
DATA_DIR="$HOME/mortalgames"        # 训练数据目录（扁平放 *.json.gz）
DOWNLOAD_DIR="$HOME/tenhou_hf"      # HuggingFace 下载暂存目录
YEARS="2023 2024"                   # 下载的年份（空格分隔）；建议至少 2 年
USE_HF_MIRROR=true                  # 国内网络建议 true（hf-mirror.com）；国外设 false
CONDA_ENV="mortal"                  # conda 环境名

# GTX 3050 8GB 推荐参数（4GB 显存见 train-mortal-guide.md 第 4 节速查表）
BATCH_SIZE=128
CONV_CHANNELS=96
NUM_BLOCKS=20
FILE_BATCH_SIZE=8
NUM_WORKERS=4
ENABLE_AMP=true
TEST_GAMES=1200
SAVE_EVERY=2000
TEST_EVERY=10000
# =================================================================

log() { printf '\n[setup] %s\n' "$*"; }
die() { echo "[ERROR] $*" >&2; exit 1; }

# ---------- 参数解析 ----------
DO_TRAIN=true
for arg in "$@"; do
  case "$arg" in
    --no-train) DO_TRAIN=false ;;
    -h|--help)
      echo "用法: bash $0 [--no-train]"
      echo "  --no-train  只准备数据和配置，不启动训练"
      exit 0 ;;
    *) die "未知参数: $arg" ;;
  esac
done

# ---------- 0. 环境检查 ----------
log "检查 GPU..."
command -v nvidia-smi >/dev/null || die "nvidia-smi 不可用：检查 WSL2 GPU 支持与 Windows NVIDIA 驱动"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

log "检查 conda 环境 '$CONDA_ENV'..."
command -v conda >/dev/null || die "未找到 conda，先安装 miniconda"
# shellcheck disable=SC1090
source "$(conda info --base)/etc/profile.d/conda.sh"
conda activate "$CONDA_ENV" || die "conda 环境 '$CONDA_ENV' 不存在：先执行 conda env create -f environment.yml"

log "检查 PyTorch CUDA..."
python - <<'PY'
import sys, torch
print('torch:', torch.__version__, '| cuda available:', torch.cuda.is_available())
if not torch.cuda.is_available():
    sys.exit('[ERROR] CUDA 不可用：确认 WSL2 里 nvidia-smi 正常，且安装的是 CUDA 版 PyTorch（不是 +cpu）')
PY

log "检查 Mortal 编译产物..."
[ -d "$MORTAL_ROOT/mortal" ] || die "找不到 $MORTAL_ROOT/mortal，检查 MORTAL_ROOT 路径"
[ -f "$MORTAL_ROOT/mortal/libriichi.so" ] || \
  die "缺少 $MORTAL_ROOT/mortal/libriichi.so：先执行 cd $MORTAL_ROOT && cargo build -p libriichi --lib --release && cp target/release/libriichi.so mortal/libriichi.so"

# ---------- 1. 下载数据 ----------
mkdir -p "$DOWNLOAD_DIR" "$DATA_DIR"
if [ "$USE_HF_MIRROR" = true ]; then
  export HF_ENDPOINT=https://hf-mirror.com
  log "使用镜像: $HF_ENDPOINT"
fi

log "下载天凤凤凰卓牌谱: $YEARS"
export MORTAL_YEARS="$YEARS" MORTAL_DL="$DOWNLOAD_DIR"
python - <<'PY'
import os
from huggingface_hub import hf_hub_download
years = os.environ['MORTAL_YEARS'].split()
dest = os.environ['MORTAL_DL']
for y in years:
    fn = f'{y}.zip'
    print(f'[download] {fn} ...', flush=True)
    p = hf_hub_download(
        repo_id='nikketryhard/tenhou-houou-mjai',
        filename=fn,
        repo_type='dataset',
        local_dir=dest,
    )
    print(f'[download] done: {p} ({os.path.getsize(p)//1048576} MB)', flush=True)
PY

# ---------- 2. 解压 + 改名 ----------
log "解压并将 .mjson 改名为 .json.gz（Mortal dataloader 需要）"
# 按年份分目录存放，方便 GRP 训练做 train/val 划分
mkdir -p "$DATA_DIR/train" "$DATA_DIR/val"
FIRST_YEAR=$(echo $YEARS | awk '{print $1}')
LAST_YEAR=$(echo $YEARS | awk '{print $NF}')
for y in $YEARS; do
  z=$(find "$DOWNLOAD_DIR" -name "${y}.zip" -print -quit)
  [ -n "$z" ] || die "找不到 $y.zip"
  ex="$DOWNLOAD_DIR/extracted/$y"
  mkdir -p "$ex"
  unzip -o -q "$z" -d "$ex"
  # 最后一年放 val（留作 holdout），其余年份放 train
  if [ "$y" = "$LAST_YEAR" ] && [ "$y" != "$FIRST_YEAR" ]; then
    dest="$DATA_DIR/val"
  else
    dest="$DATA_DIR/train"
  fi
  n=0
  while IFS= read -r -d '' f; do
    base=$(basename "$f" .mjson)
    cp "$f" "$dest/${base}.json.gz"
    n=$((n+1))
  done < <(find "$ex" -name '*.mjson' -print0)
  log "  $y: 复制了 $n 个文件 -> $dest"
done

COUNT=$(find "$DATA_DIR" -name '*.json.gz' | wc -l)
log "数据文件总数: $COUNT（train: $(find "$DATA_DIR/train" -name '*.json.gz' | wc -l), val: $(find "$DATA_DIR/val" -name '*.json.gz' | wc -l)）"
[ "$COUNT" -gt 100 ] || die "数据文件太少（$COUNT），检查解压与改名步骤"

# ---------- 3. 生成 config.toml ----------
CFG="$MORTAL_ROOT/mortal/config.toml"
if [ -f "$CFG" ]; then
  cp "$CFG" "$CFG.bak.$(date +%Y%m%d%H%M%S)"
  log "已备份原 config.toml"
fi
log "生成 $CFG（GTX 3050 8GB 配置）"
cat > "$CFG" <<EOF
# 由 setup_and_train.sh 自动生成 —— GTX 3050 8GB 配置
[control]
version = 4
online = false
state_file = '$MORTAL_ROOT/mortal/mortal.pth'
best_state_file = '$MORTAL_ROOT/mortal/best.pth'
tensorboard_dir = '$MORTAL_ROOT/tensorboard'
device = 'cuda:0'
enable_cudnn_benchmark = false
enable_amp = $ENABLE_AMP
enable_compile = false
batch_size = $BATCH_SIZE
opt_step_every = 1
save_every = $SAVE_EVERY
test_every = $TEST_EVERY
submit_every = 0

[train_play.default]
games = 400
log_dir = '$MORTAL_ROOT/train_play'
boltzmann_epsilon = 0.005
boltzmann_temp = 0.05
top_p = 1.0
repeats = 1

[test_play]
games = $TEST_GAMES
log_dir = '$MORTAL_ROOT/test_play'

[dataset]
globs = ['$DATA_DIR/train/**/*.json.gz']
file_index = '$DATA_DIR/train/file_index.pth'
file_batch_size = $FILE_BATCH_SIZE
reserve_ratio = 0.0
num_workers = $NUM_WORKERS
player_names_files = []
num_epochs = 1
enable_augmentation = false
augmented_first = false

[env]
gamma = 1
pts = [6.0, 4.0, 2.0, 0.0]

[resnet]
conv_channels = $CONV_CHANNELS
num_blocks = $NUM_BLOCKS

[cql]
min_q_weight = 5

[aux]
next_rank_weight = 0.2

[freeze_bn]
mortal = false

[optim]
eps = 1e-8
betas = [0.9, 0.999]
weight_decay = 0.1
max_grad_norm = 0

[optim.scheduler]
peak = 1e-4
final = 1e-4
warm_up_steps = 0
max_steps = 0

[baseline.train]
device = 'cuda:0'
enable_compile = false
state_file = '$MORTAL_ROOT/mortal/baseline.pth'

[baseline.test]
device = 'cuda:0'
enable_compile = false
state_file = '$MORTAL_ROOT/mortal/baseline.pth'

[online]
history_window = 50
enable_compile = false

[online.remote]
host = '127.0.0.1'
port = 5000

[online.server]
buffer_dir = '$MORTAL_ROOT/buffer'
draw_dir = '$MORTAL_ROOT/draw'
sample_reuse_rate = 0
sample_reuse_threshold = 0
capacity = 1600
force_sequential = false

[1v3]
seed_key = -1
games_per_iter = 2000
iters = 500
log_dir = '$MORTAL_ROOT/1v3'

[1v3.challenger]
device = 'cuda:0'
name = 'mortal'
state_file = '$MORTAL_ROOT/mortal/mortal.pth'
stochastic_latent = false
enable_compile = false
enable_amp = true
enable_rule_based_agari_guard = true

[1v3.champion]
device = 'cuda:0'
name = 'baseline'
state_file = '$MORTAL_ROOT/mortal/baseline.pth'
stochastic_latent = false
enable_compile = false
enable_amp = true
enable_rule_based_agari_guard = true

[1v3.akoki]
enabled = false
dir = '/path/to/akoki'
tactics = '/path/to/tactics.json'

[grp]
state_file = '$MORTAL_ROOT/mortal/grp.pth'

[grp.network]
hidden_size = 64
num_layers = 2

[grp.control]
device = 'cuda:0'
enable_cudnn_benchmark = false
tensorboard_dir = 'grp_v2/log'
batch_size = 512
save_every = 2000
val_steps = 400

[grp.dataset]
train_globs = ['$DATA_DIR/train/**/*.json.gz']
val_globs = ['$DATA_DIR/val/**/*.json.gz']
file_index = '$DATA_DIR/grp_file_index.pth'
file_batch_size = 50

[grp.optim]
lr = 1e-5
EOF

# ---------- 4. 训练 GRP（奖励计算器，必做） ----------
if [ "$DO_TRAIN" = true ]; then
  cd "$MORTAL_ROOT/mortal"
  if [ ! -f "$MORTAL_ROOT/mortal/grp.pth" ]; then
    log "训练 GRP 网络（生成 grp.pth，主训练依赖它计算 reward）"
    python train_grp.py 2>&1 | tee train_grp.log
    [ -f "$MORTAL_ROOT/mortal/grp.pth" ] || die "train_grp.py 未生成 grp.pth，检查日志"
  else
    log "grp.pth 已存在，跳过 GRP 训练（如需重训，先删除它）"
  fi

  # ---------- 5. 启动主训练 ----------
  log "启动主模型训练（日志: $MORTAL_ROOT/mortal/train.log）"
  python train.py 2>&1 | tee train.log
else
  log "准备完成。手动启动命令："
  echo "  source \"\$(conda info --base)/etc/profile.d/conda.sh\" && conda activate $CONDA_ENV"
  echo "  cd $MORTAL_ROOT/mortal"
  echo "  python train_grp.py 2>&1 | tee train_grp.log   # 必做：生成 grp.pth"
  echo "  python train.py 2>&1 | tee train.log          # 主训练"
fi
