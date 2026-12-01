"""game/warning_rules.py 单元测试：8 条防御规则 + 候选役种推断。"""
from game.warning_rules import BoardView, WarningEngine, infer_opponent, SEAT_NAMES


def board(**kw):
    base = dict(seat=0, turn=5, discards=[[] for _ in range(4)],
                melds=[[] for _ in range(4)], reach=[False]*4,
                dora_indicators=['3m'], scores=[25000]*4)
    base.update(kw)
    return BoardView(**base)


ENGINE = WarningEngine()


def ids(warnings):
    return {w.rule_id for w in warnings}


def test_R1_melds_low_tiles():
    melds = [[], [], [
        {'type':'chi','tiles':['1p','2p','3p'],'called':'1p'},
        {'type':'pon','tiles':['5p','5p','5p'],'called':'5p'},
    ], []]
    w = ENGINE.evaluate(board(melds=melds))
    assert 'R1_melds_low_tiles' in ids(w)
    r1 = next(x for x in w if x.rule_id == 'R1_melds_low_tiles')
    assert '仅余7张' in r1.title   # 13 - 3*2 = 7


def test_R1_no_false_positive_with_one_meld():
    melds = [[], [{'type':'chi','tiles':['1m','2m','3m'],'called':'1m'}], [], []]
    assert 'R1_melds_low_tiles' not in ids(ENGINE.evaluate(board(melds=melds)))


def test_R2_chinitsu():
    disc = [[], ['1p','2p','3p','4p','5p','6p','7p','8p'], [], []]
    w = ENGINE.evaluate(board(discards=disc))
    assert 'R2_chinitsu' in ids(w)


def test_R3_yakuhai_pon():
    melds = [[], [{'type':'pon','tiles':['P','P','P'],'called':'P'}], [], []]
    w = ENGINE.evaluate(board(melds=melds))
    assert 'R3_yakuhai_pon' in ids(w)
    assert next(x for x in w if x.rule_id == 'R3_yakuhai_pon').tiles == ['P']


def test_R4_kokushi():
    disc = [[], ['E','S','W','N','P','F','C'], [], []]
    w = ENGINE.evaluate(board(discards=disc))
    assert 'R4_kokushi' in ids(w)


def test_R7_multi_reach_and_R8_late():
    w = ENGINE.evaluate(board(reach=[False, True, True, False], turn=12))
    assert 'R7_multi_reach' in ids(w)
    assert 'R8_late_reach' in ids(w)


def test_engine_disabled_returns_empty():
    assert WarningEngine(enabled=False).evaluate(board(reach=[False,True,True,False])) == []


def test_infer_opponent_confidence_sorted():
    g = infer_opponent(board(discards=[[], ['1p','2p','3p','4p','5p','6p','P','7p'], [], []]), 1)
    assert g == sorted(g, key=lambda x: -x['confidence'])
    assert all(0 <= x['confidence'] <= 1 for x in g)


def test_hud_lines_are_one_line_each():
    w = ENGINE.evaluate(board(reach=[False,True,True,False]))
    lines = WarningEngine.to_hud_lines(w, 4)
    assert len(lines) <= 4
    assert all('\n' not in line for line in lines)


def test_detail_lines_contain_reason():
    w = ENGINE.evaluate(board(melds=[[], [], [
        {'type':'chi','tiles':['1p','2p','3p'],'called':'1p'},
        {'type':'pon','tiles':['5p','5p','5p'],'called':'5p'},
    ], []]))
    r1 = next(x for x in w if x.rule_id == 'R1_melds_low_tiles')
    text = '\n'.join(r1.detail_lines())
    assert '原因' in text and '副露' in text


def test_seat_names():
    assert SEAT_NAMES == ['东', '南', '西', '北']
