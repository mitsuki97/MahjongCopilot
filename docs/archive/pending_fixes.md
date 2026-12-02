# 未修复 / 待跟踪项（2026-12-01 更新）

> 本文件只列**尚未修复或需真实对局复核**的问题。
> 完整审计出处见 [optimization_checklist.md](optimization_checklist.md)，
> 全面优化执行清单见 [execution_plan_2026-12-01.md](execution_plan_2026-12-01.md)。

---

## ✅ 已结案（核实代码确认已修）

| 编号 | 结论 |
|---|---|
| A3 | 随机化选项判空回退，测试通过 |
| A8 | 设置保存数值解析容错，测试通过 |
| A10 | Playwright 鼠标等待超时 + try/finally，测试通过 |
| A11 | HUD 刷新走 action queue（线程安全） |
| A4 | 审计误报（pending 是批处理设计需要），不改 |
| A5 | mjapi 明文密码注释已删；密钥明文存储仍在（见下 M2） |
| A6 | updater 已加 SHA256/zip-slip/路径引号 |
| A7 | settings load/save 路径统一 + 原子写 |
| A9 | 更新确认弹窗已恢复 |
| B1-B7 / C 多数 | AI 面板可滚动、设置滚动、密钥遮蔽、快捷键、last_error、tooltip 复用、清屏几何快照等已修 |
| 安全/P0 | engine.py/engine3p.py torch.load weights_only=True；日志 RotatingFileHandler |
| 对局/P1 | A1/A2/A-补1~5 事件流健壮性修复（待真实对局复核） |

---

## 🔶 待真实对局复核（代码已改，未经实战）

这些改动涉及事件流/bot 状态机，静态测试无法完全覆盖，建议开一局真实对局（或牌谱回放）确认无异常后再移除本节：

- [ ] 自 REACH deepcopy 预演（`bot/bot.py`）— 确认不会漏掉后续真实 REACH
- [ ] END_KYOKU / END_GAME 补发（`game/game_state.py`）— 确认 mjai 状态正确复位、不会双重结算
- [ ] `_process_end_game` 幂等与终止清理（`bot_manager.py`）— 确认无 END 帧时也能回大厅
- [ ] 自动化循环超时/退避（`game/automation.py`）— 确认模板匹配失败不再无限盲点
- [ ] 模式切换跨模式状态清理（`bot_manager._apply_mode_switch`）— 确认切换后无残留对局消息

> 复核方式：启动程序，用牌谱回放工具（如有）或实际打 1-2 局，观察日志无 Traceback、状态栏正常、放铳/和了统计合理。

---

## 🟡 本轮中等档已修（2026-12-01 第二轮执行）

- [x] 建 Copilot pytest 测试套件：39 项（analyzer/warning/replay/settings/launcher/mode_switch）
- [x] 删除 `browser._overlay_update_indicators` 空 TODO 死代码
- [x] `browser.__del__` 加 try/except 保护（正常路径由 bot_manager 显式 stop(join)）
- [x] HUD 位置偏移设置 `hud_offset_x/y`（默认值 0，不改原布局）
- [x] GUI 深色现代主题统一（gui/theme.py + 各窗口应用）

---

## ⬜ 仍未做 / 长期项

- [ ] **M2** API Key / mjapi secret 仍明文存 `settings.json` — 改环境变量/凭据环（涉及用户迁移成本，暂缓）
- [ ] **M3** HUD 可交互 DOM 浮层深度改造（真正的悬停展开）— 工作量大，当前角落 ⓘ 按钮已够用
- [ ] **M4** 进攻 O1-O5 / 场况 F1-F3 预警规则 — 按 grillme 决策暂缓
- [ ] **M5** 模型替换（mortal-582500 评测）— 等执行评测
- [ ] **M6** 真机多局回归 — 需用户配合打牌验证

---

## 测试基线（2026-12-01）

- Copilot：`pytest -q` → **39 passed**
- MahjongVision：`tests/*.py` → **32 passed**
- 全量 `py_compile` + 30 模块导入 → 全通过
