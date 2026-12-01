"""四家威胁摘要（HUD 雷达/徽章数据源）单测。"""
from game.warning_rules import BoardView, WarningEngine, infer_opponent


def board(**kw):
    base = dict(seat=0, turn=8, discards=[[] for _ in range(4)],
                melds=[[] for _ in range(4)], reach=[False]*4,
                dora_indicators=['3m'], scores=[25000]*4)
    base.update(kw)
    return BoardView(**base)


def test_seat_threats_shape():
    w = WarningEngine().evaluate(board(reach=[False, True, False, False], turn=13))
    threats = WarningEngine.seat_threats(board(reach=[False, True, False, False], turn=13), w)
    assert len(threats) == 3
    assert {t['seat'] for t in threats} == {1, 2, 3}
    assert {t['name'] for t in threats} == {'南', '西', '北'}
    for t in threats:
        assert t['level'] in ('danger', 'warn', 'safe')
        assert 0 <= t['confidence'] <= 1
        assert isinstance(t['tiles'], list)


def test_seat_threats_danger_priority():
    melds = [[], [{'type': 'chi', 'tiles': ['1p','2p','3p'], 'called': '1p'} for _ in range(3)], [], []]
    disc = [[], ['1p','2p','3p','4p','5p','6p','7p'], [], []]
    b = board(melds=melds, discards=disc)
    w = WarningEngine().evaluate(b)
    threats = WarningEngine.seat_threats(b, w)
    p1 = next(t for t in threats if t['seat'] == 1)
    assert p1['level'] == 'danger'
    assert p1['yaku'], 'danger seat should have a yaku guess'


def test_no_threat_is_safe():
    b = board()
    threats = WarningEngine.seat_threats(b, [])
    assert all(t['level'] == 'safe' for t in threats)
