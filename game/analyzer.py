"""牌效率与防御分析器（辅助学习功能）。

底层能力盘点：
- riichi.PlayerState 已提供 shanten / waits / at_furiten / tehai(34 计数数组)
- 本项目 KyokuState 提供 discards_by_player(每家牌河) / doras_ms / player_reach
- 本文件补充：进张数(ukeire)、牌河花色预警(清一色/混一色)、放铳危险度、粗略倍率/得点

设计原则：纯函数、只读输入、失败返回安全默认值；绝不读对手手牌（不作弊）。
"""
from __future__ import annotations

from collections import Counter
from typing import Iterable

from common.mj_helper import MJAI_TILES_34, normalize_mjai_tile

TILE_IDX = {t: i for i, t in enumerate(MJAI_TILES_34) if t != '?'}
YAOCYU_IDX = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33]


# ---------------------------------------------------------------------------
# 向听数（已与 riichi.PlayerState.shanten 80/80 对照一致）
# ---------------------------------------------------------------------------
def _max_mt(hand: list[int]) -> int:
    """Return max value of (2*melds + partials) with melds+partials <= 4."""
    best = [0]

    def rec(i, melds, partials):
        if melds + partials > 4:
            return
        val = 2 * melds + partials
        if val > best[0]:
            best[0] = val
        if i >= 34:
            return
        if hand[i] == 0:
            rec(i + 1, melds, partials)
            return
        if hand[i] >= 3:                                   # 刻子
            hand[i] -= 3; rec(i, melds + 1, partials); hand[i] += 3
        if i < 27 and i % 9 <= 6 and hand[i + 1] > 0 and hand[i + 2] > 0:  # 顺子
            hand[i] -= 1; hand[i + 1] -= 1; hand[i + 2] -= 1
            rec(i, melds + 1, partials)
            hand[i] += 1; hand[i + 1] += 1; hand[i + 2] += 1
        if i < 27 and i % 9 <= 7 and hand[i + 1] > 0:      # 两面/边张搭子
            hand[i] -= 1; hand[i + 1] -= 1; rec(i, melds, partials + 1); hand[i] += 1; hand[i + 1] += 1
        if i < 27 and i % 9 <= 6 and hand[i + 2] > 0:      # 嵌张搭子
            hand[i] -= 1; hand[i + 2] -= 1; rec(i, melds, partials + 1); hand[i] += 1; hand[i + 2] += 1
        if hand[i] >= 2:                                    # 对子搭子
            hand[i] -= 2; rec(i, melds, partials + 1); hand[i] += 2
        hand[i] -= 1; rec(i, melds, partials); hand[i] += 1  # 弃孤张
    rec(0, 0, 0)
    return best[0]


def shanten(hand34: list[int]) -> int:
    """计算向听数（0=听牌，负数理论不会出现）。同时考虑标准型/七对/国士。"""
    best = 8
    for p in range(34):
        if hand34[p] >= 2:
            h = list(hand34); h[p] -= 2
            best = min(best, 7 - _max_mt(h))
    best = min(best, 8 - _max_mt(list(hand34)))
    pairs = sum(1 for c in hand34 if c >= 2)
    best = min(best, 6 - pairs)
    uniq = sum(1 for i in YAOCYU_IDX if hand34[i] > 0)
    has_pair = any(hand34[i] >= 2 for i in YAOCYU_IDX)
    best = min(best, 13 - uniq - (1 if has_pair else 0))
    return best


# ---------------------------------------------------------------------------
# F4 向听 + 进张数
# ---------------------------------------------------------------------------
def tiles_to_34(tiles: Iterable[str]) -> list[int]:
    """把 mjai 牌字符串列表转成 34 长度计数数组（赤宝牌 5mr 归到 5m）。"""
    arr = [0] * 34
    for t in tiles:
        t = normalize_mjai_tile(t)
        idx = TILE_IDX.get(t)
        if idx is not None:
            arr[idx] += 1
    return arr


def ukeire(hand34: list[int], visible34: list[int], discard_tile: str | None = None) -> dict:
    """计算进张数。

    hand34: 自己手牌 34 计数（13 或 14 张）
    visible34: 全场可见牌 34 计数（自己手牌 + 所有牌河 + 副露 + 宝牌指示）
    discard_tile: 若给定，先模拟打出这张再算进张（13 张手牌时用）

    返回: {'shanten': int, 'ukeire': int, 'tiles': [(tile_str, remain), ...]}
    """
    hand = list(hand34)
    if discard_tile:
        idx = TILE_IDX.get(normalize_mjai_tile(discard_tile))
        if idx is not None and hand[idx] > 0:
            hand[idx] -= 1
    cur = shanten(hand)
    result = {'shanten': cur, 'ukeire': 0, 'tiles': []}
    for idx, tile in enumerate(MJAI_TILES_34):
        if tile == '?' or hand[idx] >= 4:
            continue
        remain = 4 - visible34[idx]
        if remain <= 0:
            continue
        hand[idx] += 1
        if shanten(hand) < cur:                       # 摸到这张能推进向听
            result['ukeire'] += remain
            result['tiles'].append((tile, remain))
        hand[idx] -= 1
    result['tiles'].sort(key=lambda x: -x[1])
    return result


def best_discards(hand14: list[int], visible34: list[int], top: int = 3) -> list[dict]:
    """对 14 张手牌，枚举每种打法，按(打后进张数, 打后向听)排序，返回最优打法。"""
    out = []
    for idx in range(34):
        if hand14[idx] == 0:
            continue
        tile = MJAI_TILES_34[idx]
        hand14[idx] -= 1
        cur = shanten(hand14)
        uke = 0
        for j in range(34):
            if MJAI_TILES_34[j] == '?' or hand14[j] >= 4:
                continue
            rem = 4 - visible34[j]
            if rem <= 0:
                continue
            hand14[j] += 1
            if shanten(hand14) < cur:
                uke += rem
            hand14[j] -= 1
        hand14[idx] += 1
        out.append({'discard': tile, 'shanten': cur, 'ukeire': uke})
    out.sort(key=lambda x: (-x['ukeire'], x['shanten']))
    return out[:top]


# ---------------------------------------------------------------------------
# F1 牌河花色预警（清一色 / 混一色）
# ---------------------------------------------------------------------------
def suit_warning(discards_by_player: list[set], melds_by_player: list[list[str]] | None = None,
                 seat: int = 0, threshold: float = 0.6) -> list[dict]:
    """根据每家牌河（+副露）推断花色倾向，返回疑似清一色/混一色的预警。

    discards_by_player: 每家已打出牌的 normalize 后集合（mjai 格式）
    melds_by_player: 每家副露的牌列表（可选，mjai 格式）
    seat: 自己座位（跳过自己）
    threshold: 单花色占比阈值
    返回: [{'seat':int,'suit':str,'count':int,'total':int,'ratio':float,'type':str}, ...]
    """
    melds_by_player = melds_by_player or [[] for _ in range(4)]
    warnings = []
    for p, discards in enumerate(discards_by_player):
        if p == seat:
            continue
        tiles = list(discards) + list(melds_by_player[p] if p < len(melds_by_player) else [])
        tiles = [normalize_mjai_tile(t) for t in tiles if t and t != '?']
        if len(tiles) < 4:
            continue
        counts = Counter()
        for t in tiles:
            if t.endswith('m'):
                counts['万'] += 1
            elif t.endswith('p'):
                counts['饼'] += 1
            elif t.endswith('s'):
                counts['索'] += 1
        if not counts:
            continue
        suit, cnt = counts.most_common(1)[0]
        ratio = cnt / len(tiles)
        if ratio >= threshold:
            honor = sum(1 for t in tiles if t in ('E', 'S', 'W', 'N', 'P', 'F', 'C'))
            warnings.append({
                'seat': p, 'suit': suit, 'count': cnt, 'total': len(tiles),
                'ratio': round(ratio, 2),
                'type': '混一色倾向' if honor else '清一色倾向',
            })
    return warnings


# ---------------------------------------------------------------------------
# F2/F3 放铳危险度 + 安全牌
# ---------------------------------------------------------------------------
def _is_suji_safe(tile_idx: int, reached_discards: set[str]) -> bool:
    """筋判定：立直家打过 4/5/6 中的某张，则同色对应数牌为筋（简化：只判 4-5-6 与边张）。"""
    t = MJAI_TILES_34[tile_idx]
    if t == '?' or len(t) < 2 or not t[0].isdigit():
        return False
    num, suit = int(t[0]), t[1]
    if suit not in ('m', 'p', 's'):
        return False
    # 立直后早期的 4/5/6 打出 -> 对应筋
    if num == 3 and ('4' + suit) in reached_discards:
        return True
    if num == 6 and ('5' + suit) in reached_discards:
        return True
    # 边张筋: 立直家打 1 -> 2 相对安全；打 9 -> 8 相对安全（粗略）
    if num == 2 and ('1' + suit) in reached_discards:
        return True
    if num == 8 and ('9' + suit) in reached_discards:
        return True
    return False


def danger_level(tile: str, discards_by_player: list[set], player_reach: list[bool],
                 seat: int, doras: list[str] | None = None) -> dict:
    """评估把某张牌打出对已立直家的放铳危险度（启发式，非精确）。

    返回: {'level':str('safe'|'caution'|'danger'|'extreme'), 'score':float, 'tags':list[str]}
    """
    doras = doras or []
    t = normalize_mjai_tile(tile)
    reached = [p for p in range(4) if p != seat and player_reach[p]]
    tags = []
    if not reached:
        return {'level': 'safe', 'score': 0.0, 'tags': ['无立直家']}
    genbutsu = sum(1 for p in reached if t in discards_by_player[p])
    if genbutsu == len(reached):
        return {'level': 'safe', 'score': 0.0, 'tags': ['现物']}
    if genbutsu:
        tags.append('对部分家现物')
    suji = sum(1 for p in reached if _is_suji_safe(TILE_IDX.get(t, 0), discards_by_player[p]))
    if suji:
        tags.append('筋')
    if t in [normalize_mjai_tile(d) for d in doras]:
        tags.append('宝牌')
    score = 0.0
    for p in reached:
        if t in discards_by_player[p]:
            score += 0.0
        elif _is_suji_safe(TILE_IDX.get(t, 0), discards_by_player[p]):
            score += 0.3
        else:
            score += 1.0
    score /= len(reached)
    if '宝牌' in tags:
        score += 0.2
    if score <= 0.15:
        level = 'safe'
    elif score <= 0.5:
        level = 'caution'
    elif score <= 0.85:
        level = 'danger'
    else:
        level = 'extreme'
    return {'level': level, 'score': round(score, 2), 'tags': tags}


# ---------------------------------------------------------------------------
# F5 粗略倍率/得点估计（降级版：宝牌数 + 役种候选 + 点数区间）
# ---------------------------------------------------------------------------
def score_estimate(hand34: list[int], waits: list[str], dora_indicators: list[str],
                   is_riichi: bool = False) -> dict:
    """粗略估计和了得点区间。

    只覆盖常见役（断幺九/役牌/混一色/清一色/七对子），不做精确符数计算。
    返回: {'roles':list[str], 'han':int, 'estimate':str, 'note':str}
    """
    roles = []
    tiles = [MJAI_TILES_34[i] for i in range(34) for _ in range(hand34[i])]
    if all(t[0] in '2345678' for t in tiles if len(t) >= 2 and t[0].isdigit()):
        roles.append('断幺九')
    suits = {t[-1] for t in tiles if t and t[-1] in 'mps'}
    honors = [t for t in tiles if t in ('E', 'S', 'W', 'N', 'P', 'F', 'C')]
    if len(suits) == 1 and honors:
        roles.append('混一色')
    elif len(suits) == 1 and not honors:
        roles.append('清一色')
    for h in ('P', 'F', 'C'):
        if honors.count(h) >= 3:
            roles.append('役牌')
            break
    pairs = sum(1 for c in hand34 if c >= 2)
    if pairs >= 7:
        roles.append('七对子')
    if is_riichi and not roles:
        roles.append('立直')
    han = len(roles)
    # 宝牌数
    dora_count = 0
    for d in dora_indicators:
        d = normalize_mjai_tile(d)
        if d in TILE_IDX:
            nxt = (TILE_IDX[d] + 1) % 34
            # 数牌 9->1 进位处理
            if d[0].isdigit() and d[0] == '9':
                nxt = TILE_IDX[d] - 8
            dora_count += hand34[nxt]
    han += dora_count
    if han <= 0:
        est = '约 1000 点'
    elif han <= 2:
        est = '约 2000~4000 点'
    elif han <= 4:
        est = '约 4000~8000 点'
    else:
        est = '约 8000+ 点（跳满以上）'
    return {
        'roles': roles,
        'han': han,
        'dora': dora_count,
        'estimate': est,
        'note': '粗略估计，未计符数/场风/自摸与他人宝牌',
    }
