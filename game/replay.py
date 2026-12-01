"""牌谱落盘与复盘统计。

把对局过程中的 mjai / liqi 事件按局保存到项目 ``replays/`` 目录，
每个文件是一个 gzip 压缩的 JSONL（每行一个 JSON 事件，扩展名 .json.gz）。
同时提供复盘统计：总局数、平均顺位、和了率、放铳率、立直率、AI 建议采纳率。

设计原则：
    1. 只依赖标准库 gzip/json/os 等，不引入新依赖；
    2. 事件先在内存累积，end_game 时一次性原子落盘（.tmp + os.replace）；
    3. 统计对损坏文件、缺失字段保持健壮，跳过坏文件并给默认值；
    4. AI 建议采纳率只在事件里带有「推荐牌 vs 实际打牌」标记时才统计，
       没有任何此类事件时返回 None（表示跳过该指标）。
"""
import gzip
import json
import os
import threading
import time

import common.utils as utils


REPLAY_FOLDER = 'replays'     # 项目根目录下的牌谱目录名


def _default_folder() -> str:
    """返回默认牌谱目录的绝对路径（复用 common.utils.sub_folder 的项目约定）。"""
    try:
        return str(utils.sub_folder(REPLAY_FOLDER))
    except Exception:  # pylint: disable=broad-except
        # 兜底：utils 不可用时退化为当前工作目录的相对路径
        return os.path.abspath(REPLAY_FOLDER)


def _safe_seed_text(seed) -> str:
    """把 seed 转成适合做文件名的安全字符串。"""
    if seed is None:
        return ''
    text = str(seed).strip()
    return ''.join(ch if (ch.isalnum() or ch in '-_') else '_' for ch in text)[:40]


class ReplayRecorder:
    """按局录制 mjai/liqi 事件流并落盘为 gzip JSONL 牌谱。

    典型用法（由 bot_manager 显式驱动对局边界）::

        recorder = ReplayRecorder()
        recorder.start_game(seed=12345)
        recorder.append({'type': 'start_kyoku', ...})
        ...
        path = recorder.end_game()      # 返回落盘文件路径

    所有方法有锁保护，可被 mitm 线程与主线程并发调用。
    """

    def __init__(self, folder: str = None):
        """
        params:
            folder(str): 牌谱目录；None 时使用项目根目录下的 replays/
        """
        self.folder = str(folder) if folder else _default_folder()
        os.makedirs(self.folder, exist_ok=True)
        self._lock = threading.RLock()
        self._events: list[dict] = []
        self._recording = False
        self._seed = None
        self._start_time = None
        self.last_path: str = None      # 最近一次 end_game 落盘的文件路径

    @property
    def is_recording(self) -> bool:
        """是否正在录制一局。"""
        with self._lock:
            return self._recording

    def start_game(self, seed=None) -> None:
        """开始新的一局：清空内存缓存，seed 仅用于生成文件名。"""
        with self._lock:
            self._events = []
            self._seed = seed
            self._start_time = time.time()
            self._recording = True
            self.last_path = None

    def append(self, event: dict) -> bool:
        """向当前局追加一个事件；未调用 start_game 时静默忽略。
        返回 True 表示事件已缓存。"""
        if not isinstance(event, dict):
            return False
        with self._lock:
            if not self._recording:
                return False
            self._events.append(event)
            return True

    def end_game(self) -> str | None:
        """结束当前局并一次性原子落盘；返回落盘路径，未录制时返回 None。
        落盘使用 .tmp 临时文件 + os.replace，避免写到一半留下损坏文件。"""
        with self._lock:
            if not self._recording:
                return None
            self._recording = False
            events = self._events
            self._events = []
            seed = self._seed
            start_time = self._start_time or time.time()

        # 文件名带时间戳、微秒与 seed，保证唯一且按时间可排序
        stamp = time.strftime('%Y%m%d_%H%M%S', time.localtime(start_time))
        micros = f'{int((start_time % 1) * 1_000_000):06d}'
        seed_text = _safe_seed_text(seed)
        name = f'{stamp}_{micros}' + (f'_{seed_text}' if seed_text else '') + '.json.gz'
        final_path = os.path.join(self.folder, name)
        tmp_path = final_path + '.tmp'

        try:
            # gzip 文本模式：UTF-8，每行一个 JSON 事件
            with gzip.open(tmp_path, 'wt', encoding='utf-8', newline='\n') as f:
                for event in events:
                    f.write(json.dumps(event, ensure_ascii=False, default=str) + '\n')
            os.replace(tmp_path, final_path)
        except Exception:  # pylint: disable=broad-except
            # 清理半成品，绝不留下 .tmp 垃圾
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise

        with self._lock:
            self.last_path = final_path
        return final_path

    def load_game(self, path: str) -> list[dict]:
        """读取一个 .json.gz 牌谱，返回事件 list。文件损坏时抛异常（由调用方处理）。"""
        with gzip.open(str(path), 'rt', encoding='utf-8') as f:
            return [json.loads(line) for line in f if line.strip()]

    def list_games(self) -> list[str]:
        """返回当前目录下所有可复盘文件（.json.gz）的绝对路径，按名称排序。"""
        try:
            names = os.listdir(self.folder)
        except OSError:
            return []
        return sorted(
            os.path.join(self.folder, n)
            for n in names
            if n.endswith('.json.gz') and not n.endswith('.tmp')
        )


# === 复盘统计 ===

_WIN_TYPES = ('hora', 'agari', 'hule', 'win')
_RIICHI_TYPES = ('reach', 'riichi')
_ADOPT_KEYS = ('ai_adopted', 'adopted', 'followed_ai', 'is_adopted')
_RECOMMEND_KEYS = ('ai_recommend', 'ai_recommendation', 'ai_suggestion',
                   'recommend', 'recommendation', 'suggest', 'suggestion')
_ACTUAL_KEYS = ('pai', 'tile', 'actual', 'actual_tile', 'discard', 'action')


def _norm_tile(value) -> str:
    """归一化牌码：去空白、转小写、去掉赤宝 'r' 后缀（5mr 视为 5m）。"""
    text = str(value).strip().lower()
    return text[:-1] if len(text) > 1 and text.endswith('r') else text


def _recommend_tile(value):
    """从推荐字段中提取推荐牌；支持 str / dict / list 三种常见形态。"""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in _ACTUAL_KEYS:
            if isinstance(value.get(key), str):
                return value[key]
        return None
    if isinstance(value, (list, tuple)) and value:
        return _recommend_tile(value[0])      # 列表时取首个（AI 首选）
    return None


def _adoption_of(event: dict) -> bool | None:
    """判断单个事件是否采纳 AI 建议；没有标记时返回 None（不参与统计）。"""
    if not isinstance(event, dict):
        return None

    # 显式布尔标记优先
    for key in _ADOPT_KEYS:
        if isinstance(event.get(key), bool):
            return event[key]

    # 推荐牌 vs 实际打牌
    recommend = None
    for key in _RECOMMEND_KEYS:
        if event.get(key) not in (None, ''):
            recommend = event[key]
            break
    if recommend is None:
        return None

    actual = None
    for key in _ACTUAL_KEYS:
        if event.get(key) not in (None, ''):
            actual = event[key]
            break
    rec_tile = _recommend_tile(recommend)
    if actual is None or rec_tile is None:
        return None
    return _norm_tile(rec_tile) == _norm_tile(actual)


def _actor_of(event: dict, seat: int) -> int:
    """取事件的操作者；缺失时按「本人」处理（单机助手日志的默认视角）。"""
    for key in ('actor', 'player', 'seat'):
        value = event.get(key)
        if isinstance(value, int):
            return value
    return seat


def _rank_of(events: list, seat: int) -> int | None:
    """从事件中提取本人顺位。支持显式 rank 字段、result 列表与 scores 列表。"""
    for event in events:
        if not isinstance(event, dict):
            continue
        for key in ('rank', 'placement', 'final_rank', 'position'):
            value = event.get(key)
            if isinstance(value, int) and 1 <= value <= 4:
                return value
        for key in ('result', 'results', 'ranking'):
            value = event.get(key)
            if isinstance(value, list):
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    item_seat = item.get('seat', item.get('player'))
                    if item_seat != seat:
                        continue
                    rank = item.get('rank', item.get('placement'))
                    if isinstance(rank, int) and 1 <= rank <= 4:
                        return rank
        for key in ('scores', 'final_scores', 'deltas'):
            value = event.get(key)
            if not isinstance(value, list) or len(value) <= seat:
                continue
            try:
                scores = [float(s) for s in value]
            except (TypeError, ValueError):
                continue
            mine = scores[seat]
            # 同分按座位号升序定序（与项目 parse_eval.py 一致）
            return 1 + sum(1 for i, s in enumerate(scores)
                           if s > mine or (s == mine and i < seat))
    return None


class ReplayStats:
    """对一批已落盘牌谱做复盘统计。

    用法::

        stats = ReplayStats(paths, seat=0).compute()
        # 或 stats = ReplayStats(seat=0).compute(paths)

    返回 dict 字段：
        total_games: 传入文件总数（含损坏文件）
        valid_games: 成功读取的文件数
        avg_rank: 平均顺位（无有效顺位数据时为 None）
        win_rate / deal_in_rate / riichi_rate: 和了率 / 放铳率 / 立直率（0~1）
        ai_adopt_rate: AI 建议采纳率（没有标记时为 None，表示跳过）
        以及 games_with_rank / win_games / deal_in_games / riichi_games /
        ai_samples / ai_adopted 等计数字段。
    """

    def __init__(self, paths: list[str] = None, seat: int = 0):
        """
        params:
            paths(list): 牌谱文件路径列表；None 时 compute 会扫描默认目录
            seat(int): 统计「本人」的座位号（0~3）
        """
        self.paths = list(paths) if paths is not None else None
        self.seat = seat

    def compute(self, paths: list[str] = None) -> dict:
        """执行统计；损坏文件直接跳过，缺失字段按 0 / None 处理。"""
        if paths is None:
            paths = self.paths
        if paths is None:
            paths = ReplayRecorder().list_games()

        total_games = len(paths)
        valid_games = 0
        rank_sum = 0
        games_with_rank = 0
        win_games = 0
        deal_in_games = 0
        riichi_games = 0
        ai_samples = 0
        ai_adopted = 0
        seat = self.seat

        for path in paths:
            try:
                events = ReplayRecorder().load_game(path)
            except Exception:  # pylint: disable=broad-except
                # 文件损坏 / 编码错误 / 不是 gzip：跳过该局
                continue
            if not isinstance(events, list):
                continue
            valid_games += 1

            rank = _rank_of(events, seat)
            if rank is not None:
                rank_sum += rank
                games_with_rank += 1

            won = False
            dealt_in = False
            riichi = False
            for event in events:
                if not isinstance(event, dict):
                    continue
                event_type = str(event.get('type', '')).lower()

                if event_type in _WIN_TYPES:
                    if _actor_of(event, seat) == seat:
                        won = True
                    else:
                        target = event.get('target', event.get('from', event.get('loser')))
                        if target == seat:
                            dealt_in = True

                if event_type in _RIICHI_TYPES and _actor_of(event, seat) == seat:
                    riichi = True

                adopted = _adoption_of(event)
                if adopted is not None:
                    ai_samples += 1
                    if adopted:
                        ai_adopted += 1

            if won:
                win_games += 1
            if dealt_in:
                deal_in_games += 1
            if riichi:
                riichi_games += 1

        return {
            'total_games': total_games,
            'valid_games': valid_games,
            'avg_rank': round(rank_sum / games_with_rank, 3) if games_with_rank else None,
            'games_with_rank': games_with_rank,
            'win_rate': (win_games / valid_games) if valid_games else 0.0,
            'deal_in_rate': (deal_in_games / valid_games) if valid_games else 0.0,
            'riichi_rate': (riichi_games / valid_games) if valid_games else 0.0,
            'ai_adopt_rate': (ai_adopted / ai_samples) if ai_samples else None,
            'win_games': win_games,
            'deal_in_games': deal_in_games,
            'riichi_games': riichi_games,
            'ai_samples': ai_samples,
            'ai_adopted': ai_adopted,
        }


def compute_stats(paths: list[str] = None, seat: int = 0) -> dict:
    """ReplayStats.compute 的便捷函数封装。"""
    return ReplayStats(paths=paths, seat=seat).compute()
