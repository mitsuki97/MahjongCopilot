"""雀魂全解锁（MITM 改包）：本地解锁角色/皮肤/装扮/称号/背包/好感度。

⚠️ 仅本地视觉生效，别人看不到；可能导致封号，默认关闭。
参考 MajsoulMax (https://github.com/Avenshy/MajsoulMax) 的协议字段语义，
使用本项目自己的 liqi.py / liqi_pb2 实现。

原理：拦截服务端发来的 liqi 响应，把角色/皮肤/装扮等字段填成全解锁，
再重新序列化发回客户端。客户端的"换皮肤/换称号"等请求会被伪装成 loginBeat
（游戏才不会卡住），配置记在本地。
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

from common.log_helper import LOGGER
import liqi
from liqi_proto import liqi_pb2 as pb

# 默认看板娘：一姬（与项目现有风格一致）
DEFAULT_CHARACTER = 200001
# 各角色默认皮肤：40 + 角色ID后3位 + 01（与 MajsoulMax 一致）
DEFAULT_SKIN = '40{}01'


def _default_skin(character_id: int) -> int:
    # 与 MajsoulMax 一致：'40' + str(c)[4:] + '01'
    # 例如 200001 -> '40'+'01'+'01' = 400101（皮肤表里的合法 ID）
    # 错误地取后3位会得到 4000101（不存在）-> 客户端美术资源缺失 -> 黑屏
    return int('40' + str(character_id)[4:] + '01')


class SkinUnlock:
    """全解锁改包器。持全量 ID 表与本地配置。"""

    def __init__(self, max_data_path: str | None = None,
                 fast_mode: bool = False, emoji_unlock: bool = False,
                 config_path: str | None = None):
        self.fast_mode = fast_mode
        self.emoji_unlock = emoji_unlock
        if max_data_path is None:
            max_data_path = str(Path(__file__).resolve().parent.parent / 'resources' / 'max_data.json')
        self.max_data = {}
        try:
            with open(max_data_path, encoding='utf-8') as f:
                self.max_data = json.load(f)
        except Exception as e:
            LOGGER.warning('max_data.json load failed: %s', e)
        # 配置文件：选择持久化（关闭程序后不丢）
        self.config_path = config_path or str(
            Path(__file__).resolve().parent.parent / 'skin_unlock_config.json')

        # 默认配置：全解锁 + 默认看板娘
        self.character = DEFAULT_CHARACTER
        self.characters: dict[int, int] = {}
        for c in self.max_data.get('character', []):
            self.characters[int(c)] = _default_skin(int(c))
        self.title = 0
        self.nickname = ''
        self.loading_image = []
        self.views = {i: [] for i in range(10)}
        self.views_index = 0
        self.emoji = False
        self.bianjietishi = False
        self.account_id = None
        self._load_config()

    def is_available(self) -> bool:
        return bool(self.max_data.get('character')) and hasattr(pb, 'ResFetchInfo')

    # ------------------------------------------------------------------
    # 配置持久化：选的角色/皮肤/称号关程序后保留
    # ------------------------------------------------------------------
    def _load_config(self):
        try:
            if not Path(self.config_path).exists():
                return
            with open(self.config_path, encoding='utf-8') as f:
                cfg = json.load(f)
            if isinstance(cfg.get('character'), int):
                self.character = cfg['character']
            chars = cfg.get('characters', {})
            if isinstance(chars, dict):
                for k, v in chars.items():
                    self.characters[int(k)] = int(v)
            if isinstance(cfg.get('title'), int):
                self.title = cfg['title']
            if isinstance(cfg.get('nickname'), str):
                self.nickname = cfg['nickname']
            if isinstance(cfg.get('loading_image'), list):
                self.loading_image = list(cfg['loading_image'])
            if isinstance(cfg.get('views_index'), int):
                self.views_index = cfg['views_index']
            if isinstance(cfg.get('views'), list):
                self.views = cfg['views']
            LOGGER.info('Skin unlock config loaded: character=%s, %d custom skins',
                        self.character, len(chars))
        except Exception as e:
            LOGGER.debug('skin unlock config load failed: %s', e)

    def save_config(self):
        """把当前选择写到磁盘（_remember_request 变更后调用）。"""
        try:
            cfg = {
                'character': self.character,
                'characters': {str(k): int(v) for k, v in self.characters.items()},
                'title': self.title,
                'nickname': self.nickname,
                'loading_image': self.loading_image,
                'views_index': self.views_index,
                'views': self.views,
            }
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(cfg, f, ensure_ascii=False)
        except Exception as e:
            LOGGER.debug('skin unlock config save failed: %s', e)

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    def modify(self, content: bytes, from_client: bool,
               res_type_map: dict) -> tuple[bytes, bool, bool]:
        """改一帧 WS 消息。
        returns: (new_content, modified, drop)
        res_type_map: LiqiProto.res_type（msg_id -> (method, res_pb_class)），由调用方维护。
        """
        if not content or not self.is_available():
            return content, False, False
        try:
            msg_type = liqi.MsgType(content[0])
            if msg_type == liqi.MsgType.NOTIFY:
                return self._modify_notify(content)
            if from_client:
                return self._modify_req(content, msg_type, res_type_map)
            return self._modify_res(content, msg_type, res_type_map)
        except Exception as e:
            LOGGER.debug('skin_unlock modify failed: %s', e)
            return content, False, False

    # ------------------------------------------------------------------
    # NOTIFY（服务端主动推送）
    # ------------------------------------------------------------------
    def _modify_notify(self, buf: bytes) -> tuple[bytes, bool, bool]:
        blocks = liqi.fromProtobuf(buf[1:])
        if len(blocks) < 2:
            return buf, False, False
        method = blocks[0]['data'].decode(errors='ignore')
        if method == '.lq.NotifyAccountUpdate':
            # 掉线重连时角色信息推送会覆盖本地解锁，直接丢弃
            return buf, False, True
        if method == '.lq.NotifyGameFinishRewardV2':
            # 结算奖励里角色经验清零，避免覆盖满级
            try:
                data = pb.NotifyGameFinishRewardV2.FromString(blocks[1]['data'])
                if hasattr(data, 'main_character'):
                    data.main_character.add = 0
                    data.main_character.exp = 0
                    data.main_character.level = 5
                blocks[1]['data'] = data.SerializeToString()
                return b'\x01' + liqi.toProtobuf(blocks), True, False
            except Exception:
                pass
        return buf, False, False

    # ------------------------------------------------------------------
    # REQ（客户端请求）：拦截换装请求，伪装成 loginBeat
    # ------------------------------------------------------------------
    def _modify_req(self, buf: bytes, msg_type, res_type_map: dict) -> tuple[bytes, bool, bool]:
        msg_id = struct.unpack('<H', buf[1:3])[0]
        blocks = liqi.fromProtobuf(buf[3:])
        if len(blocks) < 2:
            return buf, False, False
        method = blocks[0]['data'].decode(errors='ignore')
        fake_methods = {
            '.lq.Lobby.changeMainCharacter', '.lq.Lobby.changeCharacterSkin',
            '.lq.Lobby.addFinishedEnding', '.lq.Lobby.updateCharacterSort',
            '.lq.Lobby.useTitle', '.lq.Lobby.setLoadingImage',
            '.lq.Lobby.saveCommonViews', '.lq.Lobby.useCommonView',
            '.lq.Lobby.receiveCharacterRewards', '.lq.Lobby.setRandomCharacter',
        }
        if method not in fake_methods and method != '.lq.Lobby.loginBeat':
            return buf, False, False
        # 保存配置（尽力而为）
        self._remember_request(method, blocks[1]['data'])
        # 伪装为 loginBeat（带 contract），让客户端以为请求成功
        try:
            contract = getattr(self, 'contract', b'')
            fake = pb.ReqLoginBeat()
            fake.contract = contract
            new_blocks = [
                {'id': 1, 'type': 'string', 'data': b'.lq.Lobby.loginBeat'},
                {'id': 2, 'type': 'string', 'data': fake.SerializeToString()},
            ]
            return buf[:3] + liqi.toProtobuf(new_blocks), True, False
        except Exception:
            return buf, False, False

    def _remember_request(self, method: str, payload: bytes):
        try:
            if method == '.lq.Lobby.changeMainCharacter':
                d = pb.ReqChangeMainCharacter.FromString(payload)
                self.character = d.character_id
            elif method == '.lq.Lobby.changeCharacterSkin':
                d = pb.ReqChangeCharacterSkin.FromString(payload)
                self.characters[d.character_id] = d.skin
            elif method == '.lq.Lobby.useTitle':
                d = pb.ReqUseTitle.FromString(payload)
                self.title = d.title
            elif method == '.lq.Lobby.setLoadingImage':
                d = pb.ReqSetLoadingImage.FromString(payload)
                self.loading_image = list(d.images)
            elif method == '.lq.Lobby.saveCommonViews':
                # 装扮/手牌样式等槽位选择：记下每个 Views 里的 ViewSlot
                d = pb.ReqSaveCommonViews.FromString(payload)
                views = []
                for v in d.views:
                    slots = []
                    for s in v.values:
                        slots.append({'slot': s.slot, 'item_id': s.item_id,
                                      'type': s.type, 'item_id_list': list(s.item_id_list)})
                    views.append({'index': v.index, 'slots': slots})
                self.views = views
                self.views_index = getattr(d, 'save_index', self.views_index)
            elif method == '.lq.Lobby.useCommonView':
                d = pb.ReqUseCommonView.FromString(payload)
                self.views_index = d.index
            elif method == '.lq.Lobby.loginBeat':
                d = pb.ReqLoginBeat.FromString(payload)
                self.contract = d.contract
            # 选择类请求变更后落盘，关闭程序也不丢
            if method in ('.lq.Lobby.changeMainCharacter', '.lq.Lobby.changeCharacterSkin',
                          '.lq.Lobby.useTitle', '.lq.Lobby.setLoadingImage',
                          '.lq.Lobby.saveCommonViews', '.lq.Lobby.useCommonView'):
                self.save_config()
        except Exception as e:
            LOGGER.debug('remember request failed: %s', e)

    # ------------------------------------------------------------------
    # RES（服务端响应）
    # ------------------------------------------------------------------
    def _modify_res(self, buf: bytes, msg_type, res_type_map: dict) -> tuple[bytes, bool, bool]:
        msg_id = struct.unpack('<H', buf[1:3])[0]
        info = res_type_map.get(msg_id)
        if not info or not info[0]:
            return buf, False, False
        method, res_cls = info
        blocks = liqi.fromProtobuf(buf[3:])
        if len(blocks) < 2:
            return buf, False, False
        payload = blocks[1]['data']
        changed = False

        if method in ('.lq.Lobby.login', '.lq.Lobby.oauth2Login'):
            try:
                d = pb.ResLogin.FromString(payload)
                self.account_id = d.account_id
                self.contract = getattr(d, 'contract', b'')
                if hasattr(d, 'account'):
                    d.account.avatar_id = self._skin_for(self.character)
                    d.account.title = self.title
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchInfo':   # 网页版
            try:
                d = pb.ResFetchInfo.FromString(payload)
                self._unlock_character_info(d.character_info)
                self._unlock_bag(d.bag_info.bag)
                self._unlock_titles(d.title_list)
                self._unlock_views(d.all_common_views)
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchCharacterInfo':
            try:
                d = pb.ResCharacterInfo.FromString(payload)
                self._unlock_character_info(d)
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchBagInfo':
            try:
                d = pb.ResBagInfo.FromString(payload)
                self._unlock_bag(d.bag)
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchTitleList':
            try:
                d = pb.ResTitleList.FromString(payload)
                self._unlock_titles(d)
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchAllCommonViews':
            try:
                self._unlock_views_msg(pb.ResAllcommonViews, blocks)
                changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchAccountInfo':
            try:
                d = pb.ResAccountInfo.FromString(payload)
                if getattr(d.account, 'account_id', None) == self.account_id:
                    d.account.avatar_id = self._skin_for(self.character)
                    d.account.title = self.title
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method in ('.lq.Lobby.createRoom', '.lq.Lobby.fetchRoom', '.lq.FastTest.authGame'):
            changed = self._unlock_players(method, payload, blocks)

        if not changed:
            return buf, False, False
        return buf[:3] + liqi.toProtobuf(blocks), True, False

    # ------------------------------------------------------------------
    # 具体填充逻辑
    # ------------------------------------------------------------------
    def _skin_for(self, character_id: int) -> int:
        return self.characters.get(int(character_id), _default_skin(int(character_id)))

    def _fill_character(self, c, character_id: int):
        """把单个角色填满好感度（满级）+ 指定皮肤。"""
        c.charid = character_id
        c.exp = 0
        c.is_upgraded = True
        c.level = 5
        try:
            c.rewarded_level.extend([1, 2, 3, 4, 5])
        except Exception:
            pass
        try:
            c.skin = self._skin_for(character_id)
        except Exception:
            pass
        # 表情解锁（默认关闭）：填当前角色的专属表情。
        # 警告：别人看到的仍是其原角色表情，对局里发专属表情≈自爆卡车。
        if self.emoji_unlock:
            try:
                emojis = self.max_data.get('emoji', {}).get(str(character_id), [])
                if emojis:
                    c.extra_emoji.extend([int(x) for x in emojis])
            except Exception:
                pass

    def _unlock_character_info(self, info):
        """角色 + 皮肤 + 好感度 + 传记 全解锁。"""
        if not hasattr(info, 'characters'):
            return
        info.ClearField('characters')
        for cid in self.max_data.get('character', []):
            c = info.characters.add()
            self._fill_character(c, int(cid))
        if hasattr(info, 'skins'):
            info.ClearField('skins')
            if self.fast_mode:
                # 快速模式：每角色只保留 1 个默认皮肤（≤122个），
                # 避免首次进游戏拉 494 套美术资源导致长时间等待。
                seen = set()
                for sid in self.characters.values():
                    if sid not in seen:
                        seen.add(sid); info.skins.append(int(sid))
            else:
                info.skins.extend([int(x) for x in self.max_data.get('skin', [])])
        if hasattr(info, 'main_character_id'):
            info.main_character_id = self.character
        for field in ('hidden_characters', 'finished_endings', 'rewarded_endings', 'character_sort'):
            if hasattr(info, field):
                info.ClearField(field)
        endings = [int(x) for x in self.max_data.get('endings', [])]
        if hasattr(info, 'finished_endings'):
            info.finished_endings.extend(endings)
        if hasattr(info, 'rewarded_endings'):
            info.rewarded_endings.extend(endings)

    def _unlock_bag(self, bag):
        """背包塞入全物品 + 加载图。"""
        if not hasattr(bag, 'items'):
            return
        original = list(bag.items)
        bag.ClearField('items')
        for it in original:
            bag.items.add().CopyFrom(it)
        if self.fast_mode:
            # 快速模式：只补默认加载图（不塞 487 物品 + 269 图）
            for iid in self.max_data.get('loading_image', [])[:3]:
                it = bag.items.add(); it.item_id = int(iid); it.stack = 1
        else:
            for iid in self.max_data.get('item', []):
                it = bag.items.add(); it.item_id = int(iid); it.stack = 1
            for iid in self.max_data.get('loading_image', []):
                it = bag.items.add(); it.item_id = int(iid); it.stack = 1

    def _unlock_titles(self, d):
        if not hasattr(d, 'title_list'):
            return
        d.ClearField('title_list')
        d.title_list.extend([int(x) for x in self.max_data.get('title', [])])

    def _fill_views_msg(self, d):
        """把已保存的装扮（手的样式/立绘等槽位）填回协议消息。"""
        if not hasattr(d, 'views'):
            return
        d.ClearField('views')
        for v in self.views or []:
            if not isinstance(v, dict):
                continue
            vv = d.views.add()
            vv.index = int(v.get('index', 0))
            for s in v.get('slots', []):
                vs = vv.values.add()
                vs.slot = int(s.get('slot', 0))
                vs.item_id = int(s.get('item_id', 0))
                vs.type = int(s.get('type', 0))
                try:
                    vs.item_id_list.extend([int(x) for x in s.get('item_id_list', [])])
                except Exception:
                    pass
        if hasattr(d, 'use'):
            d.use = self.views_index

    def _unlock_views(self, d):
        if not hasattr(d, 'all_common_views'):
            return
        self._fill_views_msg(d.all_common_views)

    def _unlock_views_msg(self, cls, blocks):
        d = cls()
        self._fill_views_msg(d)
        blocks[1]['data'] = d.SerializeToString()

    def _unlock_players(self, method: str, payload: bytes, blocks) -> bool:
        """对局/房间内玩家：满级好感度 + 自己的皮肤。"""
        try:
            if method == '.lq.FastTest.authGame':
                d = pb.ResAuthGame.FromString(payload)
                players = list(d.players)
                robots = list(getattr(d, 'robots', []))
                for p in players:
                    if getattr(p, 'account_id', None) == self.account_id:
                        # 仅改自己的角色：charid + skin + avatar 一起改，
                        # 否则游戏里只有头像变、3D模型还是原来的。
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                    else:
                        # 其他玩家只补满级好感度，不动 charid
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, getattr(p.character, 'charid', 200001))
                for p in robots:
                    if hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001))
            elif method == '.lq.Lobby.createRoom':
                d = pb.ResCreateRoom.FromString(payload)
                for p in d.room.persons:
                    if getattr(p, 'account_id', None) == self.account_id:
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                    elif hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001))
            elif method == '.lq.Lobby.fetchRoom':
                d = pb.ResSelfRoom.FromString(payload)
                for p in d.room.persons:
                    if getattr(p, 'account_id', None) == self.account_id:
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                    elif hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001))
            else:
                return False
            blocks[1]['data'] = d.SerializeToString()
            return True
        except Exception as e:
            LOGGER.debug('unlock players failed: %s', e)
            return False
