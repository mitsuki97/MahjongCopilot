"""皮肤选择持久化：关程序后重开仍保留所选角色/皮肤/称号。"""
import sys
sys.path.insert(0, '.')

import game.skin_unlock as SU


def test_skin_choice_survives_restart(tmp_path):
    cfg = tmp_path / 'skin_cfg.json'

    # 第一次运行：用户选了角色 200010、皮肤 400107、称号 123
    s1 = SU.SkinUnlock(config_path=str(cfg))
    s1.character = 200010
    s1.characters[200001] = 400107
    s1.title = 123
    s1.save_config()

    # 关闭程序后重开：新建实例应读回配置，而不是重置默认
    s2 = SU.SkinUnlock(config_path=str(cfg))
    assert s2.character == 200010
    assert s2.characters[200001] == 400107
    assert s2.title == 123


def test_default_when_no_config(tmp_path):
    s = SU.SkinUnlock(config_path=str(tmp_path / 'missing.json'))
    assert s.character == SU.DEFAULT_CHARACTER


def test_views_survive_restart(tmp_path):
    """装扮（手的样式等槽位）选择关闭程序后保留。"""
    cfg = tmp_path / 'skin_cfg.json'
    s1 = SU.SkinUnlock(config_path=str(cfg))
    s1.views = [{'index': 0, 'slots': [
        {'slot': 5, 'item_id': 990001, 'type': 1, 'item_id_list': [111, 222]}]}]
    s1.views_index = 0
    s1.save_config()

    s2 = SU.SkinUnlock(config_path=str(cfg))
    assert s2.views == s1.views
    assert s2.views_index == 0
    # 且能填回协议消息
    from liqi_proto import liqi_pb2 as pb
    d = pb.ResFetchInfo.FromString(b'')
    s2._unlock_views(d)
    assert len(d.all_common_views.views) == 1
    assert d.all_common_views.views[0].values[0].item_id == 990001
