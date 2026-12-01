"""实时胜率 / 顺位概率估计（辅助学习功能，启发式，非精确解）。

设计原则（与 analyzer.py 一致）：
- 纯函数、只读输入、失败返回安全默认值。
- 绝不读取对手手牌；输入只含公开信息（BoardView）。
- 输出一律是「约/粗估」性质的概率，UI 必须用模糊措辞。

概率来源：
- 和牌率：由向听数 / 进张数 / 巡目 / 振听 的经验映射，不依赖任何在线服务。
- 放铳率：复用 analyzer.danger_level 对 AI 推荐舍牌的评分。
- 顺位概率：对上述和牌/放铳率做轻量蒙特卡洛（默认 400 次），
  以当前点差 + 剩余局数推算四位分布。
"""
from __future__ import annotations

import random
from typing import Any

from game import analyzer as A
from game.warning_rules import BoardView

# 各向听数的基准和牌率（整局）。下标 = 向听数，越界取最后一项。
_BASE_AGARI = {0: 0.42, 1: 0.20, 2: 0.09, 3: 0.035, 4: 0.012, 5: 0.004}

# 一次半庄的局数（东 1-4 + 南 1-4）
_HANCHAN_KYOKU = 8


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def estimate_agari(board: BoardView) -> float:
    """估计本局自家和牌概率（0~1）。

    映射依据：向听越小、进张越多、巡目越早 → 概率越高；
    振听会压低 ron 部分，因此整体下调；已立直的对手越多，竞争越激烈，也略降。
    """
    shanten = int(getattr(board, 'my_shanten', 8))
    ukeire = int(getattr(board, 'my_ukeire', 0) or 0)
    turn = max(1, int(getattr(board, 'turn', 1) or 1))
    base = _BASE_AGARI.get(shanten, _BASE_AGARI[5])

    # 进张修正：0 枚不加成，30 枚以上 +50%
    uke_factor = 1.0 + 0.5 * _clamp(ukeire / 30.0)
    # 巡目修正：前 6 巡满值，之后每巡衰减 3%，下限 35%
    turn_factor = max(0.35, 1.0 - max(0, turn - 6) * 0.03)
    # 振听修正：只能自摸
    furiten_factor = 0.6 if getattr(board, 'furiten', False) else 1.0
    # 立直对手修正：每家降低 5%
    reach_count = sum(1 for p, r in enumerate(getattr(board, 'reach', []) or [])
                      if r and p != getattr(board, 'seat', 0))
    reach_factor = max(0.7, 1.0 - 0.05 * reach_count)

    return round(_clamp(base * uke_factor * turn_factor * furiten_factor * reach_factor, 0.0, 0.85), 4)


def estimate_dealing_risk(board: BoardView, discard_tile: str | None = None) -> float:
    """估计本局自家放铳概率（0~1）。

    - 无立直家：只有很低的基线（对方未立直也可能荣和）。
    - 有立直家：用 analyzer.danger_level 对 AI 推荐舍牌评分换算。
    """
    seat = int(getattr(board, 'seat', 0))
    reach = list(getattr(board, 'reach', []) or [False] * 4)
    reached = [p for p in range(4) if p != seat and reach[p]]
    if not reached:
        return 0.02

    discards = [set(d or []) for d in (getattr(board, 'discards', []) or [[] for _ in range(4)])]
    dora = list(getattr(board, 'dora_indicators', []) or [])
    if discard_tile:
        try:
            dz = A.danger_level(discard_tile, discards, reach, seat, dora)
            score = float(dz.get('score', 0.5))
        except Exception:
            score = 0.5
    else:
        score = 0.5

    # 每多一家立直，风险上调；score 已在 0~1 区间内
    risk = 0.02 + 0.20 * _clamp(score) * (0.6 + 0.2 * len(reached))
    return round(_clamp(risk, 0.0, 0.6), 4)


def _kyoku_delta(scores: list[int], seat: int, agari: float, deal_risk: float,
                 rng: random.Random) -> list[int]:
    """模拟一个局的点数变化，返回 4 家增量（总和为 0）。"""
    n = 4
    others = [i for i in range(n) if i != seat]
    deltas = [0, 0, 0, 0]

    r = rng.random()
    if r < agari:
        # 自家和了：得点 5500~15500（粗略覆盖番数与自摸/荣和差异）
        amount = 5500 + rng.randrange(0, 11) * 1000
        deltas[seat] += amount
        shares = [amount // 3] * 3
        shares[2] += amount - sum(shares)  # 余数给最后一家
        for i, share in zip(others, shares):
            deltas[i] -= share
    elif r < agari + 0.35:
        # 他家和了：约 40% 概率点炮（deal_risk 条件化到「他家和了」事件）
        winner = rng.choice(others)
        amount = 4000 + rng.randrange(0, 5) * 1000
        if rng.random() < _clamp(deal_risk / 0.35):
            deltas[seat] -= amount
            deltas[winner] += amount
        else:
            # 自家不点炮也要付供托/本场，但很小
            deltas[seat] -= 300
            deltas[winner] += amount
            for i in others:
                if i != winner:
                    deltas[i] -= (amount - 300) // 2
    # 否则流局，点数不变

    # 小额噪声，避免概率过于离散
    for i in range(n):
        deltas[i] += rng.randint(-250, 250)
    # 强制总和为 0
    diff = -sum(deltas)
    deltas[seat] += diff
    return deltas


def estimate_placement(board: BoardView, agari: float | None = None,
                       dealing_risk: float | None = None,
                       kyoku: int | None = None, honba: int = 0,
                       total_kyoku: int = _HANCHAN_KYOKU,
                       simulations: int = 400, seed: int | None = None) -> list[float]:
    """蒙特卡洛估计四位顺位概率 [P1, P2, P3, P4]。

    kyoku 为 1-based 局号；未提供时按「剩余 4 局」的保守假设。
    """
    seat = int(getattr(board, 'seat', 0))
    scores = list(getattr(board, 'scores', []) or [])
    if len(scores) != 4:
        scores = [25000] * 4
    agari = estimate_agari(board) if agari is None else agari
    deal_risk = estimate_dealing_risk(board) if dealing_risk is None else dealing_risk

    if kyoku is None or kyoku < 1:
        remaining = 4  # 信息不足时的保守假设
    else:
        remaining = max(1, total_kyoku - kyoku + 1)
    # 本场越多，点数波动越大，但局数不增加
    rng = random.Random(seed)

    counts = [0, 0, 0, 0]
    for _ in range(max(1, simulations)):
        cur = list(scores)
        for _ in range(remaining):
            delta = _kyoku_delta(cur, seat, agari, deal_risk, rng)
            cur = [s + d for s, d in zip(cur, delta)]
        # 顺位：同点按座位顺序（简化）
        order = sorted(range(4), key=lambda i: -cur[i])
        counts[order.index(seat)] += 1

    total = sum(counts)
    return [round(c / total, 4) for c in counts]


def winrate_estimate(board: BoardView | None, *, discard_tile: str | None = None,
                     kyoku: int | None = None, honba: int = 0,
                     total_kyoku: int = _HANCHAN_KYOKU,
                     simulations: int = 400, seed: int | None = None) -> dict | None:
    """主入口：返回胜率估计字典；信息不足时返回 None。

    返回字段::
        {
          'agari_prob': float,       # 和牌率
          'dealing_risk': float,     # 放铳率
          'placement_probs': [p1,p2,p3,p4],
          'confidence': 'low'|'medium'|'high',
          'note': str,
        }
    """
    if board is None or not getattr(board, 'my_hand34', None):
        return None

    try:
        agari = estimate_agari(board)
        risk = estimate_dealing_risk(board, discard_tile)
        probs = estimate_placement(board, agari, risk, kyoku=kyoku, honba=honba,
                                   total_kyoku=total_kyoku,
                                   simulations=simulations, seed=seed)
    except Exception:
        return None

    if kyoku is None or kyoku < 1:
        confidence = 'low'
    elif len(getattr(board, 'scores', []) or []) != 4:
        confidence = 'medium'
    else:
        confidence = 'high'

    return {
        'agari_prob': agari,
        'dealing_risk': risk,
        'placement_probs': probs,
        'confidence': confidence,
        'note': '粗略估计：基于向听/进张/点数，未精确计算役种与符数',
    }


def format_winrate_line(result: dict | None) -> str | None:
    """把 winrate_estimate 的结果格式化为 HUD 单行文本。"""
    if not result:
        return None
    p = result['placement_probs']
    tag = {'low': '?', 'medium': '~', 'high': ''}.get(result.get('confidence'), '')
    return (f"🎯 和牌{result['agari_prob']*100:.0f}% "
            f"放铳{result['dealing_risk']*100:.0f}% "
            f"| 顺位 {p[0]*100:.0f}/{p[1]*100:.0f}/{p[2]*100:.0f}/{p[3]*100:.0f}%{tag}")
