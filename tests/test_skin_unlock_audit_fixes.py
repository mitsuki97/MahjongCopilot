"""皮肤解锁审计修复的回归测试。"""
import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, '.')

import pytest


@pytest.fixture(autouse=True)
def isolated_config():
    """每个测试用临时配置，避免污染项目根目录下的 skin_unlock_config.json。"""
    import game.skin_unlock as SU
    original = SU.SkinUnlock.__init__
    tmp = Path(tempfile.mkdtemp()) / 'cfg.json'

    def patched(self, *a, **kw):
        kw.setdefault('config_path', str(tmp))
        return original(self, *a, **kw)

    SU.SkinUnlock.__init__ = patched
    yield
    SU.SkinUnlock.__init__ = original

import liqi
from liqi_proto import liqi_pb2 as pb
from game.skin_unlock import SkinUnlock, DEFAULT_CHARACTER


def wrap_req(msg_id, method, req_pb):
    blocks = [
        {'id': 1, 'type': 'string', 'data': method.encode()},
        {'id': 2, 'type': 'string', 'data': req_pb.SerializeToString()},
    ]
    return b'\x02' + struct.pack('<H', msg_id) + liqi.toProtobuf(blocks)


def test_views_is_list_by_default():
    """views 必须是 list[dict]，不能是 dict（旧 bug 导致装扮保存后读不回）。"""
    s = SkinUnlock()
    assert isinstance(s.views, list)
    assert all(isinstance(v, dict) and 'index' in v for v in s.views)


def test_views_dict_migration():
    """旧版 dict 形态配置能迁移成 list。"""
    import tempfile
    from pathlib import Path
    cfg = Path(tempfile.mkdtemp()) / 'cfg.json'
    cfg.write_text(json.dumps({
        'views': {'0': [], '2': [{'slot': 5, 'item_id': 9, 'type': 1, 'item_id_list': []}]},
        'views_index': 2,
    }, ensure_ascii=False), encoding='utf-8')
    s = SkinUnlock(config_path=str(cfg))
    assert isinstance(s.views, list)
    assert s.views_index == 2
    assert any(v.get('index') == 2 and v.get('slots') for v in s.views)


def test_fake_request_without_contract_passes_through():
    """未收到登录响应、无 contract 时不伪装请求（避免空心跳掉线）。"""
    s = SkinUnlock()
    s.contract = ''
    req = pb.ReqChangeMainCharacter(character_id=200010)
    buf = wrap_req(1, '.lq.Lobby.changeMainCharacter', req)
    new, modified, drop = s.modify(buf, True, {})
    assert not modified and not drop and new == buf


def test_fake_request_with_contract_works():
    s = SkinUnlock()
    s.contract = b'valid-contract'
    req = pb.ReqChangeMainCharacter(character_id=200010)
    buf = wrap_req(1, '.lq.Lobby.changeMainCharacter', req)
    new, modified, drop = s.modify(buf, True, {})
    assert modified and not drop
    blocks = liqi.fromProtobuf(new[3:])
    assert blocks[0]['data'] == b'.lq.Lobby.loginBeat'
    assert s.character == 200010


def test_real_heartbeat_passes_through():
    """真实 loginBeat 原样放行，绝不伪造。"""
    s = SkinUnlock()
    s.contract = 'contract'
    req = pb.ReqLoginBeat(contract='real-heartbeat-contract')
    buf = wrap_req(1, '.lq.Lobby.loginBeat', req)
    new, modified, drop = s.modify(buf, True, {})
    assert not modified and not drop and new == buf
    assert s.contract == 'real-heartbeat-contract'   # 只提取 contract


def test_is_me_guard():
    """account_id 为 None 时不能把任何人误判成自己。"""
    s = SkinUnlock()
    s.account_id = None
    p = pb.ResAuthGame().players.add()   # account_id 默认 0
    assert s._is_me(p) is False
    s.account_id = 123
    assert s._is_me(p) is False
    p.account_id = 123
    assert s._is_me(p) is True


def test_other_player_keeps_own_skin():
    """其他玩家只补好感度，不改 charid/skin。"""
    s = SkinUnlock()
    s.account_id = 999
    d = pb.ResAuthGame()
    me = d.players.add(); me.account_id = 999
    me.character.charid = 200002; me.character.skin = 400201
    other = d.players.add(); other.account_id = 111
    other.character.charid = 200003; other.character.skin = 400301
    blocks = [{'id': 1, 'type': 'string', 'data': b''},
              {'id': 2, 'type': 'string', 'data': d.SerializeToString()}]
    s._unlock_players('.lq.FastTest.authGame', d.SerializeToString(), blocks)
    out = pb.ResAuthGame.FromString(blocks[1]['data'])
    assert out.players[0].character.charid == DEFAULT_CHARACTER   # 我：改成选定角色
    assert out.players[1].character.charid == 200003              # 对手：不变
    assert out.players[1].character.skin == 400301                # 对手皮肤：不变
    assert out.players[1].character.level == 5                    # 好感度仍补满


def test_bag_no_duplicate_items():
    """背包追加物品时不产生重复 item_id。"""
    s = SkinUnlock()
    bag = pb.ResBagInfo()
    bag.bag.items.add().item_id = 305001   # 服务端已有一个
    s._unlock_bag(bag.bag)
    ids = [it.item_id for it in bag.bag.items]
    assert len(ids) == len(set(ids)), 'duplicate item_id in bag'


def test_save_common_views_parses_flat_viewslot():
    """saveCommonViews.views 元素是裸 ViewSlot，必须正确解析（旧代码用 v.values 全丢）。"""
    s = SkinUnlock()
    req = pb.ReqSaveCommonViews()
    slot = req.views.add()
    slot.slot = 5; slot.item_id = 990001; slot.type = 1
    slot.item_id_list.extend([111, 222])
    req.save_index = 2
    req.is_use = 1
    import struct
    buf = b'\x02' + struct.pack('<H', 1) + liqi.toProtobuf([
        {'id': 1, 'type': 'string', 'data': b'.lq.Lobby.saveCommonViews'},
        {'id': 2, 'type': 'string', 'data': req.SerializeToString()},
    ])
    new, modified, _ = s.modify(buf, True, {})
    assert not modified   # 请求被放行只是先记录；有 contract 时才伪装
    # 关键：槽位被正确记录，而不是空
    page = next((v for v in s.views if v.get('index') == 2), None)
    assert page is not None and len(page['slots']) == 1
    assert page['slots'][0]['item_id'] == 990001
    assert page['slots'][0]['item_id_list'] == [111, 222]
    assert s.views_index == 2


def test_merge_views_keeps_server_list():
    """装扮合并：保留服务端全量列表，只覆盖当前页槽位。"""
    s = SkinUnlock()
    s.views = [{'index': 0, 'slots': [
        {'slot': 5, 'item_id': 777, 'type': 1, 'item_id_list': []}]}]
    s.views_index = 0
    d = pb.ResAllcommonViews()
    for idx in (0, 1):
        v = d.views.add(); v.index = idx
        v.values.add().item_id = 100 + idx   # 服务端每页的可选项
    s._merge_saved_views(d)
    assert len(d.views) == 2                       # 全量列表保留
    assert d.views[1].values[0].item_id == 101     # 其它页不变
    assert d.views[0].values[0].item_id == 777     # 当前页被覆盖为我的选择
    assert d.use == 0


def test_fetch_all_common_views_preserves_list():
    """fetchAllCommonViews 保留服务端全量列表，只改 use。"""
    s = SkinUnlock()
    s.views_index = 3
    d = pb.ResAllcommonViews()
    d.use = 0
    v = d.views.add(); v.index = 0
    v.values.add().item_id = 888888
    blocks = [{'id': 1, 'type': 'string', 'data': b''},
              {'id': 2, 'type': 'string', 'data': d.SerializeToString()}]
    res_map = {5: ('.lq.Lobby.fetchAllCommonViews', pb.ResAllcommonViews)}
    data = b'\x03' + struct.pack('<H', 5) + liqi.toProtobuf(blocks)
    new, modified, _ = s.modify(data, False, res_map)
    assert modified
    out_blocks = liqi.fromProtobuf(new[3:])
    out = pb.ResAllcommonViews.FromString(out_blocks[1]['data'])
    assert out.use == 3
    assert len(out.views) == 1                       # 服务端列表保留
    assert out.views[0].values[0].item_id == 888888


def test_auth_game_fills_player_views():
    """对局内装扮：必须把保存的 views 填进 PlayerGameInfo.views，
    否则大厅换了装扮、进对局仍显示旧的（用户实测报的问题）。"""
    s = SkinUnlock()
    s.account_id = 999
    s.views = [{'index': 0, 'slots': [
        {'slot': 5, 'item_id': 888888, 'type': 1, 'item_id_list': [111]}]}]
    s.views_index = 0

    d = pb.ResAuthGame()
    me = d.players.add(); me.account_id = 999
    other = d.players.add(); other.account_id = 111
    blocks = [{'id': 1, 'type': 'string', 'data': b''},
              {'id': 2, 'type': 'string', 'data': d.SerializeToString()}]
    s._unlock_players('.lq.FastTest.authGame', d.SerializeToString(), blocks)

    out = pb.ResAuthGame.FromString(blocks[1]['data'])
    # 我：views 被填充
    assert len(out.players[0].views) == 1
    assert out.players[0].views[0].slot == 5
    assert out.players[0].views[0].item_id == 888888
    assert list(out.players[0].views[0].item_id_list) == [111]
    # 对手：views 不动
    assert len(out.players[1].views) == 0
