"""game/replay.py 单元测试：录制/读取/统计/容错。"""
import gzip, json
from game.replay import ReplayRecorder, ReplayStats, compute_stats


def test_record_load_roundtrip(tmp_replay_dir):
    rec = ReplayRecorder(folder=str(tmp_replay_dir))
    rec.start_game(seed='seed1')
    rec.append({'type': 'start_kyoku', 'scores': [25000]*4})
    rec.append({'type': 'dahai', 'actor': 0, 'pai': '1m'})
    path = rec.end_game()
    assert path and tmp_replay_dir.exists()

    events = ReplayRecorder().load_game(path)
    assert len(events) == 2
    assert events[0]['type'] == 'start_kyoku'


def test_atomic_write_no_tmp_left(tmp_replay_dir):
    rec = ReplayRecorder(folder=str(tmp_replay_dir))
    rec.start_game(seed='atomic')
    rec.append({'type': 'tsumo', 'actor': 0, 'pai': '2m'})
    rec.end_game()
    assert not list(tmp_replay_dir.glob('*.tmp'))


def test_list_games(tmp_replay_dir):
    rec = ReplayRecorder(folder=str(tmp_replay_dir))
    for i in range(2):
        rec.start_game(seed=f'g{i}')
        rec.append({'type': 'start_kyoku'})
        rec.end_game()
    assert len(rec.list_games()) == 2


def test_stats_basic(tmp_replay_dir):
    rec = ReplayRecorder(folder=str(tmp_replay_dir))
    rec.start_game(seed='s')
    rec.append({'type': 'start_kyoku'})
    rec.append({'type': 'dahai', 'actor': 0, 'pai': '1m'})
    rec.append({'type': 'hora', 'actor': 0, 'target': 2, 'deltas': [0,0,0,0]})
    rec.append({'type': 'ai_adoption', 'ai_recommend': '1m', 'actual': '1m', 'adopted': True})
    path = rec.end_game()

    st = compute_stats([path], seat=0)
    assert st['valid_games'] == 1
    assert st['win_rate'] == 1.0
    assert st['ai_adopt_rate'] == 1.0
    assert st['riichi_rate'] == 0.0


def test_stats_corrupt_file_skipped(tmp_replay_dir):
    tmp_replay_dir.mkdir(parents=True, exist_ok=True)
    bad = tmp_replay_dir / 'bad.json.gz'
    with gzip.open(bad, 'wb') as f:
        f.write(b'not json\n')
    st = compute_stats([str(bad)], seat=0)
    assert st['total_games'] == 1
    assert st['valid_games'] == 0
    assert st['avg_rank'] is None


def test_no_adoption_marker_returns_none(tmp_replay_dir):
    rec = ReplayRecorder(folder=str(tmp_replay_dir))
    rec.start_game()
    rec.append({'type': 'start_kyoku'})
    path = rec.end_game()
    assert compute_stats([path])['ai_adopt_rate'] is None


def test_is_game_msg_filter():
    from mitm import WSDataInterceptor
    assert WSDataInterceptor._is_game_msg(b'{"name":".lq.ActionPrototype"}')
    assert not WSDataInterceptor._is_game_msg(b'hello world')
