"""game/warning_rules.py 单元测试：8 条防御规则 + 候选役种推断。"""
from game.warning_rules import (
    BoardView, WarningEngine, infer_opponent, SEAT_NAMES,
    TH_CHINITSU_MIN, TH_MELDS_LOW, TH_KOKUSHI_KINDS, TH_CHIITOI_PAIRS,
)


def board(**kw):
    base = dict(seat=0, turn=5, discards=[[] for _ in range(4)],
                melds=[[] for _ in range(4)], reach=[False]*4,
                dora_indicators=['3m'], scores=[25000]*4)
    base.update(kw)
    return BoardView(**base)


ENGINE = WarningEngine()


def ids(warnings):
    return {w.rule_id for w in warnings}


def meld(tiles, mtype='chi', called=None):
    return {'type': mtype, 'tiles': tiles, 'called': called or tiles[0]}


# ---------- R1 副露听牌 ----------
def test_R1_melds_low_tiles():
    melds = [[], [], [meld(['1p','2p','3p']), meld(['5p','6p','7p']),
                      meld(['2s','3s','4s'])], []]
    w = ENGINE.evaluate(board(melds=melds))
    assert 'R1_melds_low_tiles' in ids(w)
    r1 = next(x for x in w if x.rule_id == 'R1_melds_low_tiles')
    assert '副露3次' in r1.title


def test_R1_no_false_positive_with_two_melds():
    """改为≥3次后，2次副露不应该报。"""
    melds = [[], [meld(['1m','2m','3m']), meld(['4m','5m','6m'])], [], []]
    assert 'R1_melds_low_tiles' not in ids(ENGINE.evaluate(board(melds=melds)))


# ---------- R2 清一色（新门槛：≥70% 且 ≥6张）----------
def test_R2_chinitsu_strict_threshold():
    disc = [[], ['1p','2p','3p','4p','5p','6p'], [], []]
    w = ENGINE.evaluate(board(discards=disc))
    assert 'R2_chinitsu' in ids(w)


def test_R2_no_trigger_below_ratio():
    """6张里只有4张饼子(66%<70%)不报。"""
    disc = [[], ['1p','2p','3p','4p','1m','2m'], [], []]
    assert 'R2_chinitsu' not in ids(ENGINE.evaluate(board(discards=disc)))


def test_R2_no_trigger_too_few_tiles():
    """只有3张饼子(样本<6)不报。"""
    disc = [[], ['1p','2p','3p'], [], []]
    assert 'R2_chinitsu' not in ids(ENGINE.evaluate(board(discards=disc)))


# ---------- R3 役牌碰 ----------
def test_R3_yakuhai_pon():
    melds = [[], [meld(['P','P','P'], 'pon', 'P')], [], []]
    w = ENGINE.evaluate(board(melds=melds))
    assert 'R3_yakuhai_pon' in ids(w)
    assert next(x for x in w if x.rule_id == 'R3_yakuhai_pon').tiles == ['P']


# ---------- R4 国士（修误报：门清+幺九种类+打中张）----------
def test_R4_kokushi_true_positive():
    """门清，打出7种幺九 + 大量中张(≥50%)。"""
    disc = [[], ['1m','9m','1p','9p','1s','9s','E','S',
                 '2m','3m','4m','5m','6m','7m','2p','3p','4p'], [], []]
    w = ENGINE.evaluate(board(discards=disc))
    assert 'R4_kokushi' in ids(w)


def test_R4_no_false_positive_with_honor_pon():
    """关键回归：字牌碰(役牌/混一色信号)时绝不报国士。"""
    disc = [[], ['E','S','W','N','P','F','C'], [], []]
    melds = [[], [meld(['P','P','P'], 'pon', 'P')], [], []]
    assert 'R4_kokushi' not in ids(ENGINE.evaluate(board(melds=melds, discards=disc)))


def test_R4_no_false_positive_only_honors_no_naka():
    """只有字牌但没有打中张信号(旧规则误报的场景)，不报。"""
    disc = [[], ['E','S','W','N','P','F','C'], [], []]
    assert 'R4_kokushi' not in ids(ENGINE.evaluate(board(discards=disc)))


# ---------- R5 七对子（新门槛≥6对）----------
def test_R5_chiitoi():
    disc = [[], ['1m','1m','2m','2m','3p','3p','4s','4s','E','E','S','S'], [], []]
    assert 'R5_chiitoi' in ids(ENGINE.evaluate(board(discards=disc)))


def test_R5_no_trigger_with_five_pairs():
    disc = [[], ['1m','1m','2m','2m','3p','3p','4s','4s','E','E'], [], []]
    assert 'R5_chiitoi' not in ids(ENGINE.evaluate(board(discards=disc)))


# ---------- R7/R8 立直 ----------
def test_R7_multi_reach_and_R8_late():
    w = ENGINE.evaluate(board(reach=[False, True, True, False], turn=13))
    assert 'R7_multi_reach' in ids(w)
    assert 'R8_late_reach' in ids(w)


def test_R8_no_trigger_before_turn_12():
    w = ENGINE.evaluate(board(reach=[False, True, False, False], turn=8))
    assert 'R8_late_reach' not in ids(w)


# ---------- 引擎通用 ----------
def test_engine_disabled_returns_empty():
    assert WarningEngine(enabled=False).evaluate(board(reach=[False,True,True,False])) == []


def test_confidence_capped_conservative():
    """置信度不应虚高：清一色≤0.75、国士≤0.65。"""
    disc = [[], ['1p','2p','3p','4p','5p','6p'], [], []]
    g = infer_opponent(board(discards=disc), 1)
    for guess in g:
        if guess['yaku'] in ('清一色', '混一色'):
            assert guess['confidence'] <= 0.75 + 1e-9


def test_hud_lines_are_one_line_each():
    w = ENGINE.evaluate(board(reach=[False,True,True,False]))
    lines = WarningEngine.to_hud_lines(w, 4)
    assert len(lines) <= 4
    assert all('\n' not in line for line in lines)


def test_detail_lines_contain_reason():
    melds = [[], [], [meld(['1p','2p','3p']), meld(['5p','6p','7p']),
                      meld(['2s','3s','4s'])], []]
    w = ENGINE.evaluate(board(melds=melds))
    r1 = next(x for x in w if x.rule_id == 'R1_melds_low_tiles')
    text = '\n'.join(r1.detail_lines())
    assert '原因' in text and '副露' in text


def test_seat_names():
    assert SEAT_NAMES == ['东', '南', '西', '北']


# ---------- 回归：tiles 为 set 时不得崩溃 ----------
def test_dora_guess_tiles_is_list_and_detail_safe():
    """宝牌猜测的 tiles 必须是 list；R6 详情与威胁摘要都不能抛 TypeError。

    历史 bug：_dora_next_tiles 返回 set，直接进 guess['tiles']，
    detail_lines() 的 self.tiles[:12] 抛 'set' object is not subscriptable。
    """
    from game.warning_rules import Warning, WarningEngine
    b = board(dora_indicators=['3m'], discards=[[], ['4m', '4m', '5p'], [], []])
    guesses = infer_opponent(b, 1)
    dora_guess = next((g for g in guesses if g['yaku'].startswith('宝牌')), None)
    assert dora_guess is not None
    assert isinstance(dora_guess['tiles'], list)
    assert dora_guess['tiles'] == ['4m']

    all_warnings = WarningEngine().evaluate(b)
    r6 = next((w for w in all_warnings if w.rule_id == 'R6_dora_heavy'), None)
    assert r6 is not None
    assert isinstance(r6.tiles, list)
    # 关键：不抛 TypeError（旧实现会在此崩溃）
    text = '\n'.join(r6.detail_lines())
    assert '高危牌' in text and '4m' in text
    # seat_threats 同样不能崩，且 tiles 必须是 list
    threats = WarningEngine.seat_threats(b, all_warnings)
    assert all(isinstance(t['tiles'], list) for t in threats)


def test_warning_coerces_set_tiles_in_post_init():
    """即使生产者误传 set，Warning 也应在构造时归一为 list。"""
    from game.warning_rules import Warning
    w = Warning('X', 'warn', 1, 't', 'r',
                tiles={'4m', '5m'},
                guesses=[{'yaku': '宝牌', 'confidence': 0.3, 'tiles': {'4m'}}])
    assert isinstance(w.tiles, list) and w.tiles == ['4m', '5m']
    assert isinstance(w.guesses[0]['tiles'], list)
    text = '\n'.join(w.detail_lines())
    assert '4m' in text
