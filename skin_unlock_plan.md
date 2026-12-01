# 全皮肤/装扮/称号/好感度解锁方案（2026-12-01）

## ⚠️ 郑重警告（会在 UI 上显著展示）
- 这是**修改客户端收到的网络数据**（MITM 改包），**仅本地视觉效果有效**——别人看到的仍是你的原始角色/皮肤
- **雀魂官方可能检测并封号**，风险自负；作者原话"给猫粮充钱才是正道"
- 本项目集成此功能仅供学习交流；不要用于任何商业/盈利用途

## 参考来源
MajsoulMax (https://github.com/Avenshy/MajsoulMax) — MITM + liqi protobuf 改包，
永久免费开源。我们**自己实现**，不拷贝其代码，只参考协议字段语义。

## 技术可行性（已核实）
| 依赖 | 状态 |
|---|---|
| `liqi_proto/liqi_pb2.py` | ✅ 已有，含全部关键消息（ResLogin/ResFetchInfo/ResCharacterInfo/ResBagInfo/ResTitleList/ResAllcommonViews/ResAccountInfo/ResAuthGame 等） |
| `basic_pb2` (BaseMessage) | ❌ 缺失，但项目 `liqi.py` 已有等价的 NOTIFY/REQ/RES 解包逻辑，可复用不需要 basic_pb2 |
| 全量角色/皮肤/装扮/称号/物品 ID 表 | ✅ 可从上游 `config/max_data.yaml` 获取（约 1000 个 ID），需随包附带 |
| MITM 基础设施 | ✅ `mitm.py` 已有 WS 拦截 addon，但目前只读；需加"改包"能力 |

## 实现范围（你选的全都要）
1. **牌面/角色皮肤**：改 `fetchCharacterInfo` / `fetchInfo` / `login` 响应 → 塞入全角色、全皮肤、满级（level=5, rewarded_level=[1..5]）
2. **装扮/称号/CG**：改 `fetchBagInfo`（背包塞全 item）、`fetchTitleList`（全称号）、`fetchAllCommonViews`（全装扮页）
3. **好感度**：角色 `level=5` + `exp=0` + `rewarded_level` 全给（等同于满级好感度展示）；改 `NotifyAccountUpdate` 里 character 字段
4. **对局中生效**：改 `authGame` / `createRoom` / `fetchRoom` 响应里的 player.character，让牌桌上也显示

## 落地步骤
1. 下载 `max_data.yaml` 全量 ID 表 → `resources/max_data.json`（Python 转成紧凑 JSON）
2. 新建 `game/skin_unlock.py`：
   - `SkinUnlock` 类，持 max_data + 配置（当前角色 character、各角色皮肤 characters、昵称、称号、装扮页 views 等）
   - `modify_ws_message(content: bytes, from_client: bool, res_type_map) -> (new_bytes, changed: bool)`
     按 method_name / msg_id 匹配上述响应，解析 protobuf → 改字段 → 重新 SerializeToString
   - 客户端请求（changeCharacterSkin/changeMainCharacter/useTitle/saveCommonViews 等）也要处理：拦截并记配置 + 伪装成 loginBeat（像 MajsoulMax 那样），否则游戏会等不到响应卡住
3. `mitm.py` 的 WSDataInterceptor 加 `skin_unlock` 开关：
   - 服务端→客户端消息：**先改再入队**（改包必须发生在转发前）
   - 客户端→服务端请求：特定方法改为 drop/fake 注入
   - 注意：现有 `_auto_record_msg` 录制也在 websocket_message 里，改包后录制要保持"原始"还是"改后"？→ 录制原始（牌局分析不受影响）
4. 设置项：`enable_skin_unlock`（默认 **False**，显式开启）+ 显著警告文案
5. GUI：设置里加"角色/皮肤"配置区（当前看板娘、角色皮肤选择、称号、昵称），从 max_data 生成下拉
6. 单元测试：构造各响应 protobuf，验证改包后字段正确；验证非目标消息原样通过

## 风险与边界
- 仅本地视觉；别人看不到 → UI 常驻提示
- 封号风险 → 默认关闭，开启时弹确认框，UI 红色警告
- 版本敏感：liqi 协议随雀魂更新可能变字段，需随版本更新 max_data/字段（项目 liqi_pb2 是 2026-11-30 版本，当前游戏 0.16.299 可能匹配度需实测）
- 与 AI 辅助功能独立：关掉 AI 也可只用皮肤解锁

## ✅ 已落地（2026-12-01）
按用户确认实现（方案 A：只做全解锁 + 默认配置 + ID表）：
- `resources/max_data.yaml` + `resources/max_data.json`（122角色/494皮肤/152称号/487物品/269加载图/154传记）
- `game/skin_unlock.py`：改包核心。RES 改 fetchInfo/fetchCharacterInfo/fetchBagInfo/fetchTitleList/fetchAllCommonViews/fetchAccountInfo/login/authGame/createRoom/fetchRoom；NOTIFY 掉角色推送、改结算奖励；REQ 换装请求伪装 loginBeat
- `mitm.py`：WS addon 转发前改包（录制保留原始内容）；独立 liqi 解析器维护 res_type 映射
- `common/settings.py`：`enable_skin_unlock` 默认 **False**
- 设置 UI：勾选框 + **红色醒目警告**（仅本地视觉/别人看不到/可能封号）
- `bot_manager.py`：开启时注入 SkinUnlock 到 MITM addon 并打 WARNING 日志
- 测试：6 项全解锁单测（角色全解锁/背包/称号/非目标消息原样/角色推送丢弃），全量 **75 项通过**

⚠️ 使用：设置里勾「解锁全角色/皮肤…」→ **重启程序**（MITM addon 在启动时注入）→ 登录雀魂即可本地全解锁。默认关闭。
