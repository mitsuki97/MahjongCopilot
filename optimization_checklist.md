# MahjongCopilot 优化清单（2026-12-01）

来源：对 GUI/浏览器、bot/自动化、工程化/工具链三条线的只读审计 + 本轮美化改动复盘。
标注 `[已完成]` 的是本轮刚做的；其余按 **优先级** 排（高=影响正确性/安全/卡死，中=体验/健壮性，低=锦上添花）。
每条给代码位置，便于直接落地。

---

## A. 高优先级（建议尽快修）

### 功能/正确性
- [ ] **A1** `bot_manager.py:461-468` / `game_state.py:236` — `is_game_ended` 置位后无人读取；无 END 帧时状态不清，UI 卡"对局中"。→ 终止通知时主动触发 `_process_end_game` 并做幂等。
- [ ] **A2** `game/automation.py:796-858` — `_end_game_iter`/`_join_game_iter` 是 `while True`，模板匹配失败会无限盲点固定坐标（可能误触）。→ 加超时 + 最大重试 + 退避 + 上报 game_exception。
- [ ] **A3** `game/automation.py:426-476` — `randomize_action` 未判空：无 `meta_options` 时 KeyError、top3 无牌项时 IndexError、`orig_prob` 可能未绑定。默认 `ai_randomize_choice=1` 已开启。→ 判空 + 过滤 + 回退原动作。
- [ ] **A4** `game/game_state.py:631-644` — `_react_all` 在无 operation 时提前 return 却不清 `mjai_pending_input_msgs`，消息积压乱序喂 bot。→ 提前返回前清空。
- [ ] `game/game_state.py:593-602` — `ms_end_kyoku` 的 END_KYOKU 发送被注释，mjai 内部局状态未复位。→ 按协议补发。
- [ ] `bot/bot.py:131-141` — 自 REACH 时额外 `mjai_bot.react` 取 reach_dahai，不可逆推进引擎；后续真实 REACH 丢失会永久失步。→ 克隆引擎预演或缓存。
- [ ] `bot/local/bot_local.py:48` — `self.lock` 定义了却全项目没用过（防 mutable borrow 的锁成死代码）。→ 实际加锁或删除。
- [ ] `game/img_proc.py:24-52` — `modified_mask` 仅在 `if mask_img` 分支定义，无 mask 路径必抛 NameError。→ 提前初始化。
- [ ] `bot_manager.py:430-438` — `game_state.input` 的 assert/ValueError 冒泡后仍保留 flow_id/state，每条消息重复异常。→ 异常时重置该局状态。

### 安全/工程
- [ ] **A5** `bot/mjapi/mjapi.py:1-4` — 注释明文写密钥；`settings.json:24,27` 明文存 apikey/secret。→ 删除注释密钥，改环境变量/凭据环，日志脱敏。
- [ ] **A6** `updater.py:153-187,222-252` — 更新下载无 SHA256/签名校验、`extractall` 无 zip-slip 防护、batch 路径未加引号（空格路径失败）。→ 校验哈希 + 路径归一 + 加引号。
- [ ] **A7** `common/settings.py:88 vs 102` — load 用 `sub_file('.', ...)`、save 用裸路径，PyInstaller 打包后读写位置不一致。→ `__init__` 固定绝对路径。
- [ ] **A8** `settings_window.py:321-323,328,373-374` — `_on_save` 多处 `int()`/split 未捕获 ValueError，用户输入非法值按钮卡死。→ try/except + messagebox。
- [ ] **A9** `help_window.py:110-115` — PREPARED 状态按钮绕过确认弹窗直接更新。→ 改调 `_start_update`。
- [x] **A10** `[已完成]` `game/browser.py` — `mouse_*` 的 `finish_event.wait()` 无超时 → 新增 `_wait_action()`（10s 超时 + 告警日志），5 个 `_action_mouse_*` 全部 `try/finally` 保证 set。回归测试：超时触发、异常路径事件置位均通过。
- [x] **A11** `[已完成]` HUD 即时刷新跨线程调 Playwright（GUI 线程直接 `page.evaluate`）→ 改为 `_action_queue.put(self._action_refresh_hud)`，由 BrowserThread 执行。

---

## B. 中优先级（体验/健壮性）

### 界面
- [ ] **B1** `main_gui.py:138-145` — AI 指引用 `tk.Label`，无法选中/复制、无滚动、长文本挤压。→ 只读 `Text` + Scrollbar。
- [ ] **B2** `settings_window.py:38-309` — 近 40 项平铺 4 列单页，信息过载。→ `ttk.Notebook` 分页（浏览器/模型/自动化/HUD）。
- [ ] **B3** `settings_window.py:150-154,172-178` — API Key/secret 明文 `Entry`。→ `show='*'` + 显示切换按钮。
- [ ] **B4** `main_gui.py:66-175` — 窗口固定 620x540 且 minsize 同值，不可缩小。→ 放宽 minsize / 自适应。
- [ ] `main_gui.py:全文件` — 无全局快捷键。→ F1 帮助 / Ctrl+, 设置 / Ctrl+Q 退出。
- [ ] `settings_window.py:240-244` / `main_gui.py:240-244` — MITM 改动需重启的提示被注释。→ 恢复 messagebox。
- [ ] `gui/utils.py:52-68` / `widgets.py:78-85` — hover tooltip 反复 create/destroy 抖动，且两处 `<Enter>` 背景色互相覆盖。→ 复用单一 tooltip。
- [ ] `hud_style.py:208,214-217` — 清屏区域按当前 scale/option_count 算，参数中途变化会残留。→ 用绘制时的几何快照或固定大区域清屏。

### 功能/健壮性
- [ ] **B5** `browser.py:118-150` — 浏览器启动/证书失败只写日志，GUI 按钮永久 disabled、用户无感。→ `last_error` 状态 + 恢复按钮。
- [ ] **B6** `bot/bot.py:65-75` — `react_batch` 改写输入 `msg['can_act']` 污染共享状态；`react` 无超时。→ 拷贝消息 + 超时/取消。
- [ ] **B7** `bot/local/engine.py:99-105` — 强制用 CUDA 无配置；`torch.load` 未设 `weights_only=True`（不可信模型代码执行风险）。→ device 设置 + weights_only。
- [ ] `game/game_state.py:317` — `tehais_mjai = [['?']*13]*4` 四座位共享内层 list，原地改互相污染。→ 列表推导。
- [ ] `game/game_state.py:288` — `seatList.index()` 未捕获 ValueError（旁观/账号不匹配崩溃）。→ 显式判断。
- [ ] `game/automation.py:681-684` — `scaler=width/16` 假定 16:9，宽高独立配置时坐标全偏（全屏模式尤其）。→ 按宽高分别缩放或强制 16:9。
- [ ] `bot_manager.py:76-81` — `stop()` 在 `_thread=None` 时 join 抛错；`_stop_event` 从不 clear 无法重启。→ 判空 + restart 时 clear。
- [ ] `bot_manager.py:262-266` — MITM 证书失败只记异常不中断。→ 停机 + 可操作指引。
- [ ] `common/settings.py:97-103` — `save_json` 非原子写，崩溃损坏配置。→ 临时文件 + `os.replace`。
- [ ] `main_gui.py:177-180` — `report_callback_exception` 静默吞异常。→ 日志 + 状态栏提示。
- [ ] `bot_manager.py:288,392` — 解析失败打印整条 content（大 payload/敏感）；任务启动/取消只有 DEBUG。→ 截断日志 + 状态栏显示当前任务。

---

## C. 低优先级（锦上添花）

- [ ] `browser.py:509-513` — `_overlay_update_indicators` 是 TODO 空实现。→ 画庄家/听牌/番符指示条。
- [ ] `browser.py:415` — HUD 位置全硬编码、不可拖动。→ 可拖动 + 位置存 Settings。
- [ ] `browser.py:50-51` — `__del__` 调 `stop()` 不 join。→ 显式生命周期 + join。
- [ ] `help_window.py` / 设置窗 — 模态管理不一致（设置窗单例/非模态）。
- [ ] `bot/factory.py:10,13-30` — `MODEL_TYPE_STRINGS` 未用于校验；Local 分支无条件构造 3p 路径。→ UI 层提前拦截。
- [ ] `main.py:26-37` — 无顶层异常兜底/CLI；`mitm.py:231-245` 的 `__main__` 死代码（调用不存在的函数、参数错误）。→ 修/删 + `--version/--help`。
- [ ] `common/log_helper.py:14-43` — 每次新建日志、无轮转/保留期。→ RotatingFileHandler + 保留 N 天。
- [ ] `common/utils.py:136-147,160-225` — 非 Windows 分支 `STARTUPINFO` / 证书函数返回类型不一致。→ 平台抽象层。
- [ ] 文档漂移 — `readme.md`（Python3.11）vs `agent.md`（3.12.8）vs 指南路径 `/home/you` vs 实际 `/home/administrator`。→ 以 agent.md 为准回填。
- [ ] git 卫生 — 8 改 + 16 未跟踪产物。→ `.gitignore` 补 `.agent-teams/` 等，拆分提交。

---

## D. 玩法/上层功能设想（需产品决策）

- [ ] **D1 影子模型对比** — `bot/factory.py:13-30` 每局仅一个模型。设想同局跑"影子模型"只记录不出牌，实时对比两模型决策分歧并出热力图（复用已做的 1v3 评测框架）。
- [ ] **D2 牌谱回放/复盘** — `mitm.py:64-73` 目前只转发 WS 不落盘。设想按局落盘 mjai 事件流 + 离线回放 + 关键决策标注。
- [ ] **D3 统计面板** — `main_gui.py:350` 状态栏仅显示模型名。设想新增局数、平均顺位、和了/放铳率、建议采纳率、响应延迟看板（数据来自本地对局库）。
- [ ] **D4 多模型快速切换** — 免退出对局切换模型（当前 `bot_manager.py:310-312` 需重建 bot）。
- [ ] **D5 工具链参数化** — `eval_models.py`/`parse_eval.py`/`read_tb.py`/`tb_http.py`/`start_tensorboard.sh` 硬编码 `/home/administrator`、`/mnt/e`，换机即废。→ argparse + 环境变量 + 相对路径；`parse_eval.py:159` 结论写死"新模型显著弱"，换数据会出错 → 动态生成 + JSON 输出。
- [ ] **D6 HUD 可拖动/透明度热键** — 结合 B4/低优先级项，做成可交互 DOM 浮层（工作量较大）。

---

## 建议的下一步顺序

1. **A10/A11 类线程与卡死问题**（我已经修了 A11；A10 值得马上修）
2. **A3/A4/A8** —— 默认开启的随机化、消息积压、设置输入崩溃，直接影响日常使用
3. **A5/A6/A7** —— 密钥明文、更新器、配置路径，安全与打包正确性
4. **B1/B2/B3** —— 你刚提的界面沉浸路线继续：AI 面板可复制、设置分页、密钥遮蔽
5. **D1/D2/D5** —— 如果你要继续做模型对比，这几个能复用现有评测框架

> 说明：本清单由三条并行只读审计汇总，部分条目（尤其 A1/A4/A5 的事件流细节）建议在动手前用实际对局日志复核一次再改。
