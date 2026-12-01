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
