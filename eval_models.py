"""1v3 评测：新模型(my_mortal/best.pth) vs 旧模型(mortal_official/baseline.pth)

在 WSL 的 conda mortal 环境里运行：
    cd "$MORTAL_ROOT"
    python "$MAHJONG_COPILOT_ROOT/eval_models.py" 300 > eval_out.txt 2>&1

路径优先级：命令行参数 > 环境变量 > 由脚本位置/家目录推导的路径 > DEFAULT_* 常量。
环境变量：MORTAL_ROOT、MORTAL_OLD_MODEL、MORTAL_NEW_MODEL、EVAL_LOG_DIR、EVAL_N_SEEDS。
常用参数：--mortal-root、--model（新模型）、--old-model、--log-dir、--seeds。

每个 seed 让 challenger 轮流坐 0/1/2/3 位打 4 场（同一副牌山 = 配对设计）。
批量跑 + 导出逐局日志，然后由 parse_eval.py 解析逐局名次做配对统计。
等强基准：avg_pt = 0（pt=[90,45,0,-135] 约定），avg_rank = 2.5。
"""
import argparse
import os
import sys

# ---- DEFAULT_* 常量区（换机只需改这里；环境变量 / 命令行参数优先）----
DEFAULT_MORTAL_ROOT = '/home/administrator/Mortal/mortal'
DEFAULT_MAHJONG_COPILOT_ROOT = '/mnt/e/Code/MahjongCopilot'
DEFAULT_OLD_MODEL = os.path.join(DEFAULT_MORTAL_ROOT, 'baseline.pth')  # = mortal_official.pth（参考值）
DEFAULT_NEW_MODEL = os.path.join(DEFAULT_MORTAL_ROOT, 'best.pth')      # = my_mortal.pth（参考值）
DEFAULT_LOG_DIR = os.path.join(DEFAULT_MORTAL_ROOT, 'eval_log')        # 参考值
DEFAULT_N_SEEDS = 300
DEFAULT_BATCH = 25                            # 每批 seed 数（arena 批量并行）
DEFAULT_SEED_KEY = 20261130                   # 固定 key，保证可复现
DEFAULT_SEED_START = 20000                    # 避开训练时 10000 起始的牌山

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _env(*names, default=None):
    """返回第一个非空环境变量，否则返回 default。"""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def pick_path(explicit, env_names, default, *candidates):
    """优先级：命令行参数 > 环境变量 > 存在的推导路径 > DEFAULT_* 常量。"""
    if explicit:
        return os.path.expanduser(explicit)
    value = _env(*env_names)
    if value:
        return os.path.expanduser(value)
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return os.path.abspath(candidate)
    return default


def build_parser():
    p = argparse.ArgumentParser(
        description='1v3 评测：新模型(challenger) vs 旧模型(champion)，Mortal WSL 环境')
    p.add_argument('n_seeds_pos', nargs='?', type=int,
                   help='seed 数（兼容旧用法 `eval_models.py 300`）')
    p.add_argument('--seeds', '--n-seeds', dest='n_seeds', type=int, default=None,
                   help=f'seed 数（默认 {DEFAULT_N_SEEDS}；env EVAL_N_SEEDS）')
    p.add_argument('--mortal-root', default=None,
                   help=f'Mortal 源码/权重目录（env MORTAL_ROOT，默认 {DEFAULT_MORTAL_ROOT}）')
    p.add_argument('--model', '--challenger', dest='new_model', default=None,
                   help='新模型权重 .pth（env MORTAL_NEW_MODEL，默认 <mortal-root>/best.pth）')
    p.add_argument('--old-model', '--champion', dest='old_model', default=None,
                   help='旧模型权重 .pth（env MORTAL_OLD_MODEL，默认 <mortal-root>/baseline.pth）')
    p.add_argument('--log-dir', default=None,
                   help='逐局评测日志目录（env EVAL_LOG_DIR，默认 <mortal-root>/eval_log）')
    p.add_argument('--batch', type=int, default=DEFAULT_BATCH,
                   help=f'每批 seed 数（默认 {DEFAULT_BATCH}）')
    p.add_argument('--seed-key', type=int, default=DEFAULT_SEED_KEY,
                   help=f'固定随机 key（默认 {DEFAULT_SEED_KEY}）')
    p.add_argument('--seed-start', type=int, default=DEFAULT_SEED_START,
                   help=f'起始牌山 seed（默认 {DEFAULT_SEED_START}）')
    return p


def resolve_config(args):
    home_mortal = os.path.join(os.path.expanduser('~'), 'Mortal', 'mortal')
    mortal_root = pick_path(args.mortal_root, ('MORTAL_ROOT',),
                            DEFAULT_MORTAL_ROOT, home_mortal)
    old_model = pick_path(args.old_model, ('MORTAL_OLD_MODEL',),
                          os.path.join(mortal_root, 'baseline.pth'))
    new_model = pick_path(args.new_model, ('MORTAL_NEW_MODEL',),
                          os.path.join(mortal_root, 'best.pth'))
    log_dir = pick_path(args.log_dir, ('EVAL_LOG_DIR',),
                        os.path.join(mortal_root, 'eval_log'))
    n_seeds = (args.n_seeds if args.n_seeds is not None else args.n_seeds_pos
               if args.n_seeds_pos is not None else
               int(_env('EVAL_N_SEEDS', default=DEFAULT_N_SEEDS)))
    return {
        'mortal_root': mortal_root, 'old_model': old_model, 'new_model': new_model,
        'log_dir': log_dir, 'n_seeds': n_seeds, 'batch': args.batch,
        'seed_key': args.seed_key, 'seed_start': args.seed_start,
    }


def main():
    args = build_parser().parse_args()
    cfg = resolve_config(args)
    n_seeds = cfg['n_seeds']
    batch = cfg['batch']
    seed_key = cfg['seed_key']
    seed_start = cfg['seed_start']
    old_pth = cfg['old_model']
    new_pth = cfg['new_model']
    log_dir = cfg['log_dir']

    # WSL 专属依赖：延迟导入，保证 Windows 上 `--help` 可正常解析参数。
    # 导入顺序与原脚本一致（prelude 必须在 torch / model 之前）。
    import shutil
    sys.path.insert(0, cfg['mortal_root'])
    import prelude  # noqa: F401
    import numpy as np
    import torch
    from model import Brain, DQN
    from engine import MortalEngine
    from libriichi.arena import OneVsThree

    def load_engine(state_file, name):
        state = torch.load(state_file, weights_only=True, map_location='cpu')
        config = state['config']
        version = config['control'].get('version', 1)
        brain = Brain(version=version,
                      conv_channels=config['resnet']['conv_channels'],
                      num_blocks=config['resnet']['num_blocks']).eval()
        dqn = DQN(version=version).eval()
        brain.load_state_dict(state['mortal'])
        dqn.load_state_dict(state['current_dqn'])
        return MortalEngine(brain, dqn, is_oracle=False, version=version,
                            device=torch.device('cuda:0'), enable_amp=True,
                            enable_rule_based_agari_guard=True, name=name)

    print(f'old(champion) = {old_pth}', flush=True)
    print(f'new(challenger) = {new_pth}', flush=True)
    print(f'seeds = {n_seeds}, games = {n_seeds * 4}, seed_key = {seed_key}', flush=True)
    champ = load_engine(old_pth, 'old')
    chal = load_engine(new_pth, 'new')
    shutil.rmtree(log_dir, ignore_errors=True)
    env = OneVsThree(disable_progress_bar=True, log_dir=log_dir)

    from collections import Counter
    total = Counter()
    for start in range(0, n_seeds, batch):
        count = min(batch, n_seeds - start)
        r = env.py_vs_py(challenger=chal, champion=champ,
                         seed_start=(seed_start + start, seed_key),
                         seed_count=count)
        total.update({k + 1: int(v) for k, v in enumerate(r)})
        print(f'  seeds {start}-{start+count-1}: ranks={list(r)} '
              f'cumulative={dict(sorted(total.items()))}', flush=True)

    n = sum(total.values())
    r = np.array([total[k] for k in (1, 2, 3, 4)], dtype=float)
    print(f'FINAL ranks={r.astype(int).tolist()} games={n}', flush=True)
    print(f'FINAL avg_rank={r @ np.arange(1,5)/n:.4f} '
          f'avg_pt={r @ np.array([90,45,0,-135])/n:.3f}', flush=True)
    print('DONE', flush=True)


if __name__ == '__main__':
    main()
