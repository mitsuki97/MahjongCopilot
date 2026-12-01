# 在 GTX 3050 + WSL2 上训练自己的 Mortal 麻将 AI

> 目标：用公开的天凤牌谱，从零训练一个 Mortal V4（version=4, obs=1012）模型，
> 导出 `.pth` 后直接放进 MahjongCopilot 的 `models/` 目录使用。
> 本文基于 Mortal 官方源码（`Equim-chan/Mortal` main 分支）与本人实际项目配置核对写成。
> 最后更新：2026-11-30

---

## 0. 先说清楚：能不能达到 v9 那种强度？

你之前看到的 v9 / v8b / ot2 是 Akagi Discord 的**收费在线模型**，拿不到权重。
自己训练能达到的水平取决于三件事：

| 因素 | 你的条件 | 说明 |
|---|---|---|
| 数据 | ✅ 有公开数据集 | 天凤凤凰卓牌谱，250 万局以上 |
| 算力 | ⚠️ GTX 3050（4/8GB 显存） | 能训练，但比 4090 慢很多；要降低 batch/model 规模 |
| 时间 | 看你能接受多久 | 离线几小时~几天出能用的模型；追平 v9 需要数周+online self-play |

**现实目标**：先训出一个"能在雀魂给出像样建议"的模型，再逐步拉长训练。

---

## 1. 为什么训练出的模型能直接塞进 MahjongCopilot

MahjongCopilot 的加载代码（`bot/local/engine.py`）读取这些 key：

```python
state = torch.load(model_file, map_location=device)
brain = Brain(version=state['config']['control']['version'],
              conv_channels=state['config']['resnet']['conv_channels'],
              num_blocks=state['config']['resnet']['num_blocks'])
dqn = DQN(version=state['config']['control']['version'])
brain.load_state_dict(state['mortal'])
dqn.load_state_dict(state['current_dqn'])
```

Mortal 官方 `train.py` 保存 checkpoint 时正好写入：
`mortal`, `current_dqn`, `aux_net`, `optimizer`, `scheduler`, `scaler`, `steps`, `best_perf`, `config`。

**结论**：用官方管线训练 → 导出的 `.pth` 可以直接被 MahjongCopilot 加载，无需改代码。
唯一硬性要求：

- `config.control.version = 4`（obs_shape=1012，与 `libriichi` 匹配）
- `config.resnet.conv_channels` / `num_blocks` 与权重一致（自动读取，不要手改）

---

## 2. 数据集：天凤凤凰卓牌谱（已帮你找好）

### 推荐数据集（首选）

**`nikketryhard/tenhou-houou-mjai`**（HuggingFace）
- 地址：https://huggingface.co/datasets/nikketryhard/tenhou-houou-mjai
- 内容：2009–2026 年天凤凤凰卓四人半庄对局，MJAI 格式，约 12GB，250 万+局
- 来源项目（含转换工具与说明）：https://github.com/NikkeTryHard/tenhou-to-mjai
- 数据说明：全是 4P hanchan（半庄战），正好符合 Mortal V4 的输入要求。

各年份大小（按需下载，不用全下）：

| 年份 | 大小 | 局数 | 年份 | 大小 | 局数 |
|---|---|---|---|---|---|
| 2009 | 32MB | ~8k | 2018 | 760MB | ~195k |
| 2010 | 311MB | ~80k | 2019 | 751MB | ~190k |
| 2011 | 449MB | ~115k | 2020 | 958MB | ~245k |
| 2012 | 521MB | ~135k | 2021 | 820MB | ~210k |
| 2013 | 585MB | ~150k | 2022 | 1.1GB | ~280k |
| 2014 | 625MB | ~160k | 2023 | 1.2GB | ~310k |
| 2015 | 672MB | ~170k | 2024 | 1.3GB | ~335k |
| 2016 | 702MB | ~180k | 2025 | 861MB | 197,692 |
| 2017 | 743MB | ~190k | 2026 | 60MB | 13,639 (Jan) |

### 下载方式（选一）

**方式 A：HuggingFace 单年下载（推荐，按需取用）**

```bash
# 在 WSL2 里，先装 huggingface_hub
pip install huggingface_hub

# 用 Python 只下某几年（示例：2023、2024）
python - <<'PY'
from huggingface_hub import hf_hub_download
import os
os.makedirs('/data/tenhou', exist_ok=True)
for year in ['2023', '2024']:
    p = hf_hub_download(
        repo_id='nikketryhard/tenhou-houou-mjai',
        filename=f'{year}.zip',
        repo_type='dataset',
        local_dir='/data/tenhou',
    )
    print('downloaded', p)
PY
```

> 如果 HF 连不上（国内常见），用 `HF_ENDPOINT=https://hf-mirror.com` 前缀：
> `HF_ENDPOINT=https://hf-mirror.com python ...`

**方式 B：BitTorrent（仓库 README 里有 magnet 链接，主种可能不在线）**
见 https://github.com/NikkeTryHard/tenhou-to-mjai 顶部的 magnet 链接，支持选择性下载单年。

**方式 C：自己从天凤抓（不推荐新手）**
工具链见上面仓库的 README：`tenhou-scraper` → `mjlog2json` → `convlog` → gzip。
注意天凤官方规定**同时只能 1 个会话下载**，并发会被封，且原始数据禁止再分发。直接用现成数据集省事。

### 数据格式与目录准备

下载得到的是 `YYYY.zip`，解压后：

```
2024.zip
 └── 2024/
     ├── 2024010100gm-....mjson   ← 实际是 gzip 压缩的 MJAI 日志
     └── ...
```

`.mjson` 文件本质是 gzip 压缩的（每行一个 JSON 事件），但 Mortal 的 dataloader 用
`load_gz_log_files()` 读取，glob 默认匹配 `*.json.gz`。所以要**改名**：

```bash
mkdir -p /data/mortalgames
cd /data/mortalgames
# 假设已解压 /data/tenhou/2024/2024/*.mjson
for f in /data/tenhou/2024/2024/*.mjson; do
    cp "$f" "$(basename "$f" .mjson).json.gz"
done
ls | head
# 2024010100gm-....json.gz
```

把几年的数据都放进 `/data/mortalgames/`（扁平目录即可，glob 用 `/data/mortalgames/**/*.json.gz`）。

> 数据量建议：先用 1~2 年（约 20~40 万局）跑通流程；正式训练建议 4 年以上。
> 3050 显存放不下太多并发，数据量不是瓶颈，训练步数才是。

---

## 3. 环境搭建（WSL2）

### 3.1 前置

```bash
# Windows 侧启用 WSL2 + Ubuntu 22.04/24.04，并在 WSL 里确认能访问 GPU
nvidia-smi   # WSL2 里应能看到 GTX 3050（需安装 Windows NVIDIA 驱动，无需 WSL 内装驱动）
```

### 3.2 安装 miniconda 与 Rust

```bash
# miniconda（略，按官网脚本安装）
curl -sL https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh -o miniconda.sh
bash miniconda.sh -b -p $HOME/miniconda3
echo 'export PATH="$HOME/miniconda3/bin:$PATH"' >> ~/.bashrc && source ~/.bashrc

# rustup
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
source $HOME/.cargo/env
```

### 3.3 克隆并编译 Mortal

```bash
git clone https://github.com/Equim-chan/Mortal.git
cd Mortal
conda env create -f environment.yml
conda activate mortal

# 装 CUDA 版 PyTorch（去 https://pytorch.org/get-started/locally/ 按你的 CUDA 版本选）
# 例：CUDA 12.1
pip install torch --index-url https://download.pytorch.org/whl/cu121

# 编译 libriichi（Rust 麻将核心库）
cargo build -p libriichi --lib --release
cp target/release/libriichi.so mortal/libriichi.so

# 验证
cd mortal
python -c "import libriichi, torch; print('libriichi ok, torch', torch.__version__, 'cuda', torch.cuda.is_available())"
```

> 若 `torch.cuda.is_available()` 为 False：检查 WSL2 的 CUDA 支持（`nvidia-smi` 在 WSL 里能否运行），
> 以及 PyTorch 是否装成 CUDA 版（不是 `+cpu`）。

### 3.4 编译评测/辅助工具（1v3 league 用，可选）

```bash
cd $MORTAL_ROOT
cargo build -p libriichi --bins --no-default-features --release
cargo build -p exe-wrapper --release
```

---

## 4. 配置文件 `mortal/config.toml`

复制模板后按下面改（模板原文注明"都是占位值，必须自己调"）：

```bash
cd Mortal/mortal
cp config.example.toml config.toml
```

针对 **GTX 3050（假设 8GB 显存；若是 4GB 见下方注释）** 的完整配置：

```toml
[control]
version = 4                       # 必须 4！否则 obs_shape 对不上你的项目
online = false                    # 第一阶段：离线训练

state_file = '/home/administrator/Mortal/mortal/mortal.pth'        # 断点续训
best_state_file = '/home/administrator/Mortal/mortal/best.pth'     # 最优权重（评测决定）
tensorboard_dir = '/home/administrator/Mortal/tensorboard'

device = 'cuda:0'
enable_cudnn_benchmark = false
enable_amp = true                 # 3050 开 AMP 省显存、提速（若不稳定改 false）
enable_compile = false            # torch.compile 在 3050 上收益有限，先关

batch_size = 128                  # 3050-8G 用 128；4G 改 64；显存够可试 256
opt_step_every = 1

save_every = 2000                 # 每 2000 步存档+记录（方便观察）
test_every = 10000                # 每 1 万步评测一次
submit_every = 0

[train_play.default]
games = 400                       # offline 阶段不用，占位
log_dir = '/home/administrator/Mortal/train_play'
boltzmann_epsilon = 0.005
boltzmann_temp = 0.05
top_p = 1.0
repeats = 1

[test_play]
games = 1200                      # 评测局数；显存/时间紧可降到 400
log_dir = '/home/administrator/Mortal/test_play'

[dataset]
globs = ['/data/mortalgames/**/*.json.gz']   # 第 2 步准备好的牌谱
file_index = '/data/mortalgames/file_index.pth'  # 首次运行自动建立
file_batch_size = 8               # 3050 用小一点，默认 15 可能吃紧
reserve_ratio = 0.0
num_workers = 4                   # CPU 核数够可加到 8
player_names_files = []
num_epochs = 1                    # 离线只跑 1 个 epoch（官方默认）
enable_augmentation = false
augmented_first = false

[env]
gamma = 1
pts = [6.0, 4.0, 2.0, 0.0]        # 顺位分奖励，官方默认

[resnet]
conv_channels = 96                # 官方示例 192；3050-8G 建议 64~96
num_blocks = 20                   # 官方示例 40；3050 建议 12~20

[cql]
min_q_weight = 5                  # CQL 正则，防离线 Q 值虚高；官方默认 5

[aux]
next_rank_weight = 0.2            # 名次预测辅助损失权重

[freeze_bn]
mortal = false                    # online 阶段改 true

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

# ---- 以下为 online 阶段（第二阶段）用，可先不管 ----
[baseline.train]
device = 'cuda:0'
enable_compile = false
state_file = '/home/administrator/Mortal/mortal/baseline.pth'

[baseline.test]
device = 'cuda:0'
enable_compile = false
state_file = '/home/administrator/Mortal/mortal/baseline.pth'

[online]
history_window = 50
enable_compile = false

[online.remote]
host = '127.0.0.1'
port = 5000

[online.server]
buffer_dir = '/home/administrator/Mortal/buffer'
draw_dir = '/home/administrator/Mortal/draw'
sample_reuse_rate = 0
sample_reuse_threshold = 0
capacity = 1600
force_sequential = false

[1v3]
seed_key = -1
games_per_iter = 2000
iters = 500
log_dir = '/home/administrator/Mortal/1v3'

[1v3.challenger]
device = 'cuda:0'
name = 'mortal'
state_file = '/home/administrator/Mortal/mortal/mortal.pth'
stochastic_latent = false
enable_compile = false
enable_amp = true
enable_rule_based_agari_guard = true

[1v3.champion]
device = 'cuda:0'
name = 'baseline'
state_file = '/home/administrator/Mortal/mortal/baseline.pth'
stochastic_latent = false
enable_compile = false
enable_amp = true
enable_rule_based_agari_guard = true

[1v3.akoki]
enabled = false
dir = '/path/to/akoki'
tactics = '/path/to/tactics.json'

[grp]
state_file = '/home/administrator/Mortal/mortal/grp.pth'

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
train_globs = ['/data/mortalgames/2019/**/*.json.gz']
val_globs = ['/data/mortalgames/2020/**/*.json.gz']
file_index = '/data/mortalgames/grp_file_index.pth'
file_batch_size = 50

[grp.optim]
lr = 1e-5
```

### 参数调整速查（按显存）

| 显存 | batch_size | conv_channels | num_blocks | file_batch_size | enable_amp |
|---|---|---|---|---|---|
| 4GB | 64 | 64 | 12 | 4 | true |
| 8GB | 128 | 96 | 20 | 8 | true |
| 12GB+ | 256~512 | 192 | 40 | 15 | true |

> 显存不够的典型报错：`CUDA out of memory`。按顺序降 `batch_size` → `conv_channels` → `num_blocks`。
> 注意：改了 `conv_channels/num_blocks` 后，重新训练即可，配置会随 checkpoint 一起保存，加载时自动匹配。

---

## 5. 第 0 步（必做）：先训练 GRP —— 奖励计算器

**这是最容易漏的一步。** `dataloader.py` 在构建数据迭代器时会加载：

```python
grp_state = torch.load(config['grp']['state_file'])
self.reward_calc = RewardCalculator(GRP(...), self.pts)
```

没有 `grp.pth`，`train.py` 一启动就 `FileNotFoundError`。GRP 是一个 GRU 网络，作用是
"看整局特征 → 预测各玩家的最终名次概率"，主模型每一步的 reward 由它算出来。

```bash
cd Mortal/mortal
python train_grp.py 2>&1 | tee train_grp.log
```

产出 `config['grp']['state_file']` 指定的 `grp.pth`（默认已配好路径）。
建议训练/验证集按年份分开（脚本 `setup_and_train.sh` 已自动这么配：第一年 train、最后一年 val）。
看到 `val_acc` 稳定在 0.3~0.5 以上就够用了（4 分类，随机是 0.25）。

> 补充：GRP 训练用的是 `train_grp.py`，读的是 `[grp]` 配置段；
> 它和主模型 `[control]` 段互不影响，训练完不用再动。

## 5.1 开始训练主模型

```bash
cd Mortal/mortal
python train.py 2>&1 | tee train.log
```

你会在日志里看到：

```
version: 4
obs shape: (1012, 34)
mortal params: ...
device: cuda:0 (NVIDIA GeForce GTX 3050)
```

`train.py` 内部实际做的事（已核对源码）：

- 网络：`Brain`（ResNet 编码器）+ `DQN` + `AuxNet`（预测下局名次）
- 目标 Q = `γ^剩余步数 × 该局顺位分`（蒙特卡洛回报）
- 损失 = DQN 的 MSE + CQL 正则 + 名次预测交叉熵 × 0.2
- 每 `save_every` 步存一次 `mortal.pth`（含全部状态，可续训）
- 每 `test_every` 步用 `TestPlayer` 打 `games/4` 场实测，记录 `avg_rank`/`avg_pt`，
  若变好则更新 `best_state_file`

### 观察训练

```bash
tensorboard --logdir /home/administrator/Mortal/tensorboard --host 0.0.0.0
# 关注：loss/dqn_loss、loss/cql_loss、test_play/avg_pt、test_play/avg_ranking
```

`avg_pt` 从负值往 0 靠近、`avg_rank` 从 4 往 2.x 下降，说明在学。

### 何时停

- 至少跑到 `test_play/avg_pt` 连续几次评测不再上升（平台期）。
- 3050 上大概需要几天到一两周（取决于你用的数据量与 batch 大小）。
- 想要更强 → 进入第二阶段 online 自我对弈（见下）。

---

## 6. 第二阶段：Online Self-Play（可选，追求更高强度）

离线训练模仿"人类怎么打"，上限受牌谱质量限制。Mortal 真正的强来自 online 阶段自我对弈：

1. 把离线最优权重复制为 baseline：
   ```bash
   cp mortal/best.pth mortal/baseline.pth
   ```
2. 改 `config.toml`：
   ```toml
   [control]
   online = true
   [freeze_bn]
   mortal = true
   ```
3. 直接 `python train.py`。官方 `main()` 会用子进程 + 参数服务器跑：
   - `train` 进程训练 challenger
   - worker 进程用 challenger vs champion（baseline）对打，产生新数据
   - `[1v3]` 配置负责周期性评测，赢了就把 challenger 升为 champion

> 注意：官方 `train.py` 注释里提到 online 模式有已知 bug（训练到某处进程会卡住），
> 所以主进程用 `Popen` 拉子进程；遇到卡住就手动重启，会从 `mortal.pth` 续训。
> 3050 上 online 阶段会很慢，建议先离线跑扎实再考虑。

---

## 7. 装回 MahjongCopilot

训练完成后：

```bash
# 在 WSL2 里
cp /home/administrator/Mortal/mortal/best.pth /mnt/e/Code/MahjongCopilot/models/my_mortal.pth
```

在 Windows 侧编辑 `settings.json`：

```json
{
  "model_type": "Local",
  "model_file": "my_mortal.pth"
}
```

启动 MahjongCopilot，日志里应出现：

```
Created bot: Local Mortal Bot. Supported Modes: [GameMode.MJ4P]
```

### 加载失败自查

| 报错 | 原因 | 修复 |
|---|---|---|
| `size mismatch for encoder.net.0.weight: [32, 775, 3] vs [32, 1012, 3]` | 模型 obs 不是 1012（version 不是 4） | 确认 `config.control.version=4` 重新训练 |
| `KeyError: 'config'` / `'resnet'` | checkpoint 不是 Mortal 官方格式 | 用官方 `train.py` 训练，勿手改权重 |
| `KeyError: 'current_dqn'` | 同上 | 同上 |
| `RuntimeError` 显存不足 | 推理时 batch 过大 | MahjongCopilot 推理 batch=1，一般不会；若发生关掉其他占显存程序 |

### 验证脚本（可选，WSL 里跑）

```python
# verify_ckpt.py —— 检查 checkpoint 能否被 MahjongCopilot 加载
import torch
p = '/mnt/e/Code/MahjongCopilot/models/my_mortal.pth'
s = torch.load(p, map_location='cpu')
print('keys:', sorted(s.keys()))
print('version:', s['config']['control']['version'])
print('resnet:', s['config']['resnet'])
print('mortal tensors:', len(s['mortal']))
print('dqn tensors:', len(s['current_dqn']))
assert s['config']['control']['version'] == 4
print('OK: 可直接放入 MahjongCopilot')
```

---

## 8. 评测：复刻你看到的 league

Mortal 自带 `one_vs_three.py`（`mortal/one_vs_three.py`），让一个模型对三个 baseline，
输出平均顺位和 PT——和你贴的那份 artifact 评测是同一类做法。

```bash
cd Mortal/mortal
python one_vs_three.py --state-file best.pth --opponent-state-file baseline.pth
```

（具体参数看脚本帮助；你需要先准备好 baseline 权重。）

若要正式比强度，建议：
- 固定一批没用过的牌山（hold-out）
- 每组牌让各模型轮流坐四个位置，抵消牌运
- 统计平均 PT 与标准误（SE），和你那份报告的口径一致

---

## 9. 数据与法律注意事项

- 天凤牌谱版权归 C-EGG 所有；HuggingFace 数据集是第三方整理、仅供研究归档。
- 天凤官方规定抓取时**同时只能 1 个会话**，并发会封号；用现成数据集无此问题。
- 用 Mortal 在雀魂自动打牌可能违反游戏服务条款，请自行评估风险。
- `torch.load` 用 pickle，**只加载可信来源的 `.pth`**——训练时也要注意别下到假模型
  （你项目里 `_INVALID_*.bak` 就是第三方卖家的 5MB 假模型，obs=775）。

---

## 10. 参考链接

- Mortal 官方仓库：https://github.com/Equim-chan/Mortal
- Mortal 文档：https://mortal.ekyu.moe/
- Mortal Build 文档：https://mortal.ekyu.moe/user/build.html
- 训练配置模板：https://github.com/Equim-chan/Mortal/blob/main/mortal/config.example.toml
- 训练主程序：https://github.com/Equim-chan/Mortal/blob/main/mortal/train.py
- 数据集（HF）：https://huggingface.co/datasets/nikketryhard/tenhou-houou-mjai
- 数据集工具与说明：https://github.com/NikkeTryHard/tenhou-to-mjai
- MJAI 协议：https://mjai.app
- 你的项目加载逻辑：`E:\Code\MahjongCopilot\bot\local\engine.py`
- 项目部署备忘：`E:\Code\MahjongCopilot\agent.md`

---

## 11. 你的下一步清单

- [ ] 确认 GTX 3050 显存是 4GB 还是 8GB（`nvidia-smi`）→ 选对应配置档
- [ ] WSL2 里 `nvidia-smi` 能看到显卡、`torch.cuda.is_available() == True`
- [ ] 下载 1~2 年牌谱（建议 2023+2024），解压、改名为 `.json.gz`
- [ ] 按上面模板写好 `config.toml`（路径改成你自己的）
- [ ] **先跑 `python train_grp.py` 生成 `grp.pth`**（必做，否则主训练报 FileNotFoundError）
- [ ] 再跑 `python train.py`，确认日志出现 obs shape (1012, 34)
- [ ] 观察 tensorboard，跑到 avg_pt 平台期
- [ ] 用验证脚本检查 checkpoint → 复制到 MahjongCopilot → 启动验证
