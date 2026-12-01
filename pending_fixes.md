# 未修复项清单（2026-12-01）

> 本文件只列**尚未修复**的问题，便于持续跟踪。
> 已修复 / 已核实误报的见文末「已结案」。
> 完整审计出处见 [optimization_checklist.md](optimization_checklist.md)。

---

## 2026-12-01 第二轮集中修复（已落地，待真实对局复核）

> 以下条目源码已修改并通过 py_compile / 集成 smoke（详见会话记忆），
> 但因仍建议用真实对局日志复核事件流类改动，暂列于此，复核无误后移入「已结案」。
> - **安全/P0**：`bot/local/engine.py` / `engine3p.py` 两处 `torch.load` 加 `weights_only=True`（恶意 .pth RCE），两个真实模型实测加载 OK；`updater.py` 下载 SHA256 sidecar 校验 + 字节数校验 + 解包 zip-slip 防护 + batch 路径加引号；`main.py` 顶层异常兜底 + `--version/--help`；`common/settings.py` load/save 路径统一（绝对）+ 原子写 + 新增 `model_device`；`bot/mjapi/mjapi.py` 删明文密码；日志改 RotatingFileHandler。
> - **对局健壮性/P1**：`game/game_state.py` `input()` try/finally 复位 `is_bot_calculating`；A-补1 补发 END_KYOKU/END_GAME；`seatList.index` 捕获 ValueError；`tehais_mjai` 改列表推导；`bot/bot.py` 自 REACH 用 deepcopy 预演（C 扩展不可拷贝时退化为一次性缓存）、`react_batch` 不污染入参；`bot_manager.py` stop 判空 + `_stop_event.clear()`、A1 终止清理恢复并幂等、input 异常清状态、解析日志截断；`game/img_proc.py` alpha 通道 bug 修复（红蓝差异实测 170.0 而非 127.5）；`game/automation.py` A2 超时、N3 deepcopy、N8 线程异常捕获、GAME_MODES 校验。
> - **GUI/体验/P2-P3**：AI 指引改可滚动 Text、设置窗口加垂直滚动、密钥输入框遮蔽 + 眼睛切换、全局快捷键、browser `last_error`、tooltip 复用 + 去重绑定、HUD 清屏几何快照、复盘统计后台线程、JS 文本注入转义、A9 更新确认弹窗；工具链参数化（环境变量 + argparse）、文档路径回填、.gitignore 补产物。

---

## A. 高优先级（未修）

### 功能/正确性
- [ ] **A1** `bot_manager.py:461-468` / `game_state.py:236` — `is_game_ended` 置位后无人读取；无 END 帧时状态不清，UI 卡"对局中"。→ 终止通知时主动触发 `_process_end_game` 并做幂等。
- [ ] **A2** `game/automation.py:796-858` — `_end_game_iter`/`_join_game_iter` 是 `while True`，模板匹配失败会无限盲点固定坐标（可能误触）。→ 加超时 + 最大重试 + 退避 + 上报 game_exception。
- [ ] **A-补1** `game/game_state.py:593-602` — `ms_end_kyoku` 的 END_KYOKU 发送被注释，mjai 内部局状态未复位。→ 按协议补发。
- [ ] **A-补2** `bot/bot.py:131-141` — 自 REACH 时额外 `mjai_bot.react` 取 reach_dahai，不可逆推进引擎；后续真实 REACH 丢失会永久失步。→ 克隆引擎预演或缓存。
- [ ] **A-补3** `bot/local/bot_local.py:48` — `self.lock` 定义了却全项目没用过（防 mutable borrow 的锁成死代码）。→ 实际加锁或删除。
- [ ] **A-补4** `game/img_proc.py:24-52` — `modified_mask` 仅在 `if mask_img` 分支定义，无 mask 路径必抛 NameError。→ 提前初始化。
- [ ] **A-补5** `bot_manager.py:430-438` — `game_state.input` 的 assert/ValueError 冒泡后仍保留 flow_id/state，每条消息重复异常。→ 异常时重置该局状态。

### 安全/工程
- [ ] **A5** `bot/mjapi/mjapi.py:1-4` — 注释明文写密钥；`settings.json:24,27` 明文存 apikey/secret。→ 删除注释密钥，改环境变量/凭据环，日志脱敏。
- [ ] **A6** `updater.py:153-187,222-252` — 更新下载无 SHA256/签名校验、`extractall` 无 zip-slip 防护、batch 路径未加引号（空格路径失败）。→ 校验哈希 + 路径归一 + 加引号。
- [ ] **A7** `common/settings.py:88 vs 102` — load 用 `sub_file('.', ...)`、save 用裸路径，PyInstaller 打包后读写位置不一致。→ `__init__` 固定绝对路径。
- [ ] **A9** `help_window.py:110-115` — PREPARED 状态按钮绕过确认弹窗直接更新。→ 改调 `_start_update`。

---

## B. 中优先级（未修）

### 界面
- [ ] **B1** `main_gui.py:138-145` — AI 指引用 `tk.Label`，无法选中/复制、无滚动。→ 只读 `Text` + Scrollbar。
- [ ] **B2** `settings_window.py:38-309` — 近 40 项平铺单页，信息过载。→ `ttk.Notebook` 分页。
- [ ] **B3** `settings_window.py:150-154,172-178` — API Key/secret 明文 `Entry`。→ `show='*'` + 显示切换。
- [ ] **B4** `main_gui.py:66-175` — 窗口固定 620x540 不可缩小。→ 放宽 minsize / 自适应。
- [ ] `main_gui.py` — 无全局快捷键。→ F1 帮助 / Ctrl+, 设置 / Ctrl+Q 退出。
- [ ] `settings_window.py:240-244` / `main_gui.py:240-244` — MITM 改动需重启的提示被注释。→ 恢复 messagebox。
- [ ] `gui/utils.py:52-68` / `widgets.py:78-85` — hover tooltip 反复 create/destroy 抖动、背景色互相覆盖。→ 复用单一 tooltip。
- [ ] `hud_style.py:208,214-217` — 清屏区域按当前 scale/option_count 算，参数变化会残留。→ 用绘制时几何快照或固定大区域清屏。

### 功能/健壮性
- [ ] **B5** `browser.py:118-150` — 浏览器启动/证书失败只写日志，GUI 按钮永久 disabled。→ `last_error` 状态 + 恢复按钮。
- [ ] **B6** `bot/bot.py:65-75` — `react_batch` 改写输入 `msg['can_act']` 污染共享状态；`react` 无超时。→ 拷贝消息 + 超时。
- [ ] **B7** `bot/local/engine.py:99-105` — 强制用 CUDA 无配置；`torch.load` 未设 `weights_only=True`。→ device 设置 + weights_only。
- [ ] `game/game_state.py:317` — `tehais_mjai = [['?']*13]*4` 四座位共享内层 list。→ 列表推导。
- [ ] `game/game_state.py:288` — `seatList.index()` 未捕获 ValueError。→ 显式判断。
- [ ] `game/automation.py:681-684` — `scaler=width/16` 假定 16:9，非 16:9 坐标全偏。→ 按宽高分别缩放。
- [ ] `bot_manager.py:76-81` — `stop()` 在 `_thread=None` 时 join 抛错；`_stop_event` 从不 clear。→ 判空 + 重启时 clear。
- [ ] `bot_manager.py:262-266` — MITM 证书失败只记异常不中断。→ 停机 + 指引。
- [ ] `common/settings.py:97-103` — `save_json` 非原子写。→ 临时文件 + `os.replace`。
- [ ] `main_gui.py:177-180` — `report_callback_exception` 静默吞异常。→ 日志 + 状态栏提示。
- [ ] `bot_manager.py:288,392` — 解析失败打印整条 content；任务启动/取消只有 DEBUG。→ 截断日志 + 状态栏显示任务。

---

## C. 低优先级（未修）

- [ ] `browser.py:509-513` — `_overlay_update_indicators` TODO 空实现。→ 画庄家/听牌/番符指示条。
- [ ] `browser.py:415` — HUD 位置硬编码不可拖动。→ 可拖动 + 存 Settings。
- [ ] `browser.py:50-51` — `__del__` 调 `stop()` 不 join。→ 显式生命周期 + join。
- [ ] `help_window.py` / 设置窗 — 模态管理不一致。
- [ ] `bot/factory.py:10,13-30` — `MODEL_TYPE_STRINGS` 未用于校验；Local 分支无条件构造 3p 路径。
- [ ] `main.py:26-37` — 无顶层异常兜底/CLI；`mitm.py:231-245` 死代码。→ 修/删 + `--version/--help`。
- [ ] `common/log_helper.py:14-43` — 无日志轮转/保留期。→ RotatingFileHandler。
- [ ] `common/utils.py:136-147,160-225` — 非 Windows 平台抽象不一致。
- [ ] 文档漂移 — readme/agent.md/训练指南路径与版本不一致。
- [ ] git 卫生 — `.gitignore` 补产物、拆分提交。

---

## D. 玩法/上层功能设想（需产品决策）

- [ ] **D1 影子模型对比** — 同局跑"影子模型"只记录不出牌，实时对比决策分歧并出热力图（复用 1v3 评测框架）。
- [ ] **D2 牌谱回放/复盘** — WS 事件落盘 + 离线回放 + 关键决策标注。
- [ ] **D3 统计面板** — 局数/平均顺位/和了放铳率/建议采纳率/响应延迟看板。
- [ ] **D4 多模型快速切换** — 免退出对局切换模型。
- [ ] **D5 工具链参数化** — 评测脚本硬编码路径改 argparse + 环境变量；结论动态生成 + JSON 输出。
- [ ] **D6 HUD 可拖动/透明度热键** — 做成可交互 DOM 浮层。

---

## 已结案（不再跟踪）

| 编号 | 结论 |
|---|---|
| **A3** | ✅ 已修 — `randomize_action` 判空与回退，5 项回归测试通过 |
| **A8** | ✅ 已修 — `_on_save` 数值解析统一 try/except，7 项测试通过 |
| **A10** | ✅ 已修 — `_wait_action()` 10s 超时 + `try/finally` 保证事件置位，回归测试通过 |
| **A11** | ✅ 已修 — HUD 刷新改走 `_action_queue`，由 BrowserThread 执行 |
| **A4** | ⚠️ 误报 — `_react_all` 保留 pending 是 `react_batch` 批处理设计需要，`ms_new_round:303` 已清空，**不改** |
