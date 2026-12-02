# 架构说明（ARCHITECTURE）

> 改代码前必读。本文件描述分层、线程模型、数据流与协议边界。
> 数字均来自实际清点（`wc -l`），路径为仓库相对路径。

---

## 1. 总体数据流

```
┌──────────────┐
│  雀魂网页版   │  (Chromium / 系统 Edge，由 Playwright 驱动)
└──────┬───────┘
       │ WebSocket (.lq 二进制 protobuf)
       ▼
┌──────────────────┐
│    mitm.py       │  mitmproxy addon
│  WSDataInterceptor│  · 拦截 WS 消息
│                  │  · 【可选】改包（skin_unlock）
│                  │  · 原始消息入队 → message_queue
└──────┬───────────┘
       │ WSMessage
       ▼
┌──────────────────┐
│    liqi.py       │  协议层：MsgType 分发 + protobuf 反序列化
│   LiqiProto      │  · 维护 msg_id → (method, res_cls) 映射
└──────┬───────────┘   · 输出 dict
       │ dict
       ▼
┌──────────────────┐
│ game/game_state  │  状态机：liqi 语义 → mjai 语义
│   GameState      │  · KyokuState 维护局内状态
│                  │  · ms_* 方法处理各类 liqi 消息
└──────┬───────────┘
       │ mjai JSON 事件
       ▼
┌──────────────────┐
│   bot/           │  引擎层：mjai 协议对外的 Bot 抽象
│  BotMjai         │  · libriichi.mjai.Bot 持有状态机 + 规则判定
│  MortalEngine    │  · 模型前向 → 46 维动作 Q 值
└──────┬───────────┘
       │ reaction (mjai 动作)
       ▼
┌──────────────────────────┐
│    bot_manager.py        │  编排层（约 1050 行，44 个方法）
│      BotManager          │  · 主循环 / 消息分发 / 线程协调
└───┬──────────────┬───────┘
    │              │
    ▼              ▼
┌─────────┐  ┌──────────────┐
│browser  │  │ automation   │
│ HUD 绘制 │  │ 模拟点击/拖拽 │
└─────────┘  └──────────────┘
```

---

## 2. 目录职责

| 目录 | 职责 | 关键入口 |
|---|---|---|
| `bot/` | mjai 协议的 Bot 抽象与各模型来源实现 | `bot/bot.py`（抽象基类）、`bot/factory.py`（工厂） |
| `bot/local/` | 本地 Mortal 模型：torch 与 ONNX 两个后端 | `engine.py`、`onnx_engine.py`、`model.py` |
| `bot/mjapi/` | 在线 MJAPI 服务客户端 + 影子对比 | `mjapi.py`、`bot_mjapi.py`、`shadow.py` |
| `bot/akagiot/` | AkagiOT 在线服务 | `engine.py`、`bot_akagiot.py` |
| `common/` | 设置、日志、麻将工具函数、中英文文案 | `settings.py`、`mj_helper.py`、`lan_str.py` |
| `game/` | 局面状态、分析、HUD、自动化、牌谱、全解锁 | `game_state.py`、`browser.py`、`automation.py` |
| `gui/` | tkinter 桌面界面 | `main_gui.py`、`settings_window.py` |
| `liqi_proto/` | 由 `.proto` 生成的 protobuf 绑定（**勿手改**） | `liqi_pb2.py`、`liqi.json` |
| `libriichi/` | Rust 扩展（PyO3）的 Python 侧包装 | `__init__.py`（仅文档）、`libriichi.pyd` |
| `resources/` | 图标、帮助图、全解锁 ID 表 | `max_data.json` |
| `scripts/` | 工具脚本 | `export_onnx.py` |
| `tests/` | pytest 测试（当前 134 项） | `conftest.py` |

---

## 3. 依赖方向（重要）

```
gui/  ──────依赖──────►  bot_manager / common / game / bot
core  ──────不依赖────►  gui/
```

**唯一例外**：`main.py` 里 `from gui.main_gui import MainGUI`（程序入口）。

> 这意味着**换 UI 技术不需要改核心一行**（详见 `docs/archive/architecture_assessment_2026-12-02.md` 路线 B）。

---

## 4. 线程模型（最容易踩坑的地方）

### 4.1 线程清单

| 线程名 | 创建位置 | 职责 |
|---|---|---|
| `MainThread` | Python 启动 | 入口、日志初始化、启动 BotManager/GUI |
| `BotThread` | `bot_manager.py` `start()` | **主循环**：取 MITM 消息、驱动状态机、调用 bot、更新 HUD |
| `MitmThread` | `mitm.py` `MitmController.start()` | 运行 mitmproxy 的 asyncio 事件循环 |
| `BrowserThread` | `game/browser.py` `start()` | Playwright 操作 + `_action_queue` 消费 |
| `AutomationThread` | `game/automation.py` 任务启动 | 执行点击/拖拽序列 |
| `UpdateThread` | `updater.py` | 检查与下载更新 |
| `shadow worker` | `bot/mjapi/shadow.py` | 影子在线模型异步对比 |
| tkinter 主线程 | `gui/main_gui.py` `mainloop()` | GUI 渲染与事件 |

### 4.2 两条铁律

#### 铁律 A：`mjai_bot.state` 只能由 BotThread 访问

Rust 的 `libriichi.mjai.Bot` 内部是可变借用（mutable borrow）。
**GUI 线程直接读会 panic：`Already mutably borrowed`。**

正确做法（已实现）：
```python
# BotThread 侧（写入）
self._refresh_state_snapshot()   # bot_manager.py，转存为纯 Python dict

# GUI 侧（读取）
snap = self.bot_manager._get_state_snapshot()   # 拿 dict 副本
```
涉及字段：`_state_snapshot: dict` + `_snapshot_lock: threading.Lock`。

#### 铁律 B：`page` 只能由 BrowserThread 访问

Playwright sync API 绑定在创建它的线程。**其他线程调用 `page.evaluate` 会异常或静默失败。**

正确做法（已实现）：
```python
# 任意线程
self.browser.overlay_update_guidance(...)     # 内部封装
    → self._action_queue.put(lambda: self._action_xxx(...))
    → BrowserThread 在循环里 action() 执行
```
`game/browser.py` 中 `_action_queue` 出现 26 次，全部遵循此模式。

### 4.3 死锁教训

`bot/local/bot_local.py` 的 `self.lock` **必须是 `RLock`**：

```
react_batch() 拿到 lock
  └─ 内部调用 self.react()
       └─ 再次 with self.lock   ← 普通 Lock 在这里永久死锁
```
后果：`BotThread` 卡死 → 无推荐、无预警、HUD 冻结在"向听6"。
回归测试：`tests/test_bot_react_batch.py`（5 秒超时检测）。

---

## 5. LIQI 协议层

### 5.1 帧格式

WebSocket 每条消息首字节是消息类型：

| 值 | 类型 | 后续结构 |
|---|---|---|
| `0x01` | NOTIFY（服务端推送） | `BaseMessage` protobuf（无 msg_id） |
| `0x02` | REQ（客户端请求） | `msg_id(2字节小端)` + `BaseMessage` |
| `0x03` | RES（服务端响应） | `msg_id(2字节小端)` + `BaseMessage` |

`BaseMessage` 手工解析（不走 protobuf 生成码）：`liqi.fromProtobuf()` / `toProtobuf()`。
结构通常为 `[{id:1, data: b'.lq.Xxx.Yyy'}, {id:2, data: <protobuf bytes>}]`。

### 5.2 请求/响应配对

`LiqiProto.res_type` 维护 `msg_id → (method_name, response_class)`：
- REQ 时登记（从 `liqi.json` 的 `methods[rpc].responseType` 取类）
- RES 时取出并 `pop`

> ⚠️ 必须**按顺序** parse（`LiqiProto.parse` 有隐式状态）。

### 5.3 数据内的 XOR 混淆

部分载荷（`ActionPrototype.data`）经 `liqi.decode()` 解混淆（XOR + 固定 key 数组），
`liqi.encode()` 是逆运算。

---

## 6. Bot 层与两个推理后端

### 6.1 统一契约

`libriichi.mjai.Bot(engine, seat)` 只要求 engine 提供：

```python
def react_batch(self, obs, masks, invisible_obs):
    """returns (actions:list[int], q_out:list[list[float]],
                masks:list[ndarray], is_greedy:list[bool])"""
```

`obs` 由 libriichi（Rust）编码好，形状 `(1012, 34)`（version 4）；`masks` 形状 `(46,)`。

### 6.2 两个实现

| 后端 | 文件 | 依赖 | 体积 |
|---|---|---|---|
| torch | `bot/local/engine.py` `MortalEngine` | torch | ~1.2 GB |
| ONNX | `bot/local/onnx_engine.py` `OnnxEngine` | onnxruntime | ~54 MB |

选择逻辑：`bot/local/bot_local.py` `_create_engine_4p()`
```
model_backend = 'torch'         → 用 torch
model_backend = 'onnx'          → 用 onnx，失败自动回退 torch
model_backend = 'auto'          → 有同名 .onnx 则 onnx，否则 torch
```
日志关键字：`4P engine backend: onnx|torch`

### 6.3 模型文件约定

```
models/mortal_official.pth      ← 原始权重（125 MB，含 optimizer 等训练态）
models/mortal_official.onnx     ← 导出产物（42 MB，纯推理）
models/mortal_official.json     ← 元数据 {version, obs_shape, action_space, ...}
```
导出：`python scripts/export_onnx.py models/mortal_official.pth`（含一致率自检，要求 ≥99%）

---

## 7. HUD 机制

- `game/hud_style.py` **生成 JS 字符串**（不是 Python 绘图）
- 注入方式：`page.evaluate(js)`，绘制到页面上一个全屏 `<canvas>`
- canvas 属性：`position:fixed; z-index:9999999; pointerEvents:'none'`
- 拖动手柄是独立的小 DOM `<div>`（`⠿`），只有它接收鼠标事件
- 主题/尺寸：`_theme(theme)` 返回色板；坐标按 `self.width/height` 归一化

**为什么不用截图识别**：MITM 能拿到真实牌局数据，无需视觉推断。

---

## 8. 全解锁（skin_unlock）改包流程

```
mitm.websocket_message()
  ├─ _apply_skin_unlock(flow, msg)      ← 【转发前】改包
  │    ├─ REQ：登记 res_type，交给 SkinUnlock.modify()
  │    │        └─ 换装请求伪装成 loginBeat（需 contract）
  │    ├─ RES：按 method 修改业务字段后重新序列化
  │    └─ NOTIFY：带 character 的 NotifyAccountUpdate 丢弃
  └─ message_queue.put(WSMessage(...))  ← 入队的是【改后】内容
```

**关于录制（replay）的准确说明**：`_auto_record_msg(wsm)` 录的是 `wsm.content`，
即**改包后**的内容。但 `_apply_skin_unlock` 只处理 lobby 类消息
（`fetchInfo` / `fetchCharacterInfo` / `login` / `saveCommonViews` 等），
**不碰对局流**（`ActionPrototype` / `syncGame` / `authGame` 的牌局部分），
因此牌谱数据等价于原始数据，分析不受影响。

配置持久化：`skin_unlock_config.json`（角色/皮肤/称号/装扮），每 10 分钟自动落盘。

---

## 9. 设置与运行时数据

| 文件/目录 | 内容 | 是否入库 |
|---|---|---|
| `settings.json` | 全部用户设置 | ❌ gitignore |
| `skin_unlock_config.json` | 全解锁选择 | ❌ 运行生成 |
| `browser_data/` | 浏览器 profile（含登录态） | ❌ gitignore |
| `static_cache/` | 静态资源磁盘缓存 | ❌ gitignore |
| `replays/` | 牌谱 JSONL.gz | ❌ gitignore |
| `log/` | 运行日志 | ❌ gitignore |
| `mitm_config/` | mitmproxy 证书 | ❌ gitignore |
| `models/*.pth`、`*.onnx` | 模型权重 | ❌ gitignore |

---

## 10. 已知架构债（不要在此之上继续堆）

| 位置 | 问题 | 建议 |
|---|---|---|
| `bot_manager.py` | 44 个方法的"上帝对象"，混合编排/HUD/自动化/预警 | 若要重构，按 `OverlayController` / `WarningService` / `AutomationService` 拆分 |
| `game/automation.py` | 屏幕坐标表硬编码（`Positions`），分辨率敏感 | 可改模板匹配或相对坐标 |
| `game/browser.py` | 800+ 行，混合启动/HUD/鼠标/截图 | HUD 部分可独立成 `OverlayManager` |
| `gui/settings_window.py` | 700+ 行，所有控件平铺 | 可按分组拆多个 Frame 类 |
