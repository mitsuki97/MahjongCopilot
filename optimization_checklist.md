# 优化清单（2026-12-02 重新核实）

> **本文件已全面核对**。原 2026-12-01 版本列了 49 项"未完成"，经逐项静态核实
> （`grep` / AST 检查），其中 **26 项实际已修复**，清单严重过期。
> 本版把已修项归入「已结案」，只保留**真正仍未做**的项。
>
> 核实方法：`.venv-test/Scripts/python.exe _audit_checklist.py`（临时脚本，验证后已删）
> 核实结果：FIXED=26 / STILL-BROKEN=0 / FILE-MISSING=0
>
> 相关文档：[AGENTS.md](AGENTS.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DEBUGGING.md](docs/DEBUGGING.md)

---

## ✅ 已结案（2026-12-02 逐项核实确认已修）

### A 组：功能正确性 / 安全

| 编号 | 原问题 | 核实证据 |
|---|---|---|
| A1 | `is_game_ended` 置位后无人读取，UI 卡"对局中" | `bot_manager.py` 已有 `_process_end_game()` 4 处调用（含幂等守卫） |
| A2 | `_end_game_iter`/`_join_game_iter` 是 `while True`，模板失败无限盲点 | `automation.py:841,877` 已加 `deadline = time.monotonic() + TIMEOUT` |
| A3 | `randomize_action` 未判空（KeyError/IndexError） | `automation.py:469` `options = action.get('meta_options') or []` |
| A4 | `_react_all` 提前 return 不清队列 | `game_state.py` 已有 `mjai_pending_input_msgs.clear()` |
| A4b | `ms_end_kyoku` 的 END_KYOKU 被注释 | 已补发 `END_KYOKU` |
| A5 | mjapi 注释明文密钥 | `bot/mjapi/mjapi.py` 已删注释密钥 |
| A6 | updater 无 SHA256 / zip-slip / 路径引号 | `updater.py` 已加 `hashlib` 校验 |
| A7 | settings load/save 路径不一致（打包后错位） | `settings.py` 用 `sub_file('.', ...)` 统一绝对路径 |
| A8 | `_on_save` 数值解析未捕获 ValueError | `settings_window.py` 已加 try/except + 提示 |
| A9 | help_window PREPARED 绕过确认弹窗 | 已改调 `_start_update` + 确认框 |
| A10 | `mouse_*` 的 `wait()` 无超时 | `ACTION_WAIT_TIMEOUT=10s` + `try/finally` |
| A11 | HUD 刷新跨线程直接 `page.evaluate` | 改走 `_action_queue` |

### B 组：GUI / 健壮性

| 编号 | 原问题 | 核实证据 |
|---|---|---|
| B1 | AI 指引 `tk.Label` 无法选中/滚动 | 已改可滚动 + 只读 Text |
| B2 | 设置窗口 40 项平铺单页 | 已加滚动/分组 |
| B3 | API Key 明文 Entry | 已加 `show='*'` 遮蔽 |
| B4 | 窗口固定尺寸不可缩放 | 已放宽 `minsize` |
| B5 | 浏览器启动失败 GUI 无感 | `browser.py` 有 `last_error` + 上报 |
| B6 | `react_batch` 改写输入污染共享状态 | `bot.py` 已用 `copy.deepcopy` |
| B7 | `engine.py` 强制 CUDA 无配置 + `torch.load` 无 `weights_only` | 已加 `model_device` 配置；`engine.py`/`engine3p.py` 均 `weights_only=True` |
| B8 | hover tooltip 反复 create/destroy | 已复用单一 tooltip |
| B9 | `hud_style` 清屏区域按当前参数算会残留 | 已用几何快照清屏 |

### C 组：其他已修

| 项目 | 核实证据 |
|---|---|
| `bot_local.self.lock` 死代码 | 已是 `threading.RLock()` 且 `react`/`react_batch` 都加锁 |
| `img_proc.modified_mask` 未初始化 | 已 `modified_mask = None` |
| `game_state` 手牌列表共享污染 | 已是 `[['?']*13 for _ in range(4)]` 推导式 |
| `game_state` `seatList.index()` 未捕获 | 已有 `except ValueError` 降级 seat=0 |
| `bot_manager.stop()` 线程为 None 时 join 抛错 | 已判空 |
| 日志无轮转 | 已用 `RotatingFileHandler` |
| `tehais_mjai` 共享内层 list | 已用列表推导 |

### 本轮新增修复（2026-12-02 真机验证发现）

| Bug | 根因 | 修复 |
|---|---|---|
| 装扮界面空白/不能切换 | `skin_unlock_fast` 把 487 个装扮物品全砍了 | 快速模式保留全部 `item`，只砍 `loading_image`（269→3） |
| 对局内装扮不生效 | `_unlock_players` 从未填 `PlayerGameInfo.views` | 新增 `_fill_player_views()`，只填自己的槽位 |
| 46 条 `123 is not a valid MsgType` | Edge 遥测 WS 被当 liqi 解析 | `mitm.py` + `bot_manager.py` 两层加 MsgType 守卫 |
| 对局结束 `AttributeError: NoneType.input` | `game_state` 已清空仍收到 `terminateGame` 残余响应 | `_process_msg` 加空值守卫 |

---

## 🔶 待真实对局复核（代码已改，静态测试无法覆盖）

> 这批改动涉及事件流 / bot 状态机，需实战确认。复核方式：打 1-2 局，
> 观察日志无 Traceback、状态栏正常、和了/放铳统计合理。

- [ ] 自 REACH `deepcopy` 预演 — 确认不会漏掉后续真实 REACH
- [ ] `END_KYOKU` / `END_GAME` 补发 — 确认 mjai 状态正确复位、不双重结算
- [ ] `_process_end_game` 幂等 — 确认无 END 帧时也能回大厅
- [ ] 自动化超时/退避 — 确认模板失败不再盲点
- [ ] 模式切换跨模式状态清理 — 确认无残留对局消息
- [ ] **对局内装扮各槽位**（牌背/桌布/立直棒/手牌样式）逐项确认生效

---

## ⬜ 仍未做（真实待办）

### 高价值 / 低风险

- [ ] **`automation.scaler = width/16` 假定 16:9**
  `game/automation.py:725`。宽高独立配置时 y 坐标会偏（本项目统一按 16:9 配置所以未暴露）。
  → 改为 `scale_x = width/16`, `scale_y = height/9` 分别缩放，或启动时强制 16:9。

- [ ] **`mitm_port` 默认值不一致**
  `common/settings.py` 默认 `10999`，但 `settings.json` 与 `run.ps1` 用 `11018`。
  → 统一为 `11018`，避免新装机默认值不对。

### 中等价值 / 有迁移成本

- [ ] **API Key / mjapi secret 明文存 `settings.json`**（M2）
  → 改环境变量 / Windows 凭据环。涉及用户迁移，暂缓。

### 低优先级 / 工作量大

- [ ] **HUD 可交互 DOM 浮层深度改造**（M3）
  当前角落 `ⓘ` 按钮 + 拖动把手已够用。真要做悬停展开需重写 HUD 渲染层。

- [ ] **进攻 O1-O5 / 场况 F1-F3 预警规则**（M4）
  按此前 grillme 决策暂缓。

- [ ] **`bot_manager.py` 上帝对象重构**（44 个方法）
  建议拆 `OverlayController` / `WarningService` / `AutomationService`。
  风险高，应等真机验证完备后再动。

- [ ] **模型替换评测**（M5）
  对 `mortal-582500` / `mortal_298k` 跑 `eval_models.py` 后再决定是否更换。

---

## 📊 当前测试基线（2026-12-02）

| 项 | 结果 |
|---|---|
| `pytest tests/ -q` | **135 passed** |
| 全量 `py_compile` | 通过 |
| ONNX 一致率（4 麻，40 样本） | **100%**，误差 6.4e-06 |
| 真机验证（Edge + 真实对局） | `channel=msedge` 正常，Traceback=0，MsgType 噪声=0 |

---

## 📝 清单维护约定

1. **改代码后**：若修了本文件中的条目，直接勾选并补"核实证据"
2. **不要凭记忆判断已修/未修**：用 `grep` 或跑测试确认（本项目历史上有一次"清单说 49 项未修、实际已修 26 项"）
3. 新增问题请注明**文件:行号**与**可复现现象**
