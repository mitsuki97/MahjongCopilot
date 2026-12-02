# 全面测试 + 优化执行清单（待批准）

调研日期：2026-12-01。本清单先调研、未改任何代码。你勾定后我再执行。

---

## 0. 调研基线（实测结果）

| 项目 | 结果 |
|---|---|
| MahjongVision 测试 | 32 项全过（test_all/capture/display/recognition_mapping/tile_split） |
| Copilot 测试套件 | **无**（0 个测试文件，pytest 未装） |
| Copilot 模块导入 | 30/30 全通过 |
| 依赖 | torch 2.4.1+cpu / mitmproxy / playwright / PIL / numpy 齐全；pytest、toml 未装（非运行必需） |
| `pending_fixes.md` 可信度 | **下半清单已过期**：第二轮集中修复（weights_only、updater 校验、原子写、日志轮转、快捷键、密钥遮蔽、A1/A2 等）实际已落地并验证 |
| GUI 配色现状 | 仅 2 种硬编码色（`#4CAF50` 按钮绿、`#888888` 灰字），字体 Microsoft YaHei / Segoe UI Emoji 混用，Toolbar 用原生 tk.Button —— **确实不统一** |

**结论**：真正需要做的是三块——补 Copilot 测试、修少量真实残留、GUI 主题统一。不是照着过期清单逐个改。

---

## 1. 风险方案（你要求我给的具体方案）

我按"改动会不会碰到对局核心链路（事件流/bot/自动化）"分三档：

| 档位 | 改动范围 | 风险 | 我的建议 |
|---|---|---|---|
| 🟢 **保守** | 只加测试文件 + 纯 UI 样式配置（颜色/字体/间距常量）+ 修无副作用的死代码 | 极低，不改任何对局逻辑 | — |
| 🟡 **中等** | 上面 + GUI 布局重排（工具栏/面板/设置窗）+ 模式切换/复盘面板的 UI 打磨 + 死代码清理（`__del__` join、TODO 指示条） | 低-中，可能有布局回归，但不动 bot/事件流 | ✅ **推荐** |
| 🔴 **激进** | 上面 + 重构 `game_state` 事件流 / `automation` / 模式切换线程模型 | 高，可能引入对局级 bug，需真实对局验证 | ❌ 不建议这次做 |

**推荐执行档位：🟡 中等**——界面统一要动布局才见效，但仍严格不碰对局核心（bot/事件流/自动化坐标）。所有改动都用新增的测试套件兜底。

---

## 2. 执行清单

### 第一块：建 Copilot 测试套件（🟢）
- [ ] T1 安装 pytest 到 `.venv-test`（只加依赖，不改代码）
- [ ] T2 `tests/test_analyzer.py` — 向听算法对照 riichi、进张数、花色预警、危险度、倍率估计
- [ ] T3 `tests/test_warning_rules.py` — 8 条防御规则触发/不触发、候选役种推断、HUD 概要生成
- [ ] T4 `tests/test_replay.py` — 牌谱录制/读取/统计、损坏文件跳过、AI 采纳率
- [ ] T5 `tests/test_settings.py` — 新设置字段默认值/校验器、JSON 读写往返
- [ ] T6 `tests/test_launcher.py` — Vision 路径解析、PID 存活检测、安全停止
- [ ] T7 `tests/conftest.py` — 测试用临时目录/模型路径隔离
- 验收：`pytest -q` 全绿，可重复运行

### 第二块：修真实残留项（🟡，均不碰对局核心）
- [ ] F1 `browser._overlay_update_indicators` 空 TODO → 要么实现（庄家/听牌小指示条），要么删除死代码。**建议删除**（无调用方，见下）
- [ ] F2 `browser.__del__` 调 `stop()` 不 join → 改成 `stop(join_thread=True)` 或移除 `__del__`（由生命周期显式管理）
- [ ] F3 HUD 位置硬编码 → 把 4 个布局的位置参数提到 `Settings`（可调偏移），**不改绘制逻辑**
- [ ] F4 HelpWindow 模态不一致 → 加 `wait_window` 或改为与 SettingsWindow 一致的非模态
- [ ] F5 文档轻微漂移 → readme 的 Python 版本表述与 agent.md 对齐
- [ ] F6 `.gitignore` / pending_fixes.md 更新 — 已修项移入已结案，保持清单可信
- 验收：相关单测 + 全量 `py_compile`

### 第三块：GUI 深色现代主题统一（🟡，重点）
- [ ] U1 新建 `gui/theme.py` — 集中定义深色现代色板（背景/面板/强调色/文字/危险色）+ 字体族 + 间距常量，与 HUD 的 jade/azure 主题呼应
- [ ] U2 `GuiStyle.set_style_normal` 改为统一配置 ttk 控件（Label/Button/Entry/Combobox/Checkbutton/Notebook/Treeview/Scrollbar），圆角感用浅色边框模拟
- [ ] U3 工具栏 `tk.Button` → 统一 `ttk.Button` 样式（图标+文字对齐、hover 反馈一致）
- [ ] U4 MainGUI 主窗口配色/字体/间距统一（窗口背景、面板边框、状态栏配色）
- [ ] U5 预警详情区 / AI 指引 / 游戏信息三块 Text/Label 样式统一（字体、行距、滚动条）
- [ ] U6 SettingsWindow 应用同主题（含滚动画布背景、分组标题、输入框、按钮），与 HUD 视觉语言一致
- [ ] U7 ReplayWindow / HelpWindow 应用同主题
- [ ] U8 渲染桌面 UI 预览图给你确认（像之前 HUD 预览那样）
- 验收：预览图确认 + 全模块导入 + py_compile

### 第四块：回归验证（🟢）
- [ ] R1 全量 `pytest -q`（Copilot 新增 + 可调用的 Vision 测试）
- [ ] R2 全量 `py_compile` + 全模块导入
- [ ] R3 启动程序实跑（不联网打牌）：确认主界面、设置窗、复盘窗、模式切换按钮都不报错（截图）
- [ ] R4 更新 git 存档（提交前一如既往做 CRLF→LF 归一化）

---

## 3. 明确不做（本轮范围外）

- ❌ 重构 `game_state` 事件流 / `automation` 坐标 / 模式切换线程模型（🔴 激进档）
- ❌ 改 MahjongVision 任何文件（你之前定的"不改 Vision"）
- ❌ 模型训练/换权重（等评测结论）
- ❌ 声音提醒、可交互 DOM 浮层深度改造

---

## 4. ✅ 已确认（2026-12-01 grillme）

1. **档位**：🟡 中等（测试 + 残留修复 + GUI 布局与主题统一，不碰对局核心）
2. **F1 空 TODO**：删除死代码（`_overlay_update_indicators`）
3. **测试依赖**：同意装 pytest 到 `.venv-test`（只加 dev 依赖，不动运行依赖）
