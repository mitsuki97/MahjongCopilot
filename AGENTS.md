# AGENTS.md —— AI 调试入口

> 本文件是给 AI 编码助手（DeepSeek / Claude Code / Codex / Cursor 等）的**第一站**。
> 目标：任意测试机把仓库交给 AI，无需人肉讲解即可定位问题、改代码、跑验证。
> 详细内容在 `docs/`，本文件只做路由与红线声明。

---

## 0. 一句话定位

雀魂（Mahjong Soul）网页版 AI 辅助程序：
**MITM 抓包 → liqi 协议解析 → mjai 状态机 → Mortal 模型推理 → HUD 叠加 / 自动打牌**

技术栈：Python 3.12 · tkinter GUI · mitmproxy · Playwright · torch/onnxruntime · Rust 扩展 libriichi

---

## 1. AI 必读顺序（4 步）

| 步骤 | 文件 | 目的 |
|---|---|---|
| 1 | **本文件** `AGENTS.md` | 红线 + 速查表（当前） |
| 2 | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | 分层、线程模型、数据流 —— **改代码前必读** |
| 3 | [`docs/DEBUGGING.md`](docs/DEBUGGING.md) | 按症状排查手册 |
| 4 | [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md) | 全量设置项与生效时机 |

装机/换环境另见 [`agent.md`](agent.md)（安装备忘，含依赖与证书踩坑记录）。

---

## 2. 硬约束（红线，违反必坏）

### 2.1 不许碰的文件

| 路径 | 原因 |
|---|---|
| `E:\Code\MahjongVision` | 独立项目，由 `vision_launcher.py` 拉起，**只读调用不改** |
| `fetch_sanma_data.py`、`setup_and_train_3p.sh`、`*.gz`、`libriichi3p/` | 用户正在做三麻训练，**不改、不提交、不删除** |
| `settings.json`、`browser_data/`、`replays/`、`log/`、`models/*.pth`、`mitm_config/` | 均为 gitignore 的运行时/隐私数据 |

### 2.2 线程铁律（最常见的崩溃源）

| 规则 | 违反后果 | 正确做法 |
|---|---|---|
| GUI 线程**不得**直接访问 Rust `mjai_bot.state` | `Already mutably borrowed` 崩溃 | 读 `bot_manager._get_state_snapshot()`（bot 线程预先转存的纯数据） |
| GUI 线程**不得**直接 `page.evaluate` | Playwright 跨线程异常 / HUD 卡死 | `browser._action_queue.put(...)`，由 BrowserThread 执行 |
| `bot/local/bot_local.py` 的 `self.lock` **必须是 `RLock`** | 普通 `Lock` 会自锁死锁 → BotThread 卡死 → 无推荐、无预警 | 保持 `threading.RLock()` |
| 改包必须发生在**转发前**（`mitm.websocket_message` 内） | 客户端收到旧数据 | 已在 `_apply_skin_unlock()` 中处理顺序 |

### 2.3 依赖版本陷阱

| 项 | 必须 | 原因 |
|---|---|---|
| `onnx` | **`==1.16.2`** | 新版要求 `protobuf>=6.31`，会顶掉 `protobuf<5` 破坏 **mitmproxy** |
| `protobuf` | `>=4.25,<5` | mitmproxy 10.2.4 硬要求 |
| `torch` | `2.4.1+cpu` | 2.15 缺 `VCRUNTIME140_THREADS.dll` |
| `riichi` | `>=0.1.1`（PyPI） | 仓库内 `libriichi/*.pyd` 在 Python 3.12 上加载失败，用 `riichi` 包替代 |

### 2.4 浏览器/HUD 约定

- **不用 `--kiosk`**（多显示器下不生效，窗口只有 864×569）
- **不读 `window.innerWidth` 设 HUD 尺寸**（会污染 HUD 几何导致布局错乱）
- HUD canvas 必须 `pointerEvents='none'`（否则挡住打牌点击）

---

## 3. 验证命令（全部实测可用）

```bash
# 全量测试（当前基线：134 passed）
.venv-test/Scripts/python.exe -m pytest tests/ -q

# 版本
.venv-test/Scripts/python.exe main.py --version        # 0.6.0

# 语法检查（不执行，最快）
.venv-test/Scripts/python.exe -m py_compile <file.py>

# 导入探测
.venv-test/Scripts/python.exe -c "import sys;sys.path.insert(0,'.');import <module>"

# ONNX 导出（A-1）
.venv-test/Scripts/python.exe scripts/export_onnx.py models/mortal_official.pth

# 自托管 MJAPI 服务
.venv-test/Scripts/python.exe mjapi_server.py --model models/mortal_official.pth --port 4001
```

**改完代码的验收动作**：`pytest tests/ -q` 必须仍为 134 passed（或更多，但**不能少**）。

---

## 4. 高频错误速查表

| 现象 | 根因 | 修法 |
|---|---|---|
| `Already mutably borrowed` | GUI 线程碰了 Rust `mjai_bot.state` | 改用 `_get_state_snapshot()` |
| 推荐牌 + 概率全没 / HUD 卡在"向听6" | `bot_local.py` 用了普通 `Lock` 自锁死锁 | 改 `threading.RLock()` |
| HUD 完全不出 | overlay 没启动 / JS 报错 | 看日志 `pageerror`；查 `js_draw_*` 里变量是否声明（曾因缺 `GLOW` 报 `ReferenceError`） |
| HUD 位置错 / 挡打牌 | canvas 没设 `pointerEvents='none'` 或全屏尺寸污染 | 见 §2.4 |
| 全屏不生效 | 用了 `--kiosk` 或读 `innerWidth` | 用 `--window-size` + `viewport`，见 §2.4 |
| 角色全黑 / 点开无立绘 | 皮肤 ID 算错（`4000101` ≠ `400101`） | 正确规则：`'40' + str(charid)[4:] + '01'` |
| 装扮（手的样式）选了不显示 | `ReqSaveCommonViews.views` 是**裸 ViewSlot**（无 `index`/`values`） | 直接遍历 ViewSlot 字段 |
| 换装后掉线 | `ResLogin` 无 `contract` 字段，误清空了缓存的 contract | contract 只从 `ReqLoginBeat` 提取 |
| 系统 Edge 起不来 | CDP 版本跨度过大（Playwright 1.42 vs Edge 158） | 自动回退 `bundled`；设置改为「自带 Chromium」 |
| ONNX 后端没生效 | `.onnx` 与 `.pth` 不同名 / 缺少 `.json` 元数据 | 用同目录同名；看日志 `4P engine backend:` |
| 装 onnx 后 mitmproxy 崩 | onnx 顶掉了 protobuf | `pip install onnx==1.16.2 "protobuf>=4.25,<5"` |
| 证书未安装 / 启动报错 | 装根证书需管理员 | 用管理员首次启动，或看 `mitm_config/` |
| 模型 size mismatch 775 vs 1012 | 假模型（obs=775） | 换正版 V4 模型（obs=1012） |

---

## 5. 改动纪律

1. **先跑测试再改**：确认改动前基线是 134 passed
2. **改完再跑测试**：不能出现新的 failed
3. **不提交运行时数据**：`models/*.pth`、`models/*.onnx`、`settings.json`、`browser_data/`、`replays/`、`log/`、`static_cache/`、`mitm_config/`
4. **提交信息用中文**，格式参照现有 `git log`：`fix: xxx` / `feat: xxx` / `docs: xxx`
5. **推送方式**（本机已验证）：
   ```bash
   TOKEN=$(gh auth token)
   git -c http.proxy= -c https.proxy= push "https://x-access-token:${TOKEN}@github.com/mitsuki97/MahjongCopilot.git" main
   ```
   （系统代理 `127.0.0.1:7890` 关闭时需用 `-c http.proxy=` 直连）

---

## 6. 关键文件索引

| 想看什么 | 去哪个文件 |
|---|---|
| 程序入口 | `main.py` |
| 总编排（线程、消息循环） | `bot_manager.py` |
| 抓包/改包 | `mitm.py` |
| 协议解析 | `liqi.py` + `liqi_proto/liqi_pb2.py` |
| 局面状态机（liqi→mjai） | `game/game_state.py` |
| 模型推理（torch） | `bot/local/engine.py`、`bot/local/model.py` |
| 模型推理（ONNX） | `bot/local/onnx_engine.py` |
| 浏览器 + HUD | `game/browser.py`、`game/hud_style.py` |
| 自动打牌 | `game/automation.py` |
| 预警规则 | `game/warning_rules.py` |
| 牌效分析 | `game/analyzer.py` |
| 全解锁改包 | `game/skin_unlock.py` |
| 设置项定义 | `common/settings.py` |
| 中英文文案 | `common/lan_str.py` |
| GUI | `gui/main_gui.py`、`gui/settings_window.py` |
