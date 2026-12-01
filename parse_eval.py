"""解析 eval_log 逐局日志，输出配对统计报告。

运行（WSL conda mortal）：
    python "$MAHJONG_COPILOT_ROOT/parse_eval.py" --log-dir "$MORTAL_ROOT/eval_log" \
        > "$MORTAL_ROOT/eval_report.txt" 2>&1

路径优先级：命令行参数 > 环境变量 > 由脚本位置推导 > DEFAULT_* 常量。
环境变量：EVAL_LOG_DIR、MAHJONG_COPILOT_ROOT。常用参数：--log-dir、--out、--json。

日志文件名 {seed}_{key}_{split}.json.gz，split=a/b/c/d 对应 challenger 坐 0/1/2/3 位。
每局从 hora/ryukyoku 的 deltas 累加得到最终分数，按 Mortal 规则(分数降序、同分玩家号升序)定名次。
pt = [90, 45, 0, -135]；等强基准 avg_pt = 0, avg_rank = 2.5。
配对单位 = seed（4 局，challenger 轮坐四席），比较 challenger_pt 与同局三个旧模型 pt 均值。
"""
import argparse
import gzip
import json
import glob
import os
from collections import defaultdict
import numpy as np
import math

# ---- DEFAULT_* 常量区（换机只需改这里；环境变量 / 命令行参数优先）----
DEFAULT_MORTAL_ROOT = '/home/administrator/Mortal/mortal'
DEFAULT_MAHJONG_COPILOT_ROOT = '/mnt/e/Code/MahjongCopilot'
DEFAULT_LOG_DIR = os.path.join(DEFAULT_MORTAL_ROOT, 'eval_log')
DEFAULT_OUT_MD = os.path.join(DEFAULT_MAHJONG_COPILOT_ROOT, 'model_comparison_report.md')
DEFAULT_OUT_JSON = os.path.join(DEFAULT_MAHJONG_COPILOT_ROOT, 'model_comparison_report.json')

PT = np.array([90, 45, 0, -135], dtype=float)
SPLIT_SEAT = {'a': 0, 'b': 1, 'c': 2, 'd': 3}
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _env(*names, default=None):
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
        description='解析 eval_log 逐局日志，输出配对统计报告（Markdown + JSON）')
    p.add_argument('--log-dir', default=None,
                   help='评测日志目录（env EVAL_LOG_DIR，默认 <mortal-root>/eval_log）')
    p.add_argument('--out', default=None,
                   help='Markdown 报告输出路径（默认脚本同目录 model_comparison_report.md）')
    p.add_argument('--json', dest='out_json', default=None,
                   help='JSON 结果输出路径（默认脚本同目录 model_comparison_report.json）')
    return p


def final_scores(lines):
    scores = np.full(4, 25000, dtype=np.int64)
    for e in lines:
        t = e.get('type')
        if t in ('hora', 'ryukyoku') and 'deltas' in e:
            scores += np.asarray(e['deltas'], dtype=np.int64)
    return scores


def ranks_of(scores):
    # Mortal: sort_by_key(-scores) 稳定排序，同分按 player id 升序
    order = sorted(range(4), key=lambda i: (-scores[i], i))
    r = np.empty(4, dtype=int)
    for rank, p in enumerate(order):
        r[p] = rank + 1
    return r


def make_verdict_text(verdict, delta_mean, lo, hi, sd, need5_games):
    """根据实际统计结果动态生成结论说明（不再写死"弱于/约 10pt/略弱"）。"""
    examples = (
        f'本评测 95%CI {"整体高于" if lo > 0 else "整体低于" if hi < 0 else "跨越"} 0，'
        f'{"可判定新模型占优" if lo > 0 else "可判定新模型劣于旧模型" if hi < 0 else "尚不能判定强弱"}；'
    )
    strength = (
        f'差距约 {abs(delta_mean):.1f}pt，属'
        f'{"碾压级" if abs(delta_mean) >= 25 else "明显" if abs(delta_mean) >= 10 else "轻微"}'
        f'{"优势" if delta_mean > 0 else "劣势"}。'
        if verdict != '差异不显著（95%CI 含 0）'
        else f'点估计 {delta_mean:.1f}pt（方向{"偏强" if delta_mean > 0 else "偏弱" if delta_mean < 0 else "中性"}），'
             '但统计证据不足。'
    )
    return (f'> 说明：pt 约定为 [90, 45, 0, -135]，方差较大；single-game Δpt 的 sd={sd:.1f}，因此\n'
            f'> 需数百场才能分辨几个 pt 的差。{examples}{strength}\n'
            f'> 若想检出更小的 5pt 差，需约 {need5_games:.0f} 场。')


def main():
    args = build_parser().parse_args()
    home_mortal = os.path.join(os.path.expanduser('~'), 'Mortal', 'mortal')
    log_dir = pick_path(args.log_dir, ('EVAL_LOG_DIR',), DEFAULT_LOG_DIR, home_mortal)
    out_md = pick_path(args.out, None,
                       os.path.join(SCRIPT_DIR, 'model_comparison_report.md'))
    out_json = pick_path(args.out_json, None,
                         os.path.join(SCRIPT_DIR, 'model_comparison_report.json'))

    rows = []
    for path in sorted(glob.glob(os.path.join(log_dir, '*.json.gz'))):
        base = os.path.basename(path).replace('.json.gz', '')
        seed_s, key_s, split = base.split('_')
        if split not in SPLIT_SEAT:
            continue
        lines = [json.loads(l) for l in gzip.open(path, 'rt', encoding='utf-8')]
        scores = final_scores(lines)
        ranks = ranks_of(scores)
        seat = SPLIT_SEAT[split]
        pts = PT[ranks - 1]
        ch_pt = pts[seat]
        opp_pt = float(np.mean(np.delete(pts, seat)))
        rows.append({
            'seed': int(seed_s), 'split': split, 'seat': seat,
            'chal_rank': int(ranks[seat]),
            'chal_pt': float(ch_pt), 'opp_pt': opp_pt,
            'delta': float(ch_pt - opp_pt),
            'beaten': int(np.sum(ranks[seat] < np.delete(ranks, seat))),  # 赢过几个旧模型
        })

    print(f'parsed games = {len(rows)}')
    assert len(rows) % 4 == 0, 'games should be multiple of 4 (one seed = 4 games)'
    ranks_arr = np.array([r['chal_rank'] for r in rows], dtype=float)
    pts_arr = np.array([r['chal_pt'] for r in rows], dtype=float)
    delta_game = np.array([r['delta'] for r in rows], dtype=float)
    beaten = np.array([r['beaten'] for r in rows], dtype=float)

    print(f'avg_rank = {ranks_arr.mean():.4f} (equal-strength 2.5)')
    print(f'avg_pt   = {pts_arr.mean():.3f} (equal-strength 0)')
    print(f'rank1 rate = {(ranks_arr == 1).mean():.4f}  rank4 rate = {(ranks_arr == 4).mean():.4f}')
    print(f'win-rate vs one old model (mean beaten/3) = {beaten.mean()/3:.4f} (equal 0.5)')

    # ---- 按 seed 配对 ----
    by_seed = defaultdict(list)
    for r in rows:
        by_seed[r['seed']].append(r)
    seeds = sorted(by_seed)
    seed_delta = np.array([np.mean([r['delta'] for r in by_seed[s]]) for s in seeds])
    seed_pt = np.array([np.mean([r['chal_pt'] for r in by_seed[s]]) for s in seeds])
    seed_rank = np.array([np.mean([r['chal_rank'] for r in by_seed[s]]) for s in seeds])
    n = len(seeds)
    print(f'\npaired seeds = {n}')
    print(f'per-seed delta_pt: mean={seed_delta.mean():.3f} sd={seed_delta.std(ddof=1):.3f} '
          f'SE={seed_delta.std(ddof=1)/np.sqrt(n):.3f}')

    # bootstrap 95% CI（按 seed 重采样）——数学逻辑与原脚本一致
    rng = np.random.default_rng(20261130)
    B = 10000
    boot = rng.choice(seed_delta, size=(B, n), replace=True).mean(axis=1)
    ci = np.percentile(boot, [2.5, 97.5])
    print(f'bootstrap 95% CI of delta_pt = [{ci[0]:.3f}, {ci[1]:.3f}]')

    # 配对 t 检验（n 大，用正态近似 z；同时给 t 统计量）
    z = seed_delta.mean() / (seed_delta.std(ddof=1) / np.sqrt(n))
    p_two = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    print(f'paired z = {z:.3f}, two-sided p (normal approx) = {p_two:.4g}')

    # 符号检验：多少 seed 的 delta>0（双侧 = 2 × 较小尾）
    pos = int(np.sum(seed_delta > 0))
    from math import comb
    cdf_le = sum(comb(n, k) for k in range(0, pos + 1)) / (2 ** n)   # P(X <= pos)
    cdf_ge = sum(comb(n, k) for k in range(pos, n + 1)) / (2 ** n)   # P(X >= pos)
    p_sign = min(1.0, 2 * min(cdf_le, cdf_ge))
    print(f'seeds with delta>0: {pos}/{n}  sign-test p = {p_sign:.4g}')

    # 检出限：检出 5pt 差需要多少 seed
    sd = seed_delta.std(ddof=1)
    need5 = (1.96 + 0.84) ** 2 * sd ** 2 / 5 ** 2
    print(f'\nMDE note: to detect 5pt diff at 80% power need ~{need5:.0f} seeds '
          f'({need5*4:.0f} games); current n={n}')

    # 结论（根据实际统计结果动态生成）
    lo, hi = ci
    if lo > 0:
        verdict = '新模型显著强于旧模型'
    elif hi < 0:
        verdict = '新模型显著弱于旧模型'
    else:
        verdict = '差异不显著（95%CI 含 0）'
    print(f'\nVERDICT: {verdict}')
    print(f'delta_pt = {seed_delta.mean():.3f} pt/半庄, 95%CI [{lo:.3f}, {hi:.3f}]')
    verdict_note = make_verdict_text(verdict, seed_delta.mean(), lo, hi, sd, need5 * 4)

    # ---- 生成 Markdown 报告 ----
    report = f"""# 新模型 vs 旧模型：强度对比评测报告

## 评测设置
- 旧模型 (champion)：`models/mortal_official.pth`（= WSL `baseline.pth`），官方基线
- 新模型 (challenger)：`models/my_mortal.pth`（= WSL `best.pth`）
- 对局：Mortal `libriichi.arena.OneVsThree.py_vs_py`，1v3（新模型 vs 3 个旧模型）
- 配对设计：每个牌山 seed 让 challenger 轮流坐 0/1/2/3 四位各打 1 场半庄，共 **{len(rows)} 场 / {n} 个 seed**
- 固定 `seed_key=20261130`，牌山从 20000 起，避开训练用种子；等强基准 avg_pt=0 / avg_rank=2.5

## 结果
| 指标 | 新模型 | 等强基准 |
|---|---|---|
| 平均顺位 avg_rank | {ranks_arr.mean():.4f} | 2.5 |
| 平均得点 avg_pt | {pts_arr.mean():.3f} | 0 |
| 首位率 | {(ranks_arr == 1).mean():.2%} | 25% |
| 末位率 | {(ranks_arr == 4).mean():.2%} | 25% |
| 单场胜率（名次优于某一旧模型的比例） | {beaten.mean()/3:.2%} | 50% |

## 配对统计（以 seed 为单位，n={n}）
- **Δpt（新模型 - 同牌山旧模型均值）= {seed_delta.mean():.3f} pt/半庄**
- 标准差 {sd:.3f}，标准误 {seed_delta.std(ddof=1)/np.sqrt(n):.3f}
- **Bootstrap 95% 置信区间（10000 次重采样）= [{lo:.3f}, {hi:.3f}]**
- 配对 z = {z:.3f}，双侧 p ≈ {p_two:.4g}
- 符号检验：{pos}/{n} 个 seed 中新模型占优，p ≈ {p_sign:.4g}
- 检出限：80% power 检出 5pt 差约需 {need5:.0f} 个 seed（{need5*4:.0f} 场）；当前 n={n}

## 结论
**{verdict}**：Δpt = {seed_delta.mean():.3f} pt/半庄（95%CI [{lo:.3f}, {hi:.3f}]）。

{verdict_note}
"""
    os.makedirs(os.path.dirname(os.path.abspath(out_md)), exist_ok=True)
    with open(out_md, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f'WROTE {out_md}')

    # ---- 输出 JSON 结果（同目录）----
    result = {
        'games': len(rows),
        'seeds': n,
        'avg_rank': float(ranks_arr.mean()),
        'avg_pt': float(pts_arr.mean()),
        'rank1_rate': float((ranks_arr == 1).mean()),
        'rank4_rate': float((ranks_arr == 4).mean()),
        'win_rate_vs_one': float(beaten.mean() / 3),
        'delta_pt': float(seed_delta.mean()),
        'delta_sd': float(sd),
        'delta_se': float(sd / np.sqrt(n)),
        'ci95': [float(lo), float(hi)],
        'z': float(z),
        'p_two_sided': float(p_two),
        'sign_pos': pos,
        'p_sign': float(p_sign),
        'need5_seeds': float(need5),
        'need5_games': float(need5 * 4),
        'verdict': verdict,
        'verdict_note': verdict_note,
        'log_dir': log_dir,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_json)), exist_ok=True)
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(f'WROTE {out_json}')


if __name__ == '__main__':
    main()
