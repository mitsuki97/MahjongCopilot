"""全解锁改包单测：各响应字段正确填充 + 非目标消息原样通过。"""
import struct
import pytest

import liqi
from liqi_proto import liqi_pb2 as pb
from game.skin_unlock import SkinUnlock, DEFAULT_CHARACTER


@pytest.fixture
def unlocker(tmp_path):
    s = SkinUnlock(config_path=str(tmp_path / 'cfg.json'))
    assert s.is_available(), 'max_data.json missing'
    return s


def wrap_notify(method: str, proto) -> bytes:
    """构造 NOTIFY 帧: 0x01 + BaseMessage(method, data)。"""
    blocks = [
        {'id': 1, 'type': 'string', 'data': method.encode()},
        {'id': 2, 'type': 'string', 'data': proto.SerializeToString()},
    ]
    return b'\x01' + liqi.toProtobuf(blocks)


def wrap_res(msg_id: int, method: str, res_cls, proto) -> bytes:
    blocks = [
        {'id': 1, 'type': 'string', 'data': b''},
        {'id': 2, 'type': 'string', 'data': proto.SerializeToString()},
    ]
    return b'\x03' + struct.pack('<H', msg_id) + liqi.toProtobuf(blocks)


def test_default_skin(tmp_path):
    s = SkinUnlock(config_path=str(tmp_path / 'cfg.json'))
    assert s._skin_for(200001) == 400101   # MajsoulMax: '40'+'01'+'01'
    assert s.characters[DEFAULT_CHARACTER] == 400101


def test_all_default_skins_are_valid(tmp_path):
    """全部角色的默认皮肤 ID 必须在皮肤表内，否则客户端美术资源缺失→黑屏。"""
    s = SkinUnlock(config_path=str(tmp_path / 'cfg.json'))
    skins = {int(x) for x in s.max_data['skin']}
    for c in s.max_data['character']:
        assert s._skin_for(int(c)) in skins, f'invalid skin for character {c}'


def test_unlock_character_info(unlocker):
    info = pb.ResCharacterInfo()
    c = info.characters.add(); c.charid = 200001; c.level = 1
    buf = wrap_notify('.lq.NotifyAccountUpdate', pb.NotifyAccountUpdate())  # 占位
    # 直接走 RES 路径
    res_map = {7: ('.lq.Lobby.fetchCharacterInfo', pb.ResCharacterInfo)}
    data = wrap_res(7, '.lq.Lobby.fetchCharacterInfo', pb.ResCharacterInfo, info)
    new, modified, drop = unlocker.modify(data, False, res_map)
    assert modified and not drop
    blocks = liqi.fromProtobuf(new[3:])
    out = pb.ResCharacterInfo.FromString(blocks[1]['data'])
    assert len(out.characters) >= 100
    first = out.characters[0]
    assert first.level == 5 and first.is_upgraded
    assert 1 in first.rewarded_level and 5 in first.rewarded_level
    assert out.main_character_id == DEFAULT_CHARACTER


def test_unlock_bag_adds_all_items(unlocker):
    bag = pb.ResBagInfo()
    it = bag.bag.items.add(); it.item_id = 999999; it.stack = 3
    res_map = {8: ('.lq.Lobby.fetchBagInfo', pb.ResBagInfo)}
    data = wrap_res(8, '.lq.Lobby.fetchBagInfo', pb.ResBagInfo, bag)
    new, modified, _ = unlocker.modify(data, False, res_map)
    assert modified
    blocks = liqi.fromProtobuf(new[3:])
    out = pb.ResBagInfo.FromString(blocks[1]['data'])
    ids = {i.item_id for i in out.bag.items}
    assert 305001 in ids          # max_data 里的物品
    assert 999999 in ids          # 保留自己的物品


def test_unlock_titles(unlocker):
    t = pb.ResTitleList()
    res_map = {9: ('.lq.Lobby.fetchTitleList', pb.ResTitleList)}
    data = wrap_res(9, '.lq.Lobby.fetchTitleList', pb.ResTitleList, t)
    new, modified, _ = unlocker.modify(data, False, res_map)
    assert modified
    blocks = liqi.fromProtobuf(new[3:])
    out = pb.ResTitleList.FromString(blocks[1]['data'])
    assert len(out.title_list) >= 100


def test_non_target_message_untouched(unlocker):
    """非目标响应原样通过。"""
    t = pb.ResServerTime()
    res_map = {10: ('.lq.Lobby.fetchServerTime', pb.ResServerTime)}
    data = wrap_res(10, '.lq.Lobby.fetchServerTime', pb.ResServerTime, t)
    new, modified, drop = unlocker.modify(data, False, res_map)
    assert not modified and not drop and new == data


def test_notify_account_update_with_character_dropped(unlocker):
    """带 character 更新的推送会覆盖本地解锁，应被丢弃。"""
    data = pb.NotifyAccountUpdate()
    data.update.character.skins.append(400101)   # 标记 character 字段存在
    buf = wrap_notify('.lq.NotifyAccountUpdate', data)
    new, modified, drop = unlocker.modify(buf, False, {})
    assert drop and not modified


def test_notify_account_update_without_character_kept(unlocker):
    """不带 character 的账号更新（金币/任务等）必须保留，不能整包丢弃。"""
    data = pb.NotifyAccountUpdate()   # 无 character 字段
    buf = wrap_notify('.lq.NotifyAccountUpdate', data)
    new, modified, drop = unlocker.modify(buf, False, {})
    assert not drop and not modified and new == buf
