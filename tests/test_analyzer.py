"""game/analyzer.py 单元测试：向听/进张/花色/危险/倍率。"""
import pytest
from game import analyzer as A
from common.mj_helper import MJAI_TILES_34


def test_tiles_to_34_red_normalization():
    a = A.tiles_to_34(['5mr', '1m', 'E'])
    assert a[4] == 1      # 5mr -> 5m (idx 4)
    assert a[0] == 1
    assert a[27] == 1     # E


def test_shanten_known_hands():
    # 与 riichi.PlayerState.shanten 对照过的典型牌型
    assert A.shanten(A.tiles_to_34(['1m','2m','3m','4m','5m','6m','7m','8m','9m','1p','2p','3p','4p'])) == 0
    assert A.shanten(A.tiles_to_34(['1m','3m','5m','7m','9m','1p','3p','5p','7p','9p','1s','3s','5s'])) == 4
    assert A.shanten(A.tiles_to_34(['E','E','S','S','W','W','N','N','P','P','F','F','C'])) == 0  # 七对


def test_shanten_matches_riichi_on_samples():
    """抽样对照真实 riichi 库的向听数（若无模型则跳过）。"""
    import json
    riichi = pytest.importorskip('riichi')
    try:
        from bot.local.engine import get_engine
        root = __import__('pathlib').Path(__file__).resolve().parent.parent
        eng = get_engine(str(root / 'models' / 'mortal_official.pth'))
    except Exception:
        pytest.skip('model not available for cross-check')
    hands = [
        ['1m','2m','3m','4m','5m','6m','7m','8m','9m','1p','2p','3p','4p'],
        ['1m','3m','5m','7m','9m','1p','3p','5p','7p','9p','1s','3s','5s'],
        ['1m','1m','2m','3m','4m','5m','6m','7m','8m','9m','1p','2p','3p'],
    ]
    for tiles in hands:
        tehais = [tiles, ['?']*13, ['?']*13, ['?']*13]
        bot = riichi.mjai.Bot(eng, 0)
        bot.react(json.dumps({'type':'start_kyoku','bakaze':'E','dora_marker':'3m',
                              'kyoku':1,'honba':0,'kyotaku':0,'oya':0,
                              'scores':[25000]*4,'tehais':tehais}))
        assert A.shanten(A.tiles_to_34(tiles)) == bot.state.shanten


def test_ukeire_positive(sample_hand):
    h34 = A.tiles_to_34(sample_hand)
    r = A.ukeire(h34, list(h34))
    assert r['shanten'] == 0
    assert r['ukeire'] > 0
    assert all(remain > 0 for _, remain in r['tiles'])


def test_best_discards_returns_top(sample_hand):
    h14 = A.tiles_to_34(sample_hand + ['5p'])
    best = A.best_discards(h14, list(h14), top=3)
    assert len(best) <= 3
    assert all('discard' in b and 'ukeire' in b for b in best)


def test_suit_warning_chinitsu():
    disc = [set(), set(), {'1p','2p','3p','4p','5p','6p','7p'}, set()]
    w = A.suit_warning(disc, seat=0)
    assert w and w[0]['seat'] == 2 and w[0]['suit'] == '饼'
    assert w[0]['type'] == '清一色倾向'


def test_danger_level_genbuttu_safe():
    disc = [set(), set(), {'5p'}, set()]
    d = A.danger_level('5p', disc, [False, False, True, False], 0)
    assert d['level'] == 'safe' and '现物' in d['tags']


def test_danger_level_no_reach_is_safe():
    d = A.danger_level('1m', [set() for _ in range(4)], [False]*4, 0)
    assert d['level'] == 'safe'


def test_score_estimate_returns_range(sample_hand):
    sc = A.score_estimate(A.tiles_to_34(sample_hand), [], ['3m'])
    assert 'estimate' in sc and '点' in sc['estimate']
    assert isinstance(sc['roles'], list)


def test_all_34_tiles_indexable():
    for t in MJAI_TILES_34:
        if t == '?':
            continue
        assert A.TILE_IDX[t] >= 0
