"""本轮 4 项修复的回归测试：方位 / 快速模式 / 角色charid / 表情。"""
import struct
import pytest

import liqi
from liqi_proto import liqi_pb2 as pb
from game.warning_rules import (
    relative_seat, wind_of, BoardView, WarningEngine,
)
from game.skin_unlock import SkinUnlock, DEFAULT_CHARACTER


# ---------- 方位 ----------
@pytest.mark.parametrize('my', range(4))
def test_relative_seat_mapping(my):
    got = [relative_seat(a, my) for a in range(4)]
    # 麻将顺序：我 -> 下家(1) -> 对家(2) -> 上家(3)，逆时针
    expect = [(a - my) % 4 for a in range(4)]
    assert got == expect
    assert got[my] == 0


@pytest.mark.parametrize('oya', range(4))
def test_wind_of(oya):
    assert wind_of(oya, oya) == '东'
    assert wind_of((oya + 1) % 4, oya) == '南'
    assert wind_of((oya + 2) % 4, oya) == '西'
    assert wind_of((oya + 3) % 4, oya) == '北'


def test_seat_threats_has_relative_info():
    b = BoardView(seat=2, turn=6, discards=[[] for _ in range(4)],
                  melds=[[] for _ in range(4)], reach=[False]*4,
                  dora_indicators=['3m'], scores=[25000]*4, oya=0)
    threats = WarningEngine.seat_threats(b, [])
    assert {t['rel_name'] for t in threats} == {'下家', '对家', '上家'}
    # seat 0 是庄家(东)，相对 seat=2 是对家(rel=2)
    p0 = next(t for t in threats if t['seat'] == 0)
    assert p0['rel'] == 2 and p0['wind'] == '东'

def test_badge_positions_use_relative():
    """座位徽章坐标按相对位置，不随绝对座位乱跑。"""
    from game import hud_style as HS
    b1 = BoardView(seat=0, turn=6, discards=[[] for _ in range(4)],
                   melds=[[] for _ in range(4)], reach=[False]*4,
                   dora_indicators=[], scores=[25000]*4, oya=0)
    b2 = BoardView(seat=2, turn=6, discards=[[] for _ in range(4)],
                   melds=[[] for _ in range(4)], reach=[False]*4,
                   dora_indicators=[], scores=[25000]*4, oya=0)
    eng = WarningEngine()
    w1 = eng.evaluate(b1); w2 = eng.evaluate(b2)
    t1 = WarningEngine.seat_threats(b1, w1); t2 = WarningEngine.seat_threats(b2, w2)
    # 同样的绝对座位 p=1：seat=0 时是下家(rel=1)，seat=2 时是上家(rel=3)
    p1a = next(t for t in t1 if t['seat'] == 1)
    p1b = next(t for t in t2 if t['seat'] == 1)
    assert p1a['rel'] == 1 and p1b['rel'] == 3
    assert HS.SEAT_BADGE_POS[p1a['rel']][0] > HS.SEAT_BADGE_POS[p1b['rel']][0]


# ---------- 快速模式 ----------
def test_fast_mode_fewer_skins():
    full = SkinUnlock(fast_mode=False)
    fast = SkinUnlock(fast_mode=True)
    info_full = pb.ResFetchInfo(); info_fast = pb.ResFetchInfo()
    full._unlock_character_info(info_full.character_info)
    fast._unlock_character_info(info_fast.character_info)
    assert len(info_full.character_info.skins) >= 400
    assert len(info_fast.character_info.skins) <= 122
    assert len(info_full.character_info.characters) == len(info_fast.character_info.characters)


def test_fast_mode_fewer_bag_items():
    """快速模式：保留全部装扮物品(item)，只砍加载图(loading_image)。

    历史 bug：早期版本连 item 一起砍，导致装扮界面空空如也、无法切换。
    """
    full = SkinUnlock(fast_mode=False)
    fast = SkinUnlock(fast_mode=True)
    bag_full = pb.ResBagInfo(); bag_fast = pb.ResBagInfo()
    full._unlock_bag(bag_full.bag); fast._unlock_bag(bag_fast.bag)

    item_ids = {int(x) for x in fast.max_data['item']}
    loading_ids = {int(x) for x in fast.max_data['loading_image']}
    fast_ids = {it.item_id for it in bag_fast.bag.items}
    full_ids = {it.item_id for it in bag_full.bag.items}

    # 装扮物品必须全在（否则装扮界面无法使用）
    assert item_ids.issubset(fast_ids), 'fast mode must keep ALL item ids'
    # 加载图被裁减
    assert len(fast_ids & loading_ids) <= 5
    # 全量模式两者都有
    assert item_ids.issubset(full_ids) and loading_ids.issubset(full_ids)
    # 快速模式确实更少
    assert len(fast_ids) < len(full_ids)


# ---------- 表情 ----------
def test_emoji_unlock_off_by_default():
    s = SkinUnlock(emoji_unlock=False)
    c = pb.ResFetchInfo().character_info.characters.add()
    s._fill_character(c, 200001)
    assert len(c.extra_emoji) == 0


def test_emoji_unlock_on():
    s = SkinUnlock(emoji_unlock=True)
    c = pb.ResFetchInfo().character_info.characters.add()
    s._fill_character(c, 200001)
    expected = s.max_data['emoji']['200001']
    assert list(c.extra_emoji) == expected


# ---------- 游戏内角色 charid ----------
def test_auth_game_changes_my_charid_only(tmp_path):
    s = SkinUnlock(config_path=str(tmp_path / 'cfg.json'))
    s.account_id = 18691681
    d = pb.ResAuthGame()
    me = d.players.add(); me.account_id = 18691681
    me.character.charid = 200002; me.avatar_id = 400201
    other = d.players.add(); other.account_id = 999; other.character.charid = 200003
    blocks = [{'id': 1, 'type': 'string', 'data': b''},
              {'id': 2, 'type': 'string', 'data': d.SerializeToString()}]
    changed = s._unlock_players('.lq.FastTest.authGame', d.SerializeToString(), blocks)
    assert changed
    out = pb.ResAuthGame.FromString(blocks[1]['data'])
    assert out.players[0].character.charid == DEFAULT_CHARACTER
    assert out.players[0].avatar_id == s._skin_for(DEFAULT_CHARACTER)
    assert out.players[1].character.charid == 200003  # 对手不变
