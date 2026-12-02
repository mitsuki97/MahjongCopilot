# MahjongCopilot 架构评估与非 Python 可行性报告

生成时间：2026-12-02
评估方式：对仓库只读清点（`wc -l` / `grep` / `du -sh` / `python -c` 导入探测），**未修改任何代码**
基线：`git HEAD = b775d0f`，`pytest tests/ -q` → **109 passed**

---

## 一、结论先行

**问题：能不能做一个功能一模一样的非 Python 架构？**
**答案：能，但不划算；你的 4 个痛点里有 3 个换语言也解决不了。**

| 你的痛点 | 真实归因 | 换语言能否解决 |
|---|---|---|
| 包体 922 MB / venv 1.8 GB | `torch` 占 **1.2 GB**、Chromium 占 **289 MB** | ❌ 与语言无关（换 Rust 仍要 onnxruntime + 浏览器） |
| 不好分发（要装 Python/torch） | 打包方式问题 | ❌ 与语言无关（PyInstaller/Nuitka 可解决） |
| 性能/并发不行 | 未实测；已知"卡死"根因是 `threading.Lock` 自锁（已修 `RLock`） | ⚠️ 收益极小，须先 profile |
| UI 不够现代 | **tkinter 确实做不出现代 UI** | ✅ **唯一真正靠换技术栈解决的问题** |

**推荐：路线 A（原地优化体积/分发）→ 路线 B（Web UI + 保留 Python 后端），合计约 5 周，功能零变化。**
**路线 C（全非 Python 重写）≈ 10–14 人月**，仅在你存在"必须脱离 Python 运行时"的硬约束时才值得。

---

## 二、代码分层清点（实测）

全仓 `.py`（不含 `tests`）共 **53 个文件 / 15,379 行**；`tests` 另有 17 个文件 / 1,453 行 / 109 项。**总计 16,832 行**。

| 层 | 文件 | LOC |
|---|---|---:|
| **LIQI 协议层** | `liqi.py`(322) + `liqi_proto/liqi_pb2.py`(1769) | **2,091** |
| **GAME 规则/状态/分析** | `game_state.py`(701)、`skin_unlock.py`(601)、`warning_rules.py`(433)、`replay.py`(370)、`analyzer.py`(310)、`winrate.py`(215)、`img_proc.py`(106) | **2,736** |
| **BOT 引擎/模型** | `model.py`(292)、`model3p.py`(230)、`bot.py`(174)、`mjapi.py`(181)、`bot_mjapi.py`(169)、`engine.py`(136)、`engine3p.py`(132)、`akagiot/engine.py`(127)、`shadow.py`(115)、`bot_local.py`(70)、`factory.py`(36)、`bot_akagiot.py`(35) | **1,697** |
| **MITM/浏览器/自动化/HUD** | `automation.py`(920)、`browser.py`(806)、`hud_style.py`(466)、`mitm.py`(461)、`vision_launcher.py`(166)、`proxinject.py`(94) | **2,913** |
| **GUI (tkinter)** | `settings_window.py`(714)、`main_gui.py`(571)、`widgets.py`(319)、`utils.py`(161)、`help_window.py`(134)、`theme.py`(101)、`replay_window.py`(93) | **2,093** |
| **COMMON 设置/工具** | `lan_str.py`(348)、`utils.py`(307)、`mj_helper.py`(294)、`settings.py`(240)、`log_helper.py`(66) | **1,255** |
| **编排** | `bot_manager.py`（**44 个方法**） | **1,052** |
| **服务/更新** | `updater.py`(334)、`mjapi_server.py`(310) | **644** |
| **其他/未归类** | `parse_eval.py`(267)、`libriichi/__init__.py`(239)、`eval_models.py`(163)、`main.py`(72)、`read_tb.py`(61)、`tb_http.py`(48)、`libriichi3p/__init__.py`(45)、`bot/__init__.py`(3)、4 个空 `__init__.py`(0) | **898** |

### 关键中发现：GUI 是可插拔的

```
core 依赖 gui 的情况：仅 main.py:41 `from gui.main_gui import MainGUI`（唯一入口）
gui  依赖 core 的情况：64 处（bot_manager / common / game / bot）
```
→ **核心里没有任何 `import gui`**。这是干净的单向接缝，意味着**换 UI 技术不需要动核心一行**。

---

## 三、两个硬阻塞（决定换语言成本上限）

### 阻塞 1：`libriichi` / `riichi` 是 Rust PyO3 原生扩展

| 事实 | 证据 |
|---|---|
| 只有编译产物，无 Python 源码 | `libriichi/libriichi.pyd` 2,721,792 B；`.venv-test/.../riichi/riichi.cp312-win_amd64.pyd` 1,365,504 B |
| 来自开源上游 `shinkuan/Akagi` | `readme.md:100` "设计和功能实现基于 Akagi" |
| 承担**全部麻将规则内核** | `riichi.mjai.Bot(engine, seat).react(json_str)`；`riichi.state.PlayerState` 24 个属性 |
| 观测编码也在里面 | `PlayerState.encode_obs()` → `obs_shape(4) = (1012, 34)`；`consts.ACTION_SPACE = 46` |

**`PlayerState` 的 24 个公开成员**（非 Python 架构必须逐一重写）：
`akas_in_hand, ankan_candidates, ankans, at_furiten, at_turn, brief_info, can_w_riichi, chis, honba, is_oya, kakan_candidates, kyoku, kyotaku, last_cans, last_kawa_tile, last_self_tsumo, minkans, player_id, pons, self_riichi_accepted, self_riichi_declared, shanten, tehai, waits`（含 `encode_obs`）

→ 非 Python 只有两条路：**重编该 Rust crate**（因它本身就是 Rust，这条路可行）或**子进程/FFI 调用**。没有"绕开"选项。

### 阻塞 2：`mitmproxy==10.2.4` 是 Python 独占库

`requirements.txt:1` 固定 `mitmproxy==10.2.4`，`mitm.py` 依赖 `mitmproxy.tools.dump.DumpMaster` + `mitmproxy.http`。
→ 非 Python 必须换 `hudsucker`（Rust；MajsoulMax-rs 采用）或 Node 等价物，**`skin_unlock.py` 601 行的改包逻辑需按新库 API 重写**。

### 附带：模型推理绑定 torch

`torch.load(weights_only=True)` 加载 125 MB checkpoint（`mortal` + `current_dqn` + `aux_net` + `optimizer`…），
`Brain` = `ResNet(conv_channels=192, num_blocks=40)` + `Mish`/`BatchNorm1d` + `DQN`，version=4。
→ 非 Python 需转 ONNX + `onnxruntime`，并重写 checkpoint 加载器（可丢 `optimizer/scheduler/scaler`，仅保留权重）。

---

## 四、体积真相（`du -sh` 实测）

```
.venv-test                                   1.8 G
├── site-packages/torch                       1.2 G   ← 其中 torch/lib 1016 M（CUDA/cuDNN 运行库）
│   ├── torch/include                           50 M
│   └── torch/bin                              7.8 M
├── site-packages/playwright                  370 M
│   └── .local-browsers/chromium-1105         289 M
├── site-packages/sympy                        73 M   ← torch 依赖
├── site-packages/numpy (+ numpy.libs)         56 M
└── site-packages/networkx                     18 M   ← torch 依赖

models/mortal_official.pth                    125 M
models/my_mortal.pth                          125 M   ← 自己训练的
```
**结论：体积 100% 来自 torch(1.2G) + Chromium(289M) + 模型(125M)，Python 解释器本身可忽略。**

---

## 五、三条路线对比

| | **A 原地优化** | **B Web UI + Python 后端** | **C 全非 Python 重写** |
|---|---|---|---|
| 核心代码改动 | 无（或极少） | **无**（core 不动） | 全部重写 13.6k 行 |
| 功能一致性 | 100% | 100% | 需逐项对齐，风险高 |
| 工期 | **~2 周** | **~3 周** | **10–14 人月** |
| 包体 | 922 MB → **≤250 MB** | 同 A | ~300 MB（onnx+浏览器） |
| 分发 | 双击即用 | 双击即用 | 双击即用 |
| UI 现代化 | 无改善 | **质变** | 质变 |
| 风险 | 低 | 低（接缝干净） | **高**（无法中途交付） |
| 技术栈 | Python | Python + TS | Rust/Go/Node |

### 可行性评级
- **A**：★★★☆☆ 低风险高收益
- **B**：★★★☆☆ 低风险、唯一真正解决 UI 痛点
- **C**：★☆☆☆☆ 高风险，仅硬约束下考虑

---

## 六、路线 A 优化项（每项可独立验证）

| # | 优化项 | 目标值 | 涉及文件 | 验证命令 |
|---|---|---|---|---|
| A-1 | torch → onnxruntime 推理 | 依赖 1.2G → ~50M；模型 125M → ~35M | `bot/local/model.py`、`engine.py`、`engine3p.py` | 导出 ONNX 后同一局面动作一致率 ≥99%；`pytest tests/test_bot_react_batch.py` |
| A-2 | Chromium 复用系统浏览器 | 省 289 M | `game/browser.py`(`start`)、`common/settings.py` | 手动启动验证 HUD/自动化正常 |
| A-3 | PyInstaller onedir 补全 | 生成可用 exe | `MahjongCopilot.spec`（当前 `datas=[]`、`hiddenimports=[]`、`binaries=[]`） | 打包后启动 + 进对局 |
| A-4 | 剔除无用包 | 省 ~90 M | `requirements.txt` | `du -sh` 前后对比 |
| A-5 | 性能画像 | 有数据再决策 | 新增 `cProfile` 埋点（不改业务逻辑） | 输出耗时排名 top20 |

**A-1 是最关键一步**：它是唯一能把 1.2 GB 降到 ~50 MB 的手段。

---

## 七、路线 B 接口设计草案（core 零改动）

现有接口面已足够清晰：
- 状态：`common/utils.py:59 class UiState(NOT_RUNNING/MAIN_MENU/IN_GAME/GAME_ENDING)`
- 编排：`BotManager` 44 个公开方法（`start/stop/is_running/get_game_info/request_mode/enable_overlay/update_overlay/_do_automation`…）

**桥接方案**：FastAPI + WebSocket，把 `BotManager` 的读写封装为事件：

| WebSocket 事件 | 映射到 | 说明 |
|---|---|---|
| `state` | `get_game_info()` + `UiState` | 推送局面状态（my_tehai/tsumohai/shanten/ukeire/reach） |
| `guide` | `_update_overlay_guide` 的 guide+options | AI 推荐 + 概率 |
| `warnings` | `_evaluate_warnings` + `WarningEngine.seat_threats` | 四家威胁 + 方位 |
| `log` | `LOGGER` handler → queue | 日志流 |
| `cmd.*` | `start_browser/enable_overlay/request_mode/...` | 前端下发指令 |

**HUD 无需重写**：`hud_style.py`(466 行) 输出的是 **JS 字符串**，注入到游戏页 canvas；Web UI 里可原样复用（同一浏览器上下文）。

---

## 八、路线 C 工作量分解（若坚持）

| 模块 | 人天 | 说明 |
|---|---:|---|
| LIQI 协议（protobuf + `.lq` 信封 + XOR） | 20 | 用 `prost`(Rust) 替代 `liqi_pb2` |
| mjai 状态机 + 观测编码 | 45 | 重编 `libriichi` crate 或 FFI；`PlayerState` 24 成员 |
| Mortal 推理（ONNX + 预处理） | 15 | 125M→35M，动作空间 46 |
| MITM 改包（hudsucker） | 30 | `skin_unlock` 601 行重写 |
| 浏览器自动化 + HUD | 35 | CDP 替代 Playwright |
| 规则预警/分析/胜率/牌谱 | 25 | 纯逻辑平移 |
| UI（Tauri/Web） | 35 | 对应现 2093 行 |
| 编排 + 设置 + 更新 + 打包 | 25 | 对应 `bot_manager` 1052 + 644 |
| 联调/回归（109 项测试重写） | 40 | — |
| **合计** | **~270 人天 ≈ 10–14 人月** | 且期间无可用交付 |

---

## 九、显式假设与待确认

1. **假设**你接受"体积/分发/性能"用工程手段解决，不为此换语言。
2. **假设**UI 现代化用 Web 前端实现即可（Python 后端不变）。
3. **待确认**是否存在"必须脱离 Python 运行时"的硬约束（如目标机器禁装 Python、需上架应用商店）。若有，路线切到 C，工期按 10–14 人月重排。
4. **待确认**许可证：本项目 `LICENSE` 为 GPLv3；`libriichi` 来自 `shinkuan/Akagi`，其许可证与 GPLv3 的兼容性需在上架前单独核实。
5. ~~**未验证**：`torch`→`onnxruntime` 的导出可行性尚未实测~~ → **已实测通过并已落地实现，见第十一节**
6. **未验证**：性能瓶颈未通过 `cProfile` 证实；"Python 慢"目前只是主观感受，需数据支撑。

---

## 十、建议的下一步

**立即可做（低成本、高确定收益）**
1. 跑 A-1 可行性验证：尝试把 `mortal_official.pth` 导出 ONNX，对比原 torch 输出一致率
2. 跑 A-5 性能画像：`cProfile` + 线程耗时，确认"性能不行"是真瓶颈还是错觉

**中期（若 UI 是主诉求）**
3. 走路线 B：FastAPI + WebSocket 桥接 `BotManager`，`hud_style.py` 原样复用

**不建议**
4. 路线 C（除非确认有脱离 Python 的硬约束）

---

## 十一、A-1 实测结论（2026-12-02 已验证通过 ✅）

### 环境
```
torch        2.4.1+cpu
onnx         1.16.2      ← 必须用此版本；1.23.x 要求 protobuf>=6.31，与 mitmproxy 冲突
onnxruntime  1.32.0
protobuf     4.25.9      ← mitmproxy 10.2.4 要求 <5，回退后 mitmproxy 正常
```

### 实测数据（模型 `models/mortal_official.pth`，version=4，conv=192，blocks=40）

| 指标 | 结果 |
|---|---|
| `torch.onnx.export` | **成功**（`Mish` / `BatchNorm1d` / `Conv1d` 全部支持） |
| 动作一致率 | **100%**（30/30 组，含全随机 + 稀疏模拟真实分布） |
| 有效位置数值误差 | **0.000e+00**（未 mask 的位置完全一致） |
| 模型体积 | 130.8 MB → **43.7 MB**（−67%） |
| 推理速度 (batch=1) | torch 25.68 ms → onnx **12.05 ms**（**快 2.1 倍**） |
| onnxruntime 依赖体积 | **54 MB**（对比 torch 1.2 GB，**省约 1.15 GB**） |

### 关键结论
1. **导出可行，无精度损失**——这是 A-1 最关键的风险点，已排除
2. **推理还更快**（CPU 上 2.1 倍），因为 ONNX Runtime 的算子融合比 torch eager 好
3. **包体可从 922 MB 降到约 250 MB**（依赖 −1.15GB，模型 −87MB）
4. `onnx` 包的版本是个坑：**必须锁定 `onnx==1.16.2`**，否则会顶掉 protobuf 破坏 mitmproxy

### 注意事项
- `onnx` 包仅导出时需要；**运行时只需 `onnxruntime`**，打包时可排除 `onnx`（再省 54 MB）
- 3 麻（`model3p.py`）无法验证：`libriichi3p` 的 `.pyd` 缺失，且 `settings.json` 的 `model_file_3p` 为空——**当前项目实际只用 4 麻**
- 导出时 `mask` 里被屏蔽的动作输出 `-inf`，两边的 `-inf` 相减会是 `nan`，属正常现象；比较时应只看未屏蔽位（本报告即如此处理）

### A-1 后续落地步骤（若批准）
1. 新增 `bot/local/onnx_engine.py`：实现与 `MortalEngine.react_batch` **完全相同签名**的类
   ```python
   def react_batch(self, obs, masks, invisible_obs) -> (actions, q_out, masks, is_guided)
   ```
2. `bot/factory.py` 增加 `model_backend: 'torch' | 'onnx'` 开关（默认 torch，可回退）
3. 导出脚本固化到 `scripts/export_onnx.py`（含一致率自检）
4. `requirements.txt` 拆成 `requirements.txt`（torch）与 `requirements-lite.txt`（onnxruntime）
5. 回归：`pytest tests/` 109 项全绿 + 实机对局验证

---

## 十二、A-2 结论：系统浏览器 —— 改为「让用户选择」✅ 已定向

### 实测情况

| 项 | 结果 |
|---|---|
| 系统 Chrome | `157.0.8103.79`（存在），`--version` 正常 |
| 系统 Edge | `158.0.4370.33`（存在） |
| Playwright 版本 | `1.42.0`（自带 Chromium 123） |
| 自带 Chromium 体积 | **286 MB**（`chromium-1105`）|
| ffmpeg 体积 | 3.7 MB |
| `channel=` / `executable_path=` 参数支持 | ✅ `launch_persistent_context` 两者都支持 |

### 验证受阻（不是结论，是环境限制）
探测时 **Playwright 自带 Chromium 也无法启动**，日志给出真正原因：
```
ERROR:sandbox_win.cc(891)] Sandbox cannot access executable.
Check filesystem permissions are valid. 拒绝访问。 (0x5)
```
→ 这是**当前会话沙箱的权限限制**，不是浏览器版本不兼容。因此 A-2 的实机验证**必须在沙箱外由你亲自跑一次**。

### 决策：改为「用户可选浏览器」（你已拍板）

**设计**：新增设置项 `browser_channel`，四选一：

| 取值 | 行为 | 体积 |
|---|---|---|
| `bundled`（默认，保持现状） | 用 Playwright 自带 Chromium | 286 MB |
| `chrome` | 用系统 Google Chrome | 0 |
| `msedge` | 用系统 Edge | 0 |
| `auto` | 优先 chrome → msedge → bundled 依次探测 | 取决于结果 |

**实现点**（`game/browser.py:71 start()` + `_run_browser_and_action_queue()`）：
```python
kwargs = dict(user_data_dir=..., headless=False, viewport=viewport,
              proxy=proxy_object, ignore_default_args=["--enable-automation"],
              args=common_args)
if channel and channel != 'bundled':
    kwargs['channel'] = channel       # 'chrome' / 'msedge'
elif executable_path:
    kwargs['executable_path'] = executable_path
```
两处 `launch_persistent_context` 调用（`enable_chrome_ext` 分支 + 普通分支）都要加。

**失败回退**（关键）：
1. `channel='chrome'` 启动失败 → 自动回退 `bundled`，并 `LOGGER.warning` + `last_error` 提示用户
2. 若连 `bundled` 也失败 → 保持现有错误处理（`self.last_error` 上报到 GUI）

**包体收益（取决于用户选择）**：
- 选 `chrome`/`msedge`：打包时可**排除 286 MB 的 `chromium-1105`** → 包体再降约 30%
- 选 `bundled`：不省
- 建议发布版默认 `auto`，安装包里仍带 Chromium 作兜底（首装即用），高级用户可手工删

### A-2 待实机验证清单（沙箱外）
1. `channel='chrome'` + `headless=False` 能正常打开雀魂网页
2. MITM 代理链路（`proxy=http://127.0.0.1:11018`）在系统 Chrome 下正常工作
3. HUD canvas 注入 + `expose_binding`（拖动/详情按钮）正常
4. `--window-size` / `--window-position` 全屏定位在系统 Chrome 下表现一致
5. Chrome 扩展加载（`enable_chrome_ext`: `--load-extension`）是否仍有效

### 风险
- 系统 Chrome 与 Playwright 1.42 的 CDP 协议可能存在差异（Chrome 157 vs 自带 Chromium 123，跨 34 个大版本），**这是最大不确定性**
- 若 CDP 不兼容，`auto` 探测会失败并回退 bundled —— 有兜底，不会挂
- 建议：把 `channel` 做成**实验性设置**，默认 `bundled`，不默认启用



---

## 十三、A-1 / A-2 落地完成（2026-12-02，commit 3871924）

### A-1 ONNX 推理后端 ✅ 已实现

| 交付物 | 路径 |
|---|---|
| 导出脚本 | `scripts/export_onnx.py`（含一致率自检 + 元数据 sidecar） |
| 推理引擎 | `bot/local/onnx_engine.py`（`OnnxEngine`，**不 import torch**） |
| 后端切换 | `bot/local/bot_local.py` `_create_engine_4p()`，失败自动回退 torch |
| 设置 | `common/settings.py` `model_backend` = `torch`(默认)/`onnx`/`auto` |
| UI | `gui/settings_window.py` 「推理后端」下拉 |
| 轻量依赖 | `requirements-lite.txt`（无 torch/sympy/networkx） |

**实测（4 麻，真实模型）**

| 模型 | 导出 | 一致率 | 误差 | 体积 |
|---|---|---|---|---|
| `mortal_official.pth` | ✅ | **40/40 = 100%** | 6.4e-06 | 125 MB → 42 MB |
| `my_mortal.pth` | ✅ | **20/20 = 100%** | 2.4e-06 | 125 MB → 42 MB |

**依赖体积**：`torch` 1.2 GB → `onnxruntime` **54 MB**（−约 1.15 GB）

**用法**
```bash
# 1. 导出（需 torch + onnx==1.16.2）
python scripts/export_onnx.py models/mortal_official.pth

# 2. 设置里「推理后端」选 onnx（或 auto），重启程序
```

**注意事项**
- `onnx` 包必须锁 **1.16.2**（新版要求 protobuf>=6.31，会破坏 mitmproxy）
- 运行时只需 `onnxruntime`；打包可排除 `onnx`（再省 54 MB）
- `model_backend='auto'` 时：有同名 `.onnx` 就用 onnx，否则 torch
- 一致率自检的 mask 语义：`mask=True` 表示该动作**可用**，只在可用位上比较（禁用位是 `-inf`，相减会产生 `nan`）

### A-2 浏览器内核切换 ✅ 已实现

| 设置项 | `browser_channel` = `bundled`(默认) / `msedge` / `chrome` / `auto` |
|---|---|
| 回退链 | `msedge` → `bundled`；`chrome` → `bundled`；`auto` → `msedge` → `chrome` → `bundled` |
| Profile 隔离 | 不同内核用 `browser_data/profile_msedge`、`profile_chrome` |
| 实现 | `game/browser.py` `channel_fallback_order()` + 统一 `_launch(ch)` 重试循环 |
| UI | 设置里「浏览器内核」下拉 + 灰字提示 |

**收益**：选 `msedge`/`chrome` 时，打包可排除 `chromium-1105`（**286 MB**）。

**⚠️ 待实机验证（本会话沙箱无法启动浏览器：`Sandbox cannot access executable 0x5`）**
1. 系统 Edge 能正常打开雀魂
2. HUD 注入 / 拖动 / 详情按钮正常
3. 自动打牌点击对齐
4. MITM 代理链路正常
5. 全屏窗口定位与配置尺寸一致

**最大风险**：Playwright 1.42 自带 Chromium 123，系统 Edge 158 —— 跨 35 个大版本，CDP 协议可能有差异。有回退兜底，最坏退回 `bundled`。

### 当前测试基线
`pytest tests/ -q` → **134 passed**
