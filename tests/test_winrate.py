"""game/winrate.py 单元测试：单调性、安全默认、不读对手手牌。"""
from game import analyzer as A
from game import winrate as W
from game.warning_rules import BoardView


def _board(*, shanten=0, ukeire=20, turn=2, furiten=False,
           scores=None, reach=None, seat=0, hand=None):
    hand = hand or ['1m','2m','3m','4m','5m','6m','7m','8m','9m','1p','2p','3p','4p']
    return BoardView(
        seat=seat, turn=turn,
        discards=[[] for _ in range(4)],
        melds=[[] for _ in range(4)],
        reach=reach or [False]*4,
        dora_indicators=[],
        scores=scores or [25000]*4,
        my_hand34=A.tiles_to_34(hand),
        my_shanten=shanten, my_ukeire=ukeire, furiten=furiten,
    )


def test_agari_monotonic_in_shanten_ukeire_turn():
    b_good = _board(shanten=0, ukeire=30, turn=2)
    b_bad = _board(shanten=3, ukeire=2, turn=12)
    assert W.estimate_agari(b_good) > W.estimate_agari(b_bad)

    b_few = _board(shanten=0, ukeire=2, turn=2)
    assert W.estimate_agari(b_good) > W.estimate_agari(b_few)

    b_late = _board(shanten=0, ukeire=30, turn=15)
    assert W.estimate_agari(b_good) > W.estimate_agari(b_late)


def test_furiten_and_reach_lower_agari():
    base = W.estimate_agari(_board(shanten=0, ukeire=20))
    furiten = W.estimate_agari(_board(shanten=0, ukeire=20, furiten=True))
    reached = W.estimate_agari(_board(shanten=0, ukeire=20, reach=[False, True, True, False]))
    assert furiten < base
    assert reached < base


def test_dealing_risk_no_reach_is_low():
    b = _board(reach=[False]*4)
    assert W.estimate_dealing_risk(b) <= 0.02
    assert W.estimate_dealing_risk(b, '5m') <= 0.02


def test_dealing_risk_rises_with_reach_and_danger():
    b_safe = _board(reach=[False, True, False, False])
    # 对手立直后打现物 vs 危险牌（构造：对手牌河含 5m -> 现物）
    b_safe.discards[1] = ['5m']
    safe = W.estimate_dealing_risk(b_safe, '5m')
    danger = W.estimate_dealing_risk(b_safe, '9s')
    assert danger > safe
    assert 0 <= danger <= 0.6


def test_placement_sums_to_one_and_favors_leader():
    lead = W.estimate_placement(_board(scores=[60000, 20000, 15000, 5000]),
                                simulations=300, seed=42)
    behind = W.estimate_placement(_board(scores=[5000, 20000, 15000, 60000]),
                                  simulations=300, seed=42)
    assert abs(sum(lead) - 1.0) < 0.01
    assert lead[0] > behind[0]
    assert behind[3] > lead[3]


def test_winrate_estimate_safe_defaults():
    assert W.winrate_estimate(None) is None
    empty = BoardView(seat=0, turn=1, discards=[[] for _ in range(4)],
                      melds=[[] for _ in range(4)], reach=[False]*4,
                      dora_indicators=[], scores=[25000]*4)
    assert W.winrate_estimate(empty) is None


def test_winrate_estimate_fields_and_format():
    r = W.winrate_estimate(_board(), kyoku=1, simulations=200, seed=1)
    assert r is not None
    assert 0 <= r['agari_prob'] <= 1
    assert 0 <= r['dealing_risk'] <= 1
    assert len(r['placement_probs']) == 4
    assert abs(sum(r['placement_probs']) - 1.0) < 0.01
    line = W.format_winrate_line(r)
    assert '和牌' in line and '顺位' in line
    assert W.format_winrate_line(None) is None


def test_no_opponent_hand_used():
    """BoardView 接口本身不含对手手牌；结果只依赖公开字段。"""
    import dataclasses
    fields = {f.name for f in dataclasses.fields(BoardView)}
    assert 'opponent_hands' not in fields
    assert 'tehais' not in fields
