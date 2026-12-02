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
        # views 统一为 list[dict]（与 _merge_saved_views / _remember_request 一致）。
        # 旧版本初始化为 dict 导致装扮保存/加载结构错乱，装扮选了不生效。
        self.views = [{'index': i, 'slots': []} for i in range(10)]
        self.views_index = 0
        self.emoji = False
        self.bianjietishi = False
        self.account_id = None
        self.contract = b''   # 伪装请求需要；未收到登录前为空则不伪装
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
            # views_index 校验范围 0..9，非法回退
            vi = cfg.get('views_index')
            if isinstance(vi, int) and 0 <= vi <= 9:
                self.views_index = vi
            raw_views = cfg.get('views')
            if isinstance(raw_views, list) and raw_views:
                # 迁移/校验：只保留有 index + slots 的 dict 项
                cleaned = []
                for v in raw_views:
                    if isinstance(v, dict) and isinstance(v.get('index'), int):
                        v['slots'] = [s for s in (v.get('slots') or []) if isinstance(s, dict)]
                        cleaned.append(v)
                if cleaned:
                    self.views = cleaned
            elif isinstance(raw_views, dict):
                # 兼容旧版 dict 形态 {0:[], 1:[]...}
                migrated = []
                for k, v in raw_views.items():
                    try:
                        idx = int(k)
                    except (ValueError, TypeError):
                        continue
                    slots = [s for s in (v if isinstance(v, list) else []) if isinstance(s, dict)]
                    migrated.append({'index': idx, 'slots': slots})
                if migrated:
                    self.views = migrated
            # character 合法性校验：非法 ID 会算出非法皮肤 → 黑屏
            valid_chars = {int(x) for x in self.max_data.get('character', [])}
            if self.character not in valid_chars and valid_chars:
                LOGGER.warning('Saved character %s invalid, reset to default', self.character)
                self.character = DEFAULT_CHARACTER
            LOGGER.info('Skin unlock config loaded: character=%s, views=%d',
                        self.character, len(self.views))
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
            # 只在推送里带 character 更新时才丢弃（该更新会覆盖本地解锁的角色）。
            # ⚠️ 不能直接丢整条：NotifyAccountUpdate 还携带 bag/achievement/
            # daily_task/title 等其他更新，全部丢弃会导致这些功能异常。
            try:
                data = pb.NotifyAccountUpdate.FromString(blocks[1]['data'])
                if data.update.HasField('character'):
                    return buf, False, True
            except Exception:
                pass
            return buf, False, False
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
        # 真实心跳必须原样放行：伪造空 contract 心跳会破坏保活、导致掉线。
        # 只顺手提取 contract（登录前靠它缓存），绝不改写该包。
        if method == '.lq.Lobby.loginBeat':
            self._remember_request(method, blocks[1]['data'])
            return buf, False, False
        if method not in fake_methods:
            return buf, False, False
        # 保存配置（尽力而为）
        self._remember_request(method, blocks[1]['data'])
        # 伪装为 loginBeat（带 contract），让客户端以为请求成功。
        # 没有 contract（还没收到登录响应）时不伪装，避免发空 contract 心跳。
        if not self.contract:
            LOGGER.debug('skin unlock: no contract yet, skip faking %s', method)
            return buf, False, False
        try:
            fake = pb.ReqLoginBeat()
            fake.contract = self.contract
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
                # ReqSaveCommonViews.views 是 repeated 裸 ViewSlot（slot/item_id/
                # type/item_id_list），没有 index/values！旧代码用 v.index/v.values
                # 解析导致 slots 全空 → 装扮选了不显示。这里按真实结构保存。
                d = pb.ReqSaveCommonViews.FromString(payload)
                slots = []
                for s in d.views:   # s 直接就是 ViewSlot
                    slots.append({'slot': s.slot, 'item_id': s.item_id,
                                  'type': s.type, 'item_id_list': list(s.item_id_list)})
                save_index = int(getattr(d, 'save_index', 0))
                is_use = int(getattr(d, 'is_use', 0))
                # 用 save_index 作为该套装扮页的 index
                target = None
                for v in self.views:
                    if v.get('index') == save_index:
                        target = v; break
                if target is None:
                    target = {'index': save_index, 'slots': []}
                    self.views.append(target)
                target['slots'] = slots
                self.views_index = save_index
                if is_use:
                    self.views_index = save_index
            elif method == '.lq.Lobby.useCommonView':
                d = pb.ReqUseCommonView.FromString(payload)
                self.views_index = d.index
            elif method == '.lq.Lobby.loginBeat':
                d = pb.ReqLoginBeat.FromString(payload)
                # 只用非空 contract 覆盖，避免真实心跳的空值污染缓存
                if getattr(d, 'contract', b''):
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
                # ⚠️ ResLogin 没有 contract 字段！旧代码 getattr(d,'contract',b'')
                # 会把缓存的真实 contract 清空，导致后续伪装请求发空心跳掉线。
                # contract 只能从客户端真实 ReqLoginBeat 提取。
                if hasattr(d, 'account'):
                    d.account.avatar_id = self._skin_for(self.character)
                    d.account.title = self.title
                blocks[1]['data'] = d.SerializeToString(); changed = True
            except Exception:
                pass
        elif method == '.lq.Lobby.fetchInfo':   # 网页版
            try:
                d = pb.ResFetchInfo.FromString(payload)
                # 注意：ResFetchInfo 无 account/account_id 字段，账号 ID 只来自
                # oauth2Login/login 响应（已在上分支处理），这里不做无效兜底。
                self._unlock_character_info(d.character_info)
                self._unlock_bag(d.bag_info.bag)
                self._unlock_titles(d.title_list)
                # 装扮：保留服务端全量可选列表，只把"当前使用页"的槽位替换成
                # 本地已保存的选择。不能直接 ClearField('views')（会清空可选
                # 列表导致装扮界面空白），也不能完全不管（选的装扮不生效）。
                self._merge_saved_views(d.all_common_views)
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
                # 保留服务端下发的全量装扮列表，只把当前使用页 use 改成我的选择。
                # ⚠️ 不能直接 new 空消息替换：AllCommonViews 是"所有可选视图"列表，
                # 清空会让装扮界面空白/无法选择。
                d = pb.ResAllcommonViews.FromString(payload)
                self._merge_saved_views(d)
                blocks[1]['data'] = d.SerializeToString()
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

    def _fill_character(self, c, character_id: int, set_skin: bool = True):
        """把单个角色填满好感度（满级）。set_skin=False 时只补好感度，
        不改 charid/skin（用于其他玩家/机器人，避免把对方的皮肤/角色也改掉）。"""
        if set_skin:
            c.charid = character_id
        c.exp = 0
        c.is_upgraded = True
        c.level = 5
        try:
            c.rewarded_level.extend([1, 2, 3, 4, 5])
        except Exception:
            pass
        if set_skin:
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
        existing = {it.item_id for it in original}
        bag.ClearField('items')
        for it in original:
            bag.items.add().CopyFrom(it)
        # 追加时判重，避免重复 item_id 导致客户端显示异常
        def add_once(iid):
            iid = int(iid)
            if iid in existing:
                return
            existing.add(iid)
            it = bag.items.add(); it.item_id = iid; it.stack = 1
        if self.fast_mode:
            # 快速模式：**保留全部 item（装扮/牌背/立直棒等必需，否则装扮界面
            # 空空如也、无法切换）**，只砍掉体积大的加载图（loading_image，
            # 每张都是大图，是首次进游戏慢的主因）。
            for iid in self.max_data.get('item', []):
                add_once(iid)
            # 加载图只给前 3 张作代表
            for iid in self.max_data.get('loading_image', [])[:3]:
                add_once(iid)
        else:
            for iid in self.max_data.get('item', []):
                add_once(iid)
            for iid in self.max_data.get('loading_image', []):
                add_once(iid)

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

    def _merge_saved_views(self, d):
        """保留服务端全量可选装扮列表，只覆盖当前使用页的槽位为本地已保存选择。

        这样装扮界面仍能看到所有可选项，同时进入游戏用的是你上次选的样式。
        """
        if not hasattr(d, 'views'):
            return
        saved = None
        for v in self.views or []:
            if isinstance(v, dict) and v.get('index') == self.views_index:
                saved = v; break
        if not saved or not saved.get('slots'):
            # 没有本地选择：只设置 use，保留服务端列表原样
            if hasattr(d, 'use'):
                d.use = self.views_index
            return
        # 找到服务端对应页，只替换它的 values
        target = None
        for v in d.views:
            if v.index == self.views_index:
                target = v; break
        if target is not None:
            target.ClearField('values')
            for s in saved['slots']:
                vs = target.values.add()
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

    def _is_me(self, p) -> bool:
        """安全判断玩家是否为自己：account_id 必须有值且匹配，避免 None==None 误判。"""
        aid = getattr(p, 'account_id', None)
        return self.account_id is not None and aid is not None and aid == self.account_id

    def _fill_player_views(self, p):
        """把已保存的装扮槽位填进对局内的玩家对象（`PlayerGameInfo.views`）。

        对局界面（牌背/桌布/立直棒/手牌样式等）读的是这里的 views，
        而不是大厅的 `all_common_views`。不填的话大厅换了装扮、进对局仍是旧的。
        """
        if not hasattr(p, 'views'):
            return
        if not self.views:
            return
        # 取当前使用页的槽位
        saved = None
        for v in self.views:
            if isinstance(v, dict) and v.get('index') == self.views_index:
                saved = v
                break
        if not saved or not saved.get('slots'):
            return
        try:
            p.ClearField('views')
            for s in saved['slots']:
                vs = p.views.add()
                vs.slot = int(s.get('slot', 0))
                vs.item_id = int(s.get('item_id', 0))
                vs.type = int(s.get('type', 0))
                try:
                    vs.item_id_list.extend([int(x) for x in s.get('item_id_list', [])])
                except Exception:
                    pass
        except Exception as e:
            LOGGER.debug('fill player views failed: %s', e)

    def _unlock_players(self, method: str, payload: bytes, blocks) -> bool:
        """对局/房间内玩家：满级好感度 + 自己的皮肤/装扮。"""
        try:
            if method == '.lq.FastTest.authGame':
                d = pb.ResAuthGame.FromString(payload)
                players = list(d.players)
                robots = list(getattr(d, 'robots', []))
                for p in players:
                    if self._is_me(p):
                        # 仅改自己的角色：charid + skin + avatar 一起改，
                        # 否则游戏里只有头像变、3D模型还是原来的。
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                        # 对局内装扮（牌背/桌布/手牌样式等）
                        self._fill_player_views(p)
                    else:
                        # 其他玩家只补满级好感度，不动 charid
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, getattr(p.character, 'charid', 200001), set_skin=False)
                for p in robots:
                    if hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001), set_skin=False)
            elif method == '.lq.Lobby.createRoom':
                d = pb.ResCreateRoom.FromString(payload)
                for p in d.room.persons:
                    if self._is_me(p):
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                        self._fill_player_views(p)
                    elif hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001), set_skin=False)
            elif method == '.lq.Lobby.fetchRoom':
                d = pb.ResSelfRoom.FromString(payload)
                for p in d.room.persons:
                    if self._is_me(p):
                        if hasattr(p, 'character'):
                            self._fill_character(p.character, self.character)
                        p.avatar_id = self._skin_for(self.character)
                        self._fill_player_views(p)
                    elif hasattr(p, 'character'):
                        self._fill_character(p.character, getattr(p.character, 'charid', 200001), set_skin=False)
            else:
                return False
            blocks[1]['data'] = d.SerializeToString()
            return True
        except Exception as e:
            LOGGER.debug('unlock players failed: %s', e)
            return False
