#!/bin/bash
# 启动 TensorBoard（默认仅本机 127.0.0.1 可访问）。
# 环境变量：MORTAL_ROOT（默认 /home/administrator/Mortal/mortal）、
#           TB_LOG_DIR（默认 $MORTAL_ROOT/tensorboard）、
#           TB_HOST（默认 127.0.0.1）、TB_PORT（默认 6006）、
#           TB_LOG_FILE（默认 $HOME/tensorboard.log）。
# 用法：bash start_tensorboard.sh [--host 0.0.0.0] [--port 6006]
#       手机/局域网访问：TB_HOST=0.0.0.0 bash start_tensorboard.sh

set -e

# ---- 默认值区（换机只需改这里；环境变量 / 命令行参数优先）----
DEFAULT_MORTAL_ROOT='/home/administrator/Mortal/mortal'
DEFAULT_TB_HOST='127.0.0.1'
DEFAULT_TB_PORT='6006'

MORTAL_ROOT="${MORTAL_ROOT:-$DEFAULT_MORTAL_ROOT}"
TB_HOST="${TB_HOST:-$DEFAULT_TB_HOST}"
TB_PORT="${TB_PORT:-$DEFAULT_TB_PORT}"
TB_LOG_DIR="${TB_LOG_DIR:-$MORTAL_ROOT/tensorboard}"
TB_LOG_FILE="${TB_LOG_FILE:-$HOME/tensorboard.log}"

# 命令行参数（--host / --port）优先于环境变量
while [ $# -gt 0 ]; do
    case "$1" in
        --host)
            if [ $# -lt 2 ]; then echo "ERROR: --host needs a value" >&2; exit 2; fi
            TB_HOST="$2"; shift 2 ;;
        --host=*) TB_HOST="${1#--host=}"; shift ;;
        --port)
            if [ $# -lt 2 ]; then echo "ERROR: --port needs a value" >&2; exit 2; fi
            TB_PORT="$2"; shift 2 ;;
        --port=*) TB_PORT="${1#--port=}"; shift ;;
        -h|--help)
            echo "Usage: $0 [--host 127.0.0.1|0.0.0.0] [--port 6006]"
            echo "Env: MORTAL_ROOT, TB_LOG_DIR, TB_HOST, TB_PORT, TB_LOG_FILE"
            exit 0 ;;
        *) echo "Unknown arg: $1 (try --help)" >&2; exit 2 ;;
    esac
done

source "$HOME/miniconda3/etc/profile.d/conda.sh"
conda activate mortal
pkill -f "tensorboard --logdir" 2>/dev/null || true
sleep 1
mkdir -p "$TB_LOG_DIR"
nohup tensorboard --logdir "$TB_LOG_DIR" --host "$TB_HOST" --port "$TB_PORT" > "$TB_LOG_FILE" 2>&1 &
echo "TB_PID=$!"
sleep 4
echo "===check==="
curl -s -o /dev/null -w "HTTP %{http_code}\n" "http://127.0.0.1:$TB_PORT/"
echo "===log==="
tail -6 "$TB_LOG_FILE"
