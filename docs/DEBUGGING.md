# 调试手册（DEBUGGING）

> 按症状查。每条给出：现象 → 可能原因 → 验证命令 → 修法。
> 前置阅读：[`ARCHITECTURE.md`](ARCHITECTURE.md)（尤其第 4 节线程模型）。

---

## 1. 五分钟诊断流程

按顺序做，每步都有明确产出。

### Step 1：程序跑起来了吗

```bash
# 看进程
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | Where-Object {$_.CommandLine -like '*MahjongCopilot*main.py*'} | Select-Object ProcessId"

# 看端口（MITM 代理）
powershell -NoProfile -Command "Test-NetConnection 127.0.0.1 -Port 11018"
```

### Step 2：看最新日志

```bash
ls -t log/*.log | head -1
```
Windows 下用资源管理器打开 `log/` 按时间排序也行。

日志已开 `DEBUG` 级别（`common/log_helper.py` `config_logging`）。
**优先 grep 这些关键字**：

| 关键字 | 含义 |
|---|---|
| `Traceback` / `exc_info` | 有异常堆栈（最重要） |
| `SKIN UNLOCK ENABLED` | 全解锁是否注入成功 |
| `Browser launched with channel=` | 浏览器实际用了哪个内核 |
| `4P engine backend:` | 推理后端是 torch 还是 onnx |
| `modify failed` | 改包失败（会被吞，需要主动看） |
| `pageerror` | 页面 JS 报错（HUD 问题必看） |
| `Cannot find model file` | 模型路径错 |
| `Error launching the browser` | 浏览器启动失败 |

```bash
grep -inE "traceback|error|failed|warn" log/<最新>.log | tail -40
```

### Step 3：依赖是否完好

```bash
.venv-test/Scripts/python.exe -c "import torch, riichi, mitmproxy, google.protobuf, playwright, numpy, PIL; print('deps OK')"
```

若失败，检查 `pip list | grep -E "protobuf|onnx|torch|mitmproxy"`：
- `protobuf` 必须是 `4.x`（<5）
- `onnx` 若装了，必须 `==1.16.2`

### Step 4：证书装了吗

```bash
ls mitm_config/mitmproxy-ca-cert.cer
```
存在 ≠ 已装进系统根证书。判断方式：日志里有 `MITM certificate already installed` 才算装好。
没装 → **用管理员权限启动一次**。

### Step 5：模型对不对

```bash
ls -lh models/*.pth
.venv-test/Scripts/python.exe -c "
import torch
s=torch.load('models/mortal_official.pth',map_location='cpu',weights_only=True)
print('version:',s['config']['control']['version'])
print('conv/blocks:',s['config']['resnet']['conv_channels'],s['config']['resnet']['num_blocks'])
"
```
期望：`version: 4`、`192 40`。若是 `version: 1` 或 obs≠1012，模型不匹配。

---

## 2. 按症状排查

### 2.1 HUD 完全不出

| 可能原因 | 验证 | 修法 |
|---|---|---|
| overlay 未启动 | 日志有 `Bot manager attempting turning on browser overlay` | 设置里开 `enable_overlay` |
| 页面 JS 报错 | grep `pageerror` | 看 `game/hud_style.py` 生成的 JS，检查变量是否声明（历史 bug：`GLOW is not defined`） |
| canvas 未插入 | 浏览器 F12 控制台执行 `document.querySelectorAll('canvas').length` | 确认 `_action_start_overlay` 被调用 |
| 页面还没加载完就画了 | 日志看 `Page error` | 等页面 `is_page_normal()` |

**快速验证 JS 是否合法**（不启游戏，纯语法渲染）：
```bash
.venv-test/Scripts/python.exe -c "
import sys;sys.path.insert(0,'.')
from game import hud_style as HS
js = HS.js_draw_guide('cv', 2560, 1440, '切 5m', 'Opt', [('切 7s',0.3)])
print(len(js), 'chars'); print(js[:200])
"
```

### 2.2 HUD 位置错 / 挡住打牌

| 原因 | 修法 |
|---|---|
| canvas 没设 `pointerEvents='none'` | 检查 `_action_start_overlay` |
| 全屏尺寸污染（曾读 `innerWidth` 覆盖成 1280×720） | 确认没有 `window.innerWidth` 相关代码 |
| 拖动偏移存坏了 | 设置 → 重置 HUD 面板位置；或删 `settings.json` 里 `hud_panel_positions` |
| `hud_panel_mode` 设成 `static` | 改回 `drag` |

### 2.3 AI 推荐一直空白（无推荐牌/概率）

**这是最高频问题。**

| 可能原因 | 验证 | 修法 |
|---|---|---|
| **`bot_local.py` 的 lock 不是 RLock（死锁）** | 日志 BotThread 无输出、HUD 冻结 | 确认 `self.lock = threading.RLock()` |
| 模型文件缺失 | grep `Cannot find model file` | 放模型到 `models/` |
| 模型 version/obs 不匹配 | 见 Step 5 | 换正版 V4 模型 |
| ONNX 后端加载失败 | grep `ONNX backend unavailable` | 看回退日志，或改 `model_backend=torch` |
| 不在自己的回合 | 正常行为（只在轮到自己时推荐） | — |

**死锁专项回归测试**：
```bash
.venv-test/Scripts/python.exe -m pytest tests/test_bot_react_batch.py -v
```
该测试用 5 秒超时检测 `react_batch` 自锁。

### 2.4 预警不显示

| 可能原因 | 修法 |
|---|---|
| `enable_warning_engine` 关闭 | 设置里打开 |
| `warning_display` 设为 `off` | 改为 `radar` / `badges` / `both` |
| 未到 `alert_turn` 巡目 | 正常（默认第 8 巡后才警戒） |
| 规则阈值太保守（无危险信号） | 正常行为，不是 bug |

```bash
.venv-test/Scripts/python.exe -m pytest tests/test_warning_rules.py tests/test_threat_display.py -v
```

### 2.5 全屏不生效（窗口很小）

**根因（已修复过两次）**：
- ❌ 用 `--kiosk`：多显示器下不生效，窗口变 864×569
- ❌ 读 `window.innerWidth` 同步 HUD 尺寸：把几何污染成 1280×720

正确做法：`--window-size=W,H` + `viewport={'width':W,'height':H}` + `--window-position=0,0`。

验证：日志应有 `Fullscreen mode: HUD uses configured size 2560x1440`。

### 2.6 系统 Edge 起不来

| 原因 | 验证 | 修法 |
|---|---|---|
| CDP 版本跨度过大 | 日志 `Browser launch failed for channel=msedge` | 自动回退 `bundled`；或设置改「自带 Chromium」 |
| Edge 未安装 | `ls "/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"` | 装 Edge 或用 bundled |
| profile 被占用 | 日志提示 profile 锁 | 关闭残留 Edge 进程，或删 `browser_data/profile_msedge` |

日志关键字：`Browser channel setting=msedge, attempt order=['msedge', 'bundled']`

### 2.7 ONNX 后端没生效

```bash
# 检查文件是否成对
ls -l models/*.onnx models/*.json

# 手动构造引擎，看报错
.venv-test/Scripts/python.exe -c "
import sys;sys.path.insert(0,'.')
from bot.local.onnx_engine import get_onnx_engine
e=get_onnx_engine('models/mortal_official.pth')
print(e, e.version, e.obs_shape)
"
```

| 原因 | 修法 |
|---|---|
| 没有同名 `.onnx` | 跑 `scripts/export_onnx.py` |
| 缺 `.json` 元数据 | 重新导出（会自动生成） |
| onnxruntime 未装 | `pip install onnxruntime` |
| `model_backend` 还是 `torch` | 设置里改；或 `auto` |

日志应有 `4P engine backend: onnx (models/mortal_official.onnx)`

### 2.8 全解锁不生效 / 角色黑屏

| 现象 | 根因 | 修法 |
|---|---|---|
| 完全没生效 | `enable_skin_unlock` 关闭，或改包器未注入 | 看日志有没有 `SKIN UNLOCK ENABLED`；改完需**重启程序** |
| 角色全黑、点开无立绘 | 皮肤 ID 算错（`4000101` 不存在，正确是 `400101`） | 规则：`'40' + str(charid)[4:] + '01'` |
| 装扮（手的样式）选了不显示 | `ReqSaveCommonViews.views` 是裸 `ViewSlot`（无 `index`/`values`），旧代码解析抛异常 | 直接遍历 ViewSlot 字段 |
| 换装后掉线 | `ResLogin` 无 `contract`，误清空缓存 | contract 只从 `ReqLoginBeat` 提取 |
| 界面空白（装扮页） | 用本地空 views 覆盖了服务端全量列表 | 用 `_merge_saved_views()` 保留全量 |

```bash
.venv-test/Scripts/python.exe -m pytest tests/test_skin_unlock.py tests/test_skin_unlock_audit_fixes.py tests/test_skin_config_persist.py -v
```

### 2.9 掉线 / 卡在登录

| 原因 | 修法 |
|---|---|
| 证书未装（管理员权限问题） | 管理员启动一次 |
| 上游代理配置错 | 检查 `upstream_proxy` 设置 |
| MITM 端口被占用 | 换 `mitm_port`（默认 11018） |
| 心跳被误改（历史 bug） | 确认真实 `loginBeat` 原样放行 |

### 2.10 打包后跑不起来

| 原因 | 修法 |
|---|---|
| `PLAYWRIGHT_BROWSERS_PATH=0` 未设 | `run.ps1` 已设；手工运行时自行 `set` |
| 模型没随包 | 模型单独发，放 `models/` |
| `settings.json` 路径不一致 | `common/settings.py` 用绝对路径 |
| 缺 `datas`/`hiddenimports` | `MahjongCopilot.spec` 当前为空，需补 |

---

## 3. 静态检查命令集（AI 常用）

```bash
# 1) 语法检查（最快，不执行）
.venv-test/Scripts/python.exe -m py_compile game/browser.py

# 2) 导入探测（验证依赖关系无环）
.venv-test/Scripts/python.exe -c "import sys;sys.path.insert(0,'.');import bot_manager"

# 3) 单个测试文件
.venv-test/Scripts/python.exe -m pytest tests/test_skin_unlock.py -q

# 4) 只跑匹配的用例
.venv-test/Scripts/python.exe -m pytest tests/ -q -k "backend"

# 5) 显示失败详情
.venv-test/Scripts/python.exe -m pytest tests/ -q --tb=short

# 6) 收集所有测试（不执行）
.venv-test/Scripts/python.exe -m pytest tests/ --collect-only -q | tail -3

# 7) 检查设置项默认值
grep -n "_get_value" common/settings.py | head -40

# 8) 检查某关键字在代码里的所有出现
ops_grep / grep -rn "关键字" --include="*.py" .
```

---

## 4. 日志与产物位置

| 内容 | 路径 |
|---|---|
| 运行日志 | `log/majsoul_copilot_<日期>_<时间>.log` |
| 牌谱 | `replays/*.jsonl.gz` |
| 静态缓存 | `static_cache/`（可清空重下） |
| 浏览器 profile | `browser_data/`（删掉会丢登录态） |
| MITM 证书 | `mitm_config/mitmproxy-ca-cert.cer` |
| 全解锁配置 | `skin_unlock_config.json` |

**注意**：`log/`、`replays/`、`browser_data/`、`static_cache/`、`mitm_config/` 均被 gitignore，
`settings.json` 也是。排查时不要误以为"文件丢了"。

---

## 5. 无法在本会话验证的事项（沙箱限制）

DSH 沙箱下浏览器进程无法启动，报：
```
Sandbox cannot access executable. 拒绝访问 (0x5)
```
因此以下必须在**正常桌面环境**验证：
- 浏览器（含系统 Edge/Chrome）实际启动
- HUD 在游戏页面的真实渲染
- 自动化点击坐标是否对齐
- 证书安装（需 UAC）

AI 在此类环境中应改为：
1. 用 `pytest` 覆盖纯逻辑
2. 用 `py_compile` / 导入探测覆盖语法与依赖
3. 生成 JS 字符串并静态检查（不注入浏览器）
