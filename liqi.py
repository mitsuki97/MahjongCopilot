""" Capture websocket data and parse MajSoul data into readable json
# Ref: https://github.com/747929791/majsoul_wrapper

职责
----
雀魂 WebSocket 协议层的唯一解析入口。把 mitm 抓到的二进制帧转成 Python dict，
供 `game/game_state.py` 消费。

协议帧格式（首字节 = 消息类型，见 `MsgType`）：
    NOTIFY = 0x01  服务端推送   → 0x01 + BaseMessage protobuf（无 msg_id）
    REQ    = 0x02  客户端请求   → 0x02 + msg_id(uint16 小端) + BaseMessage
    RES    = 0x03  服务端响应   → 0x03 + msg_id(uint16 小端) + BaseMessage

`BaseMessage` 不走 protobuf 生成码，而是手工解析（`fromProtobuf` / `toProtobuf`），
因为它的结构极简：`[{id:1, data: b'.lq.Service.Method'}, {id:2, data: <payload>}]`。

不变量
------
1. `LiqiProto.res_type` 维护 `msg_id -> (method_name, response_proto_class)` 映射。
   必须 **按到达顺序** parse：REQ 时登记，RES 时取出并 pop。
   乱序或跳过会丢失映射，导致该响应解析失败（返回 None）。
2. 遇到未知 RPC（新版本客户端引入）时，`res_type[msg_id] = (None, None)` 作为哨兵，
   后续配对的 RES 会被静默跳过，而不是抛异常。
3. `decode()` / `encode()` 是针对部分载荷（如 `ActionPrototype.data`）的 XOR 混淆，
   互为逆运算。

常见故障
--------
- 日志出现 "Lobby msg(suppressed)" 属正常（登录期的冗余消息被主动忽略）。
- 解析返回 None 且无异常：多半是该消息类型不在 `liqi.json` 里（版本不匹配）。
- 改动 `liqi_proto/liqi.proto` 后必须重新生成 `liqi_pb2.py`，否则字段对不上。
"""

import json
import struct
import base64
from enum import Enum
from typing import List, Dict

from google.protobuf.json_format import MessageToDict, ParseDict
import common.utils as utils
from liqi_proto import liqi_pb2 as pb
from common.log_helper import LOGGER


class MsgType(Enum):
    """ Majsoul websocket message type"""
    NOTIFY = 1
    """ Server to client notification, 0x01+protobuf """
    REQ = 2
    """ Client to server request, 0x02 + msg_id(2 bytes) + protobuf"""
    RES = 3
    """ Server to client response, 0x03 + msg_id(2 bytes) + protobuf"""
    def __repr__(self):
        return f"{self.name}({self.value})"

class LiqiMethod:
    """ method string constants"""
    heartbeat                   = '.lq.Lobby.heatbeat'
    loginBeat                   = '.lq.Lobby.loginBeat'
    fetchAccountActivityData    = '.lq.Lobby.fetchAccountActivityData'
    fetchServerTime             = '.lq.Lobby.fetchServerTime'
    oauth2Login                 = '.lq.Lobby.oauth2Login'
    login                       = '.lq.Lobby.login'          # web client uses account/password login
    loginSuccess                = '.lq.Lobby.loginSuccess'
    checkNetworkDelay           = '.lq.FastTest.checkNetworkDelay'
    syncGame                    = '.lq.FastTest.syncGame'
    finishSyncGame              = '.lq.FastTest.finishSyncGame'
    enterGame                   = '.lq.FastTest.enterGame'
    fetchGamePlayerState        = '.lq.FastTest.fetchGamePlayerState'
    authGame                    = '.lq.FastTest.authGame'
    terminateGame               = '.lq.FastTest.terminateGame'
    ActionPrototype             = '.lq.ActionPrototype'
    NotifyGameTerminate         = '.lq.NotifyGameTerminate'     # Game terminated early (players left custom game)
    NotifyGameEndResult         = '.lq.NotifyGameEndResult'
    NotifyGameBroadcast         = '.lq.NotifyGameBroadcast'     # player sent emoji

class LiqiAction:
    """ Liqi msg ['data']['name'] string consts for method==ActionPrototype"""
    NewRound = 'ActionNewRound'
    DealTile = 'ActionDealTile'
    DiscardTile = 'ActionDiscardTile'
    ChiPengGang = 'ActionChiPengGang'
    AnGangAddGang = 'ActionAnGangAddGang'
    BaBei = 'ActionBaBei'
    Hule = 'ActionHule'
    NoTile = 'ActionNoTile'
    LiuJu = 'ActionLiuJu'
    MJStart = 'ActionMJStart' 
    

keys = [0x84, 0x5e, 0x4e, 0x42, 0x39, 0xa2, 0x1f, 0x60, 0x1c]


def decode(data: bytes):
    data = bytearray(data)
    for i in range(len(data)):
        u = (23 ^ len(data)) + 5 * i + keys[i % len(keys)] & 255
        data[i] ^= u
    return bytes(data)

# Just XOR it back
def encode(data: bytes):
    data = bytearray(data)
    for i in range(len(data)):
        u = (23 ^ len(data)) + 5 * i + keys[i % len(keys)] & 255
        data[i] ^= u
    return bytes(data)


class LiqiProto:
    """ converting Majsoul protobuf data captured from websocket to readable json messages"""
    def __init__(self):
        self.msg_id = 1
        self.tot = 0
        self.res_type = dict()
        jsonf = utils.sub_file('liqi_proto','liqi.json')
        self.jsonProto = json.load(open(jsonf, 'r', encoding='utf-8'))

    def init(self):
        self.msg_id = 1
        self.res_type.clear()

    def parse(self, flow_msg) -> dict:
        #parse一帧WS flow msg，要求按顺序parse
        if isinstance(flow_msg, bytes):
            buf = flow_msg
        else:
            buf = flow_msg.content
            # from_client = flow_msg.from_client
        result = dict()
        msg_type = MsgType(buf[0]) # 通信报文类型
        if msg_type == MsgType.NOTIFY:
            msg_block = fromProtobuf(buf[1:])        # 解析剩余报文结构
            method_name = msg_block[0]['data'].decode()

            # msg_block结构通常为
            # [{'id': 1, 'type': 'string', 'data': b'.lq.ActionPrototype'},
            # {'id': 2, 'type': 'string','data': b'protobuf_bytes'}]

            # Newer clients may emit notify types absent from the bundled proto.
            # Skip them silently instead of raising on getattr.
            try:
                _, lq, message_name = method_name.split('.')
                liqi_pb2_notify = getattr(pb, message_name)
            except (ValueError, AttributeError):
                return None
            proto_obj = liqi_pb2_notify.FromString(msg_block[1]['data'])
            dict_obj = MessageToDict(proto_obj, including_default_value_fields=True)
            if 'data' in dict_obj:
                B = base64.b64decode(dict_obj['data'])
                action_proto_obj = getattr(pb, dict_obj['name']).FromString(decode(B))
                action_dict_obj = MessageToDict(action_proto_obj, including_default_value_fields=True)
                dict_obj['data'] = action_dict_obj
            msg_id = -1
        else:
            msg_id = struct.unpack('<H', buf[1:3])[0]       # 小端序解析报文编号(0~255)
            msg_block = fromProtobuf(buf[3:])               # 解析剩余报文结构
            # """
            #     msg_block结构通常为
            #     [{'id': 1, 'type': 'string', 'data': b'.lq.FastTest.authGame'},
            #     {'id': 2, 'type': 'string','data': b'protobuf_bytes'}]
            # """
            if msg_type == MsgType.REQ:
                assert(msg_id < 1 << 16)
                assert(len(msg_block) == 2)
                # assert(msg_id not in self.res_type)
                method_name = msg_block[0]['data'].decode()
                # Unknown RPC from a newer client: not in bundled proto -> skip.
                # Record a sentinel so its paired RES is skipped without raising.
                try:
                    _, lq, service, rpc = method_name.split('.')
                    proto_domain = self.jsonProto['nested'][lq]['nested'][service]['methods'][rpc]
                    liqi_pb2_req = getattr(pb, proto_domain['requestType'])
                    liqi_pb2_res = getattr(pb, proto_domain['responseType'])
                except (ValueError, KeyError, AttributeError):
                    self.res_type[msg_id] = (None, None)
                    return None
                proto_obj = liqi_pb2_req.FromString(msg_block[1]['data'])
                dict_obj = MessageToDict(proto_obj, including_default_value_fields=True)
                self.res_type[msg_id] = (method_name, liqi_pb2_res)
                self.msg_id = msg_id
            elif msg_type == MsgType.RES:
                assert(len(msg_block[0]['data']) == 0)
                if msg_id not in self.res_type:
                    # Response to a request we skipped or never saw; ignore.
                    return None
                method_name, liqi_pb2_res = self.res_type.pop(msg_id)
                if method_name is None:
                    # Paired RES for an unknown-RPC REQ; skip silently.
                    return None
                proto_obj = liqi_pb2_res.FromString(msg_block[1]['data'])
                dict_obj = MessageToDict(proto_obj, including_default_value_fields=True)
            else:
                LOGGER.error('unknow msg (type=%s): %s', msg_type, buf)
                return None
        result = {'id': msg_id, 'type': msg_type,
                'method': method_name, 'data': dict_obj}
        self.tot += 1
        return result
    
    def parse_syncGame(self, liqi_data):
        """ sync game
        params:
            liqi_data(dict): liqi message['data']
        """
        # assert syncGame['method'] == '.lq.FastTest.syncGame' or syncGame['method'] == '.lq.FastTest.enterGame'
        msgs = []
        if 'gameRestore' in liqi_data:
            for action in liqi_data['gameRestore']['actions']:
                msgs.append(self.parse_syncGameActions(action))
        return msgs

    def parse_syncGameActions(self, dict_obj):
        dict_obj['data'] = MessageToDict(getattr(pb, dict_obj['name']).FromString(base64.b64decode(dict_obj['data'])), including_default_value_fields=True)
        msg_id = -1
        result = {'id': msg_id, 'type': MsgType.NOTIFY,
                  'method': '.lq.ActionPrototype', 'data': dict_obj}
        return result

    
    def compose(self, data, msg_id=-1):
        """ compose liqi req/res message from dict data"""
        if data['type'] == MsgType.NOTIFY:
            return self.compose_notify(data)
        msg_block = [
            {'id': 1, 'type': 'string', 'data': b'.lq.FastTest.authGame'},
            {'id': 2, 'type': 'string','data': b'protobuf_bytes'}
        ]
        _, lq, service, rpc = data['method'].split('.')
        proto_domain = self.jsonProto['nested'][lq]['nested'][service]['methods'][rpc]
        if data['type'] == MsgType.REQ:
            message = ParseDict(data['data'], getattr(pb, proto_domain['requestType'])())
        elif data['type'] == MsgType.RES:
            message = ParseDict(data['data'], getattr(pb, proto_domain['responseType'])())
        msg_block[0]['data'] = data['method'].encode()
        msg_block[1]['data'] = message.SerializeToString()
        if msg_id == -1:
            compose_id = (self.msg_id-8)%256
        else:
            compose_id = msg_id
        if data['type'] == MsgType.REQ:
            composed = b'\x02' + struct.pack('<H', compose_id) + toProtobuf(msg_block)
            # self.parse(composed)
            return composed
        elif data['type'] == MsgType.RES:
            composed = b'\x03' + struct.pack('<H', compose_id) + toProtobuf(msg_block)
            return composed
        else:
            raise NotImplementedError("only support req/res")


    def compose_notify(self, data):
        """ compose liqi notify message"""
        msg_block = [
            {'id': 1, 'type': 'string', 'data': b'.lq.FastTest.authGame'},
            {'id': 2, 'type': 'string','data': b'protobuf_bytes'}
        ]

        _, _lq, message_name = data['method'].split('.')

        msg_block[0]['data'] = data['method'].encode()
        msg_block[1]['data'] = ...

        if 'data' in data['data']:
            action_dict_obj = data['data']['data']
            action_proto_obj = ParseDict(action_dict_obj, getattr(pb, data['data']['name'])())
            action_proto_obj = action_proto_obj.SerializeToString()
            B = encode(action_proto_obj)
            data['data']['data'] = base64.b64encode(B)

        message = ParseDict(data['data'], getattr(pb, message_name)())
        msg_block[1]['data'] = message.SerializeToString()
        composed = b'\x01' + toProtobuf(msg_block)
        return composed


def toVarint(x: int) -> bytes:
    data = 0
    base = 0
    length = 0
    if x == 0:
        return b'\x00'
    while(x > 0):
        length += 1
        data += (x & 127) << base
        x >>= 7
        if x > 0:
            data += 1 << (base+7)
        base += 8
    return data.to_bytes(length, 'little')


def parseVarint(buf, p):
    # parse a varint from protobuf
    data = 0
    base = 0
    while(p < len(buf)):
        data += (buf[p] & 127) << base
        base += 7
        p += 1
        if buf[p-1] >> 7 == 0:
            break
    return (data, p)


def fromProtobuf(buf) -> List[Dict]:
    # """
    # dump the struct of protobuf
    # buf: protobuf bytes
    # """
    p = 0
    result = []
    while(p < len(buf)):
        block_begin = p
        block_type = (buf[p] & 7)
        block_id = buf[p] >> 3
        p += 1
        if block_type == 0:
            #varint
            block_type = 'varint'
            data, p = parseVarint(buf, p)
        elif block_type == 2:
            #string
            block_type = 'string'
            s_len, p = parseVarint(buf, p)
            data = buf[p:p+s_len]
            p += s_len
        else:
            raise ValueError(f"Unknown type: {block_type}, at {p}")
        result.append({'id': block_id, 'type': block_type,
                       'data': data, 'begin': block_begin})
    return result


def toProtobuf(data: List[Dict]) -> bytes:
    # """
    # Inverse operation of 'fromProtobuf'
    # """
    result = b''
    for d in data:
        if d['type'] == 'varint':
            result += ((d['id'] << 3)+0).to_bytes(length=1, byteorder='little')
            result += toVarint(d['data'])
        elif d['type'] == 'string':
            result += ((d['id'] << 3)+2).to_bytes(length=1, byteorder='little')
            result += toVarint(len(d['data']))
            result += d['data']
        else:
            raise NotImplementedError
    return result