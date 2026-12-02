""" Bot Mortal Local """

from pathlib import Path
import threading

from common.utils import LocalModelException
from common.log_helper import LOGGER
# 注意：torch 引擎必须**延迟导入**（见 _create_engine_4p 的 torch 分支）。
# 否则即使用 onnx 后端，import bot_local 也会拉起 torch（1.2GB 依赖），
# 导致轻量打包（仅 onnxruntime）无法剥离 torch。
from bot.bot import BotMjai, GameMode


class BotMortalLocal(BotMjai):
    """ Mortal model based mjai bot"""
    def __init__(self, model_files:dict[GameMode, str], device:str='auto', backend:str='torch') -> None:
        """ params:
        model_files(dicty): model files for different modes {mode, file_path}
        device(str): 'auto', 'cpu' or 'cuda' — forwarded to the engines
        backend(str): 'torch' | 'onnx' | 'auto' — inference backend for 4p
        """
        super().__init__("Local Mortal Bot")   
        self._supported_modes: list[GameMode] = []  
        self.model_files = model_files
        self.device = device
        self.backend = backend
        self.used_backend:dict[GameMode, str] = {}
        self._engines:dict[GameMode, any] = {}
        for k,v in model_files.items():
            if not Path(v).exists() or not Path(v).is_file():
                # 允许 <=.pth> 配置但只有 .onnx 存在的情况
                if not (self._onnx_path_for(v) and Path(self._onnx_path_for(v)).is_file()):
                    LOGGER.warning("Cannot find model file for mode %s:%s", k,v)
                    continue
            if k == GameMode.MJ4P:
                engine = self._create_engine_4p(v)
                if engine is not None:
                    self._engines[k] = engine
            elif k == GameMode.MJ3P:
                # test import libraries for 3p
                try:
                    import libriichi3p
                    from bot.local.engine3p import get_engine as get_engine_3p
                    self._engines[k] = get_engine_3p(v, device)
                    self.used_backend[k] = 'torch'
                except Exception as e: # pylint: disable=broad-except
                    LOGGER.warning("Cannot create engine for mode %s: %s", k, e, exc_info=True)
        self._supported_modes = list(self._engines.keys())
        if not self._supported_modes:
            raise LocalModelException("No valid model files found")
        
        self.mjai_bot = None
        self.ignore_next_turn_self_reach:bool = False
        # thread lock for mjai.bot access
        # "mutable borrow" issue when running multiple methods at the same time
        # RLock（可重入）：react_batch() 持锁后会调用 self.react()，普通 Lock 会自锁死锁。
        self.lock = threading.RLock()

    @staticmethod
    def _onnx_path_for(model_file: str) -> str | None:
        """由 .pth 路径推出同名 .onnx 路径。"""
        if not model_file:
            return None
        return str(Path(model_file).with_suffix('.onnx'))

    def _create_engine_4p(self, model_file: str):
        """按 backend 创建 4 麻引擎；任何失败都回退到 torch，保证不中断。"""
        want = (self.backend or 'torch').lower()
        if want == 'auto':
            onnx = self._onnx_path_for(model_file)
            want = 'onnx' if (onnx and Path(onnx).is_file()) else 'torch'

        if want == 'onnx':
            try:
                from bot.local.onnx_engine import get_onnx_engine
                engine = get_onnx_engine(model_file, self.device)
                self.used_backend[GameMode.MJ4P] = 'onnx'
                LOGGER.info('4P engine backend: onnx (%s)',
                            getattr(engine, 'model_path', model_file))
                return engine
            except Exception as e:
                LOGGER.warning('ONNX backend unavailable, falling back to torch: %s', e)

        # torch 后端（原路径）。延迟导入：只有真的要用 torch 时才拉 1.2GB 依赖。
        try:
            from bot.local.engine import get_engine
            engine = get_engine(model_file, self.device)
            self.used_backend[GameMode.MJ4P] = 'torch'
            LOGGER.info('4P engine backend: torch (%s)', model_file)
            return engine
        except Exception as e:
            LOGGER.warning('Cannot create engine for mode %s: %s', GameMode.MJ4P, e, exc_info=True)
            return None
    
    @property 
    def supported_modes(self) -> list[GameMode]:
        return self._supported_modes
    
    
    def _get_engine(self, mode: GameMode):
        return self._engines.get(mode, None)

    def react(self, input_msg:dict) -> dict | None:
        """ Serialize access to the underlying mjai bot (mutable borrow guard)."""
        with self.lock:
            return super().react(input_msg)

    def react_batch(self, input_list:list[dict]) -> dict | None:
        """ Serialize batched access to the underlying mjai bot."""
        with self.lock:
            return super().react_batch(input_list)
    