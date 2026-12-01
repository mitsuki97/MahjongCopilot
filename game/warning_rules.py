"""规则驱动预警引擎（辅助学习/防御）。

基于公开信息（牌河、副露、立直、宝牌、巡目、点数）推断对手意图，
输出可解释的预警。**不作弊**：绝不读取对手手牌。

设计：
- BoardView: 局面快照 dataclass，由 bot_manager 从 KyokuState 组装
- Warning: 单条预警（概要 + 触发原因 + 相关高危牌 + 详情行）
- WarningEngine: 规则注册 + 评估，按严重度排序
- infer_opponent(): 候选役种 + 启发式置信度 + 高危牌（"最可能胡什么"）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from collections import Counter

from common.mj_helper import normalize_mjai_tile

SEAT_NAMES = ['东', '南', '西', '北']
# 相对位置（从"我"的视角，麻将按逆时针：我→下家→对家→上家）
RELATIVE_NAMES = {0: '我', 1: '下家', 2: '对家', 3: '上家'}
HONORS = ('E', 'S', 'W', 'N', 'P', 'F', 'C')


def relative_seat(abs_seat: int, my_seat: int) -> int:
    """把绝对座位号转成相对我的位置：0=我 1=下家 2=对家 3=上家。"""
    if abs_seat is None or my_seat is None:
        return 0
    return (int(abs_seat) - int(my_seat)) % 4


def wind_of(abs_seat: int, oya: int) -> str:
    """按庄家计算某座位的风位：庄家=东，逆时针南西北。"""
    if abs_seat is None or oya is None:
        return ''
    return SEAT_NAMES[(int(abs_seat) - int(oya)) % 4]


def seat_label(board: 'BoardView', p: int) -> str:
    """预警文案里的席位标签：相对位置 + 风位，如『下家(南)』。"""
    rel = RELATIVE_NAMES.get(relative_seat(p, board.seat), '')
    wind = wind_of(p, board.oya) if board.oya is not None else SEAT_NAMES[p]
    return f"{rel}({wind})" if rel and wind else (rel or wind or SEAT_NAMES[p])
LEVEL_ORDER = {'danger': 0, 'warn': 1, 'info': 2}
LEVEL_ICON = {'danger': '🚨', 'warn': '⚠️', 'info': 'ℹ️'}

# 国士无双所需的 13 种幺九牌（数牌幺九 + 7 种字牌）
YAOCHU_TILES = ('1m', '9m', '1p', '9p', '1s', '9s') + HONORS

# ---- 规则阈值（保守档，2026-12-01 调整）----
TH_CHINITSU_RATIO = 0.70   # 清一色/混一色：单花色占比门槛（原 0.60）
TH_CHINITSU_MIN = 6        # 清一色：最少样本张数（原 4）
TH_MELDS_LOW = 3           # R1 副露听牌预警：副露次数门槛（原 2）
TH_KOKUSHI_KINDS = 7       # 国士：幺九种类门槛（原字牌 6 种）
TH_KOKUSHI_NAKA_RATIO = 0.5  # 国士：牌河中张占比（打中张留幺九的信号）
TH_CHIITOI_PAIRS = 6       # 七对子：对子数门槛（原 5）
TH_LATE_REACH_TURN = 12    # 晚立直：巡目门槛（原 10）
# 置信度上限（整体调低，避免看起来过于确定）
CONF_CAP = {'chinitsu': 0.75, 'yakuhai': 0.70, 'kokushi': 0.65,
            'chiitoi': 0.65, 'dora': 0.60}


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class BoardView:
    """局面快照。所有字段都是公开信息，不含对手手牌。"""
    seat: int                                   # 我的座位 0-3
    turn: int                                   # 巡目（约）
    discards: list[list[str]]                   # 每家牌河时序（normalize 后）
    melds: list[list[dict]]                     # 每家副露 [{'type','tiles','called'}]
    reach: list[bool]                           # 立直旗标
    dora_indicators: list[str]                  # 宝牌指示牌
    scores: list[int]                           # 点数
    oya: int | None = None                      # 庄家座位 0-3
    my_hand34: list[int] = field(default_factory=list)
    my_shanten: int = 8
    my_ukeire: int = 0
    furiten: bool = False

    def all_visible_tiles(self, player: int) -> list[str]:
        """某对手的牌河 + 副露牌（公开信息）。"""
        out = list(self.discards[player])
        for m in self.melds[player]:
            out.extend(m.get('tiles', []))
        return [normalize_mjai_tile(t) for t in out if t and t != '?']


def _as_tiles_list(value) -> list[str]:
    """把任意 tiles 容器归一为 list[str]。

    历史 bug：`infer_opponent` 曾把 set 直接塞进 guess 的 tiles，
    下游 `[:12]` 切片抛 TypeError。这里统一兜底，保证所有消费方
    （detail_lines / seat_threats / HUD）拿到的都是可切片的 list。
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (set, frozenset, tuple)):
        return sorted(value)
    try:
        return list(value)
    except TypeError:
        return [str(value)]


@dataclass
class Warning:
    rule_id: str
    level: str                                  # danger / warn / info
    seat: int | None                            # 相关对手座位（None=场况）
    title: str                                  # HUD 概要（一句话）
    reason: str                                 # 桌面详情：触发原因
    tiles: list[str] = field(default_factory=list)  # 相关高危牌
    guesses: list[dict] = field(default_factory=list)  # 候选役种 [{'yaku','confidence','tiles'}]

    def __post_init__(self):
        # 归一化：无论生产者传 list 还是 set，对外契约都是 list
        self.tiles = _as_tiles_list(self.tiles)
        if self.guesses:
            for g in self.guesses:
                if isinstance(g, dict) and 'tiles' in g:
                    g['tiles'] = _as_tiles_list(g['tiles'])

    def detail_lines(self) -> list[str]:
        """桌面详情区用的多行文本。"""
        lines = [f"{LEVEL_ICON.get(self.level, '')} {self.title}", f"   原因: {self.reason}"]
        if self.tiles:
            lines.append("   高危牌: " + ' '.join(_as_tiles_list(self.tiles)[:12]))
        if self.guesses:
            for g in self.guesses:
                tiles = _as_tiles_list(g.get('tiles')) if isinstance(g, dict) else []
                lines.append(f"   └ {g['yaku']} {g['confidence']:.0%}"
                             + (f" ({','.join(tiles[:6])})" if tiles else ''))
        return lines


# ---------------------------------------------------------------------------
# 候选役种推断（"最可能胡什么"）
# ---------------------------------------------------------------------------
def infer_opponent(board: BoardView, seat: int) -> list[dict]:
    """推断某对手最可能的役种，返回按置信度排序的候选列表。

    纯启发式：花色集中度、役牌副露、字牌分布、对子、宝牌、副露数。
    每项都是 0~1 的置信度，不是概率保证。
    """
    tiles = board.all_visible_tiles(seat)
    melds = board.melds[seat]
    n = len(tiles)
    if n < 3:
        return []
    guesses: list[dict] = []

    # 1) 花色集中 -> 清一色 / 混一色（保守：占比≥70% 且样本≥6张）
    suits = Counter(t[-1] for t in tiles if t[-1] in 'mps')
    honors = [t for t in tiles if t in HONORS]
    if suits and n >= TH_CHINITSU_MIN:
        suit, cnt = suits.most_common(1)[0]
        ratio = cnt / n
        if ratio >= TH_CHINITSU_RATIO:
            is_mixed = bool(honors)
            guesses.append({
                'yaku': '混一色' if is_mixed else '清一色',
                'confidence': min(CONF_CAP['chinitsu'],
                                  (ratio - 0.5) * 1.6 + 0.10 + 0.05 * len(melds)),
                'tiles': [f"{i}{suit}" for i in range(1, 10)],
            })

    # 2) 役牌副露（碰中/发/白 或 场风/自风）——这里用字牌碰近似
    yakuhai_honors = ('P', 'F', 'C', 'E', 'S', 'W', 'N')
    pon_honors = [m['called'] for m in melds
                  if m.get('type') in ('pon', 'kakan', 'ankan')
                  and m.get('called') in yakuhai_honors]
    if pon_honors:
        guesses.append({
            'yaku': '役牌',
            'confidence': min(CONF_CAP['yakuhai'], 0.35 + 0.12 * len(pon_honors)),
            'tiles': pon_honors,
        })

    # 3) 国士无双（保守判定，修误报）
    #    真国士特征：①门清无副露（尤其不能有字牌碰——那是役牌/混一色的强信号，
    #    旧规则只数≥6种字牌会把碰字牌的对手误判成国士）；②牌河幺九种类多；
    #    ③大量打中张（留幺九）。三项都要满足才报。
    yaochu_seen = sorted({t for t in tiles if t in YAOCHU_TILES})
    # 打出的中张数（2-8 数牌）——真国士会大量打出中张
    naka_discards = sum(1 for t in tiles
                        if len(t) == 2 and t[0].isdigit() and t[1] in 'mps'
                        and 2 <= int(t[0]) <= 8)
    naka_ratio = naka_discards / n if n else 0
    no_melds = len(melds) == 0
    if no_melds and len(yaochu_seen) >= TH_KOKUSHI_KINDS and naka_ratio >= TH_KOKUSHI_NAKA_RATIO:
        guesses.append({
            'yaku': '国士无双',
            'confidence': min(CONF_CAP['kokushi'], 0.15 + 0.06 * len(yaochu_seen)),
            'tiles': yaochu_seen,
        })

    # 4) 对子多且无副露 -> 七对子
    pairs = sum(1 for c in Counter(tiles).values() if c >= 2)
    if pairs >= TH_CHIITOI_PAIRS and not melds:
        guesses.append({
            'yaku': '七对子',
            'confidence': min(CONF_CAP['chiitoi'], 0.15 + 0.07 * pairs),
            'tiles': [t for t, c in Counter(tiles).items() if c >= 2],
        })

    # 5) 宝牌路线：副露/牌河含宝牌指示的下一张
    dora_next = _dora_next_tiles(board.dora_indicators)
    dora_seen = [t for t in tiles if normalize_mjai_tile(t) in dora_next]
    if len(dora_seen) >= 2:
        guesses.append({
            'yaku': '宝牌路线（高打点）',
            'confidence': min(CONF_CAP['dora'], 0.25 + 0.10 * len(dora_seen)),
            'tiles': sorted(dora_next),
        })

    guesses.sort(key=lambda g: -g['confidence'])
    return guesses[:3]


def _dora_next_tiles(indicators: list[str]) -> set[str]:
    """宝牌指示牌 -> 实际宝牌集合（简化数牌进位，字牌按 E->S->W->N->P->F->C->E）。"""
    out = set()
    honor_order = ['E', 'S', 'W', 'N', 'P', 'F', 'C']
    for d in indicators:
        d = normalize_mjai_tile(d)
        if len(d) == 2 and d[0].isdigit() and d[1] in 'mps':
            num = int(d[0])
            nxt = 1 if num == 9 else num + 1
            out.add(f"{nxt}{d[1]}")
        elif d in honor_order:
            out.add(honor_order[(honor_order.index(d) + 1) % len(honor_order)])
    return out


# ---------------------------------------------------------------------------
# 防御规则 R1-R8
# ---------------------------------------------------------------------------
def _melds_left(melds: list[dict]) -> int:
    """对手还剩几张暗手牌（13 - 3*副露数，副露后手牌减少）。"""
    return max(0, 13 - 3 * len(melds))


def rule_melds_low_tiles(board: BoardView) -> Warning | None:
    """R1: 副露多 -> 手牌剩很少 -> 极可能已听牌。"""
    for p in range(4):
        if p == board.seat:
            continue
        melds = board.melds[p]
        if len(melds) >= TH_MELDS_LOW:
            left = _melds_left(melds)
            guesses = infer_opponent(board, p)
            gtxt = guesses[0]['yaku'] if guesses else '不明役种'
            return Warning(
                'R1_melds_low_tiles', 'danger', p,
                f"{seat_label(board, p)}副露{len(melds)}次仅余{left}张，疑似已听牌（{gtxt}）",
                f"副露{len(melds)}次 → 暗手约{left}张；推断役种: {gtxt}",
                tiles=(guesses[0].get('tiles', []) if guesses else []),
                guesses=guesses,
            )
    return None


def rule_suit_warning(board: BoardView) -> Warning | None:
    """R2: 清一色/混一色倾向。"""
    for p in range(4):
        if p == board.seat:
            continue
        guesses = infer_opponent(board, p)
        for g in guesses:
            if g['yaku'] in ('清一色', '混一色'):
                return Warning(
                    'R2_chinitsu', 'warn', p,
                    f"{seat_label(board, p)}疑似{g['yaku']}（{g['confidence']:.0%}）",
                    f"牌河+副露花色高度集中；高危牌: {' '.join(_as_tiles_list(g.get('tiles'))[:9])}",
                    tiles=g.get('tiles', []), guesses=[g],
                )
    return None


def rule_yakuhai_pon(board: BoardView) -> Warning | None:
    """R3: 役牌碰。"""
    for p in range(4):
        if p == board.seat:
            continue
        for m in board.melds[p]:
            if m.get('type') in ('pon', 'kakan', 'ankan') and m.get('called') in HONORS:
                return Warning(
                    'R3_yakuhai_pon', 'warn', p,
                    f"{seat_label(board, p)}碰了{m['called']}（役牌），有役",
                    f"副露含役牌 {m['called']}；该家已确定有役，打牌注意",
                    tiles=[m['called']],
                )
    return None


def rule_kokushi(board: BoardView) -> Warning | None:
    """R4: 疑似国士。"""
    for p in range(4):
        if p == board.seat:
            continue
        guesses = infer_opponent(board, p)
        for g in guesses:
            if g['yaku'] == '国士无双':
                return Warning('R4_kokushi', 'warn', p,
                               f"{seat_label(board, p)}疑似国士无双",
                               "门清无副露、幺九种类多且大量打中张", tiles=g.get('tiles', []), guesses=[g])
    return None


def rule_chiitoi(board: BoardView) -> Warning | None:
    """R5: 疑似七对子。"""
    for p in range(4):
        if p == board.seat:
            continue
        guesses = infer_opponent(board, p)
        for g in guesses:
            if g['yaku'] == '七对子':
                return Warning('R5_chiitoi', 'warn', p,
                               f"{seat_label(board, p)}疑似七对子",
                               "牌河对子多、无副露", tiles=g.get('tiles', []), guesses=[g])
    return None


def rule_dora_heavy(board: BoardView) -> Warning | None:
    """R6: 宝牌路线高打点。"""
    for p in range(4):
        if p == board.seat:
            continue
        guesses = infer_opponent(board, p)
        for g in guesses:
            if g['yaku'].startswith('宝牌'):
                return Warning('R6_dora_heavy', 'warn', p,
                               f"{seat_label(board, p)}可能走宝牌路线（高打点）",
                               "牌河/副露中宝牌多", tiles=g.get('tiles', []), guesses=[g])
    return None


def rule_multi_reach(board: BoardView) -> Warning | None:
    """R7: 多家立直。"""
    n = sum(1 for p in range(4) if p != board.seat and board.reach[p])
    if n >= 2:
        return Warning('R7_multi_reach', 'danger', None,
                       f"{n}家立直，优先现物/筋避铳",
                       f"已有{n}家立直，放铳风险高", tiles=[])
    return None


def rule_late_reach(board: BoardView) -> Warning | None:
    """R8: 晚立直（10巡后）。"""
    for p in range(4):
        if p == board.seat or not board.reach[p]:
            continue
        if board.turn >= TH_LATE_REACH_TURN:
            return Warning('R8_late_reach', 'warn', p,
                           f"{seat_label(board, p)}晚立直，可能大牌，谨慎",
                           f"第{board.turn}巡才立直，多为准备大牌或愚形")
    return None


RULES = [
    rule_melds_low_tiles, rule_multi_reach, rule_suit_warning, rule_yakuhai_pon,
    rule_kokushi, rule_chiitoi, rule_dora_heavy, rule_late_reach,
]


class WarningEngine:
    """规则引擎：评估 BoardView，返回按严重度排序的预警列表。"""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled

    def evaluate(self, board: BoardView) -> list[Warning]:
        if not self.enabled:
            return []
        warnings = []
        for rule in RULES:
            try:
                w = rule(board)
                if w:
                    warnings.append(w)
            except Exception:
                # 单条规则失败不影响其他规则
                continue
        warnings.sort(key=lambda w: (LEVEL_ORDER.get(w.level, 9), w.seat or 0))
        return warnings

    @staticmethod
    def seat_threats(board: BoardView, warnings: list[Warning] | None = None) -> list[dict]:
        """为每家（除自己）生成威胁摘要，供 HUD 雷达条/座位徽章使用。

        返回按座位顺序的 list，每项::
            {'seat':int, 'name':str, 'level':str, 'yaku':str,
             'confidence':float, 'tiles':list[str], 'reason':str}
        level: danger/warn/safe；无预警的对手为 safe，yaku 为空。
        """
        warnings = warnings or []
        out = []
        for p in range(4):
            if p == board.seat:
                continue
            pw = [w for w in warnings if w.seat == p]
            level = 'danger' if any(w.level == 'danger' for w in pw) else (
                    'warn' if pw else 'safe')
            # 取置信度最高的候选役种作为主威胁
            best = None
            for w in pw:
                for g in w.guesses:
                    if best is None or g.get('confidence', 0) > best.get('confidence', 0):
                        best = g
            # 若预警规则没带 guesses（如晚立直），用规则标题当役种
            yaku = best['yaku'] if best else (pw[0].title.split('疑似')[-1] if pw else '')
            conf = best.get('confidence', 0) if best else (0.6 if pw else 0)
            tiles = _as_tiles_list(best.get('tiles') if best else (pw[0].tiles if pw else []))[:6]
            reason = pw[0].reason if pw else '无副露 · 未立直' if not board.reach[p] else '已立直'
            rel = relative_seat(p, board.seat)
            wind = wind_of(p, board.oya) if board.oya is not None else ''
            out.append({
                'seat': p, 'name': SEAT_NAMES[p], 'level': level,
                'rel': rel, 'rel_name': RELATIVE_NAMES.get(rel, ''),
                'wind': wind,
                'yaku': yaku, 'confidence': round(conf, 2),
                'tiles': tiles, 'reason': reason,
            })
        return out

    @staticmethod
    def to_hud_lines(warnings: list[Warning], max_lines: int = 4) -> list[str]:
        """HUD 概要：每条一句话。"""
        return [f"{LEVEL_ICON.get(w.level, '')} {w.title}" for w in warnings[:max_lines]]
