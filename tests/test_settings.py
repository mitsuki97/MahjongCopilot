"""common/settings.py 单元测试：默认值、校验器、读写往返。"""
import json
from common.settings import Settings, HUD_STYLES, HUD_THEMES


def test_defaults(settings_tmp):
    s = settings_tmp
    assert s.hud_style == 'card'
    assert s.hud_theme in HUD_THEMES
    assert s.hud_data_mode == 'realtime'
    assert s.enable_mitm is True
    assert s.enable_warning_engine is True
    assert s.enable_replay is True


def test_validators(settings_tmp):
    s = settings_tmp
    assert s.valid_hud_style('card') and not s.valid_hud_style('bogus')
    assert s.valid_hud_theme('jade') and not s.valid_hud_theme('bogus')
    assert s.valid_hud_data_mode('off') and not s.valid_hud_data_mode('bogus')
    assert s.valid_bool(True) and not s.valid_bool(1)


def test_json_roundtrip(settings_tmp, monkeypatch, tmp_path):
    s = settings_tmp
    s.hud_style = 'pill'
    s.hud_theme = 'sakura'
    s.enable_mitm = False
    s.save_json()
    data = json.loads((tmp_path / 'settings.json').read_text(encoding='utf-8'))
    assert data['hud_style'] == 'pill'
    assert data['hud_theme'] == 'sakura'
    assert data['enable_mitm'] is False


def test_invalid_value_falls_back_to_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'settings.json').write_text(
        json.dumps({'hud_style': 'INVALID', 'mitm_port': 999}), encoding='utf-8')
    s = Settings('settings.json')
    assert s.hud_style == 'card'
    assert s.mitm_port == 10999
