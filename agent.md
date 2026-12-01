# MahjongCopilot 部署备忘（换机快速重建）

> 本文档记录 2026-11-30 在本机（Windows 11 / Python 3.12.8）从零跑通源码时踩过的坑与结论。
> 目标：换一台电脑时能照着做，避免重复排查。
> 项目版本：v0.6.0；仓库：`https://github.com/mitsuki97/MahjongCopilot.git`（upstream: latorc/MahjongCopilot）

---

## 0. 一句话结论

1. **源码里没有 `cert.cer` 是正常的**——它是运行时由 mitmproxy 生成的（生成在 `mitm_config/mitmproxy-ca-cert.cer`，该目录被 `.gitignore` 排除）。
2. 报「找不到证书 / 主进程发生错误」的真正原因是：**安装证书到 Windows 根证书存储需要管理员权限**。
3. 用管理员权限启动后，证书一次性装好，以后普通权限也能用。
4. AI 模型必须有**正版且与代码匹配**的文件：Mortal V4 / version 4 / obs=1012。第三方卖家卖的 5MB 模型是无效的（obs=775）。
5. 三麻（3P）支持文件是 Akagi Discord 捐赠者限定，公开渠道下载不到。

---

## 1. 环境要求与推荐配置

| 项目 | 推荐值 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 x64 | 本文基于 Windows 11 |
| Python | **3.11 推荐**；本机 3.12.8 也能跑 | 3.12 需要额外处理（见下文） |
| 虚拟环境 | `.venv-test`（项目内） | 所有命令用 `.venv-test\Scripts\python.exe` |
| 权限 | 首次启动必须管理员 | 安装 MITM 根证书用 |

注意：仓库原版 `requirements.txt` 里 `torch==2.2.1` 在 Python 3.12 上难以安装，已改为 `torch>=2.2.1`，实际安装 **2.4.1+cpu**（2.15 太新会缺 `VCRUNTIME140_THREADS.dll` 导致导入失败，见坑 #3）。

---

## 2. 换机完整部署步骤（照做即可）

### 步骤 1：准备源码与虚拟环境
```bat
cd /d E:\project\MahjongCopilot
python -m venv .venv-test
```

### 步骤 2：安装依赖（建议逐条装，便于定位失败）
```bat
:: mitmproxy（证书/代理核心）
.venv-test\Scripts\python.exe -m pip install mitmproxy==10.2.4 -i https://pypi.tuna.tsinghua.edu.cn/simple --trusted-host pypi.tuna.tsinghua.edu.cn

:: protobuf（原 requirements.txt 漏写！liqi_pb2.py 必需）
.venv-test\Scripts\python.exe -m pip install protobuf -i https://pypi.org/simple

:: requests / numpy / pillow / tkhtmlview / playwright
.venv-test\Scripts\python.exe -m pip install requests numpy pillow tkhtmlview -i https://pypi.org/simple
.venv-test\Scripts\python.exe -m pip install playwright==1.42.0 -i https://pypi.org/simple

:: Chromium 浏览器内核（程序要显示游戏画面）
set PLAYWRIGHT_BROWSERS_PATH=0
.venv-test\Scripts\python.exe -m playwright install chromium

:: riichi（4P 引擎必需；Python 3.12 上自带的 libriichi.pyd 加载失败，用它替代）
.venv-test\Scripts\python.exe -m pip install riichi --find-links https://github.com/shinkuan/Akagi/releases/expanded_assets/v0.1.1-libriichi

:: torch：装 2.4.1 CPU 版，不要用 2.15
.venv-test\Scripts\python.exe -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu

:: 安装后验证
.venv-test\Scripts\python.exe -c "import torch, riichi, mitmproxy, google.protobuf, playwright, numpy, PIL, tkhtmlview; print('deps OK')"
```

> 国内网络慢时，把 `-i https://pypi.org/simple` 换成清华源。torch 建议用官方 CPU 索引（约 200MB）。

### 步骤 3：放模型文件（详见第 3 节）
把正版 4P 模型放到 `models/` 目录，并在 `settings.json` 里设置：
```json
"model_type": "Local",
"model_file": "mortal_official.pth"
```

### 步骤 4：启动
**双击 `start.bat`** → UAC 弹窗点「是」。脚本会自动提权、补装缺失依赖并用 `.venv-test` 启动。
（不要用全局 `python main.py`，全局环境是空的。）

---

## 3. 模型来源（关键！）

### 4P 模型（已解决）
- **要求**：Mortal V4，`version=4`，`obs_shape=1012`，conv_channels/num_blocks 从模型 config 自动读取。
- **本次下载**：从公开仓库 `caizizhen/cai_Akagi` 下载，文件 `mjai_bot/mortal/mortal.pth`（125MB）：
  ```
  https://media.githubusercontent.com/media/caizizhen/cai_Akagi/refs/heads/main/mjai_bot/mortal/mortal.pth
  ```
  另在 Hugging Face 有同类模型：`Yuchen1457/mortal-582500`（obs 1012，但本机网络连不上 HF）。
- **校验**：SHA256 = `72a7f6ee41da09694bf5a7539498000232b9897791ce957ae16ce984ad8b7e32`（与 GitHub API 记录一致）。
- 下载后重命名为 `models/mortal_official.pth`，实测可成功创建引擎：
  `Created bot: Local Mortal Bot. Supported Modes: [GameMode.MJ4P]`
- **注意**：`torch.load` 用 pickle，模型来源务必可信。更稳妥的渠道是 Akagi 官方 Discord（见下）。

### 无效模型（警惕）
- 原来 `models/` 里的 `mortal(3).pth` / `mortal(4).pth` 只有 5MB、内容完全相同、哈希一致。
- config 写着 `version=4`，但权重 obs=775（合法版本应 938/942/934/1012）——**是伪造/残缺文件，第三方卖家处购得**。
- 本项目及模型本身是开源免费的（riichi 库启动时会打印反诈提示："你可能被騙了，請退款、檢舉並差評賣家"）。
- 已重命名为 `_INVALID_*.bak` 标记，不要使用。

### 3P 模型与库（未解决，需自行获取）
- 官方说明（https://mjcopilot.com/help）：三麻支持文件（`bot_3p_0.1.1.zip` 里的 `libriichi3p` pyd/so 文件 + 3P 模型 pth）**仅限 Akagi Discord 捐赠者**在 `#bot-3p-zip` 频道获取。
- Akagi Discord：https://discord.gg/Z2wjXUK8bN
- 本项目官方帮助：https://mjcopilot.com/help
- 放法：把 zip 里 `libriichi/` 目录下所有 pyd/so 文件放到 `libriichi3p/` 下（**不要有子目录**），所需文件名格式为 `libriichi3p-3.12-x86_64-pc-windows-msvc.pyd`；3P 模型放 `models/`，设置项「本地模型文件(三麻)」选择它。
- 只要 4P 能创建成功，程序就不会报"本地模型加载错误"，3P 缺文件只影响三麻模式。

---

## 4. 踩坑清单（按出现顺序）

### 坑 #1：源码里找不到 cert.cer /「主进程发生错误」
- 现象：界面显示「主进程发生错误!」或提示找不到证书。
- 真相：证书不是源码资源，是 mitmproxy 运行时生成在 `mitm_config/`（被 .gitignore 排除）。实测生成只需 0.5 秒，远低于代码 5 秒超时。
- 根因：`common/utils.py:install_root_cert()` 用 `certutil -addstore Root` 写系统根证书存储，**普通权限报 `0x80070005 ERROR_ACCESS_DENIED`**。
- 解决：管理员权限启动（`start.bat` 自动提权）。验证日志：`Installed MITM certificate successfully`。

### 坑 #2：缺依赖一串报错（ModuleNotFoundError）
按报错顺序补齐：`google.protobuf`（requirements.txt 漏写！）→ `playwright` → `numpy/PIL` → `tkhtmlview` → `torch` → `riichi`。
- `riichi` 必需的原因：仓库自带的 `libriichi.pyd` 是绑特定 Python 版本的编译产物，在 3.12 上报 `DLL load failed`，代码 fallback 到 `import riichi`。
- `riichi` 不在 PyPI，要用 requirements.txt 里的 `--find-links`（Akagi GitHub release）。

### 坑 #3：torch 2.15 装上了却导入失败
- 现象：`OSError: [WinError 126] ... shm.dll`，深入排查发现 `torch_cpu.dll` 依赖 `VCRUNTIME140_THREADS.dll`，系统 VC++ 运行库（14.32）没有这个新 DLL。
- 解决：降到 `torch==2.4.1+cpu`，实测导入正常（`torch 2.4.1+cpu`）。**不要装 2.15**。

### 坑 #4：Python 3.12.8 被 libriichi3p 断言拒绝
- 现象：`AssertionError: Python version must be 3.12 or lower`。
- 根因：`libriichi3p/__init__.py` 原写法 `sys.version_info <= (3, 12)` 对 `(3,12,8)` 返回 False（因为 3.12.8 > 3.12.0）。
- 已修复：`sys.version_info[:2] <= (3, 12)`。修复后错误变成"缺 .pyd 文件"，属预期的资源缺失。

### 坑 #5：本地模型加载错误（size mismatch 775 vs 1012）
- 现象：`size mismatch for encoder.net.0.weight: [32, 775, 3] vs [32, 1012, 3]`。
- 根因：第三方卖家的假模型，obs=775 与 riichi 0.1.1 的 version 4（1012）不符。
- 解决：换正版模型（第 3 节），已实测 4P 引擎创建成功。

### 坑 #6：start.bat 双击"没反应"
- 根因：UTF-8 + LF 换行的中文 bat 被 Windows cmd 按 GBK 解析，中文变乱码当命令执行，一闪而过。
- 解决：`start.bat` 改为**纯 ASCII + CRLF 换行**，并自动提权。已验证执行正常。

---

## 5. 本机验证过的最终状态（2026-11-30）

| 项目 | 状态 |
|---|---|
| MITM 服务 / 证书 | ✅ 已装到系统根证书存储 |
| GUI 启动 | ✅ 正常 |
| 4P 本地模型 | ✅ 正版模型，引擎创建成功 |
| 3P | ❌ 缺 Discord 限定文件（需自行获取） |
| Chromium | ✅ 装在默认缓存 `C:\Users\<用户>\AppData\Local\ms-playwright\chromium-1105`（playwright 1.42.0 需要） |

日志位置：`log/majsoul_copilot_*.log`，排查问题时优先看里面的 `WARNING ... exc_info` 完整堆栈。

---

## 6. 本仓库相对上游的改动（本次会话）

| 文件 | 改动 |
|---|---|
| `requirements.txt` | 补 `protobuf>=4.25`；`torch==2.2.1` → `torch>=2.2.1` 并加注释 |
| `libriichi3p/__init__.py` | 修复 Python 3.12.x 断言 bug（`[:2]`） |
| `start.bat`（新增） | 纯 ASCII + CRLF；自动补依赖 + UAC 提权启动 |
| `agent.md`（本文） | 部署备忘 |
| `settings.json`（本地，被 gitignore） | 4P 指向 `mortal_official.pth` |
| `models/`（本地，被 gitignore） | 正版模型 + `_INVALID_*.bak` 假模型 |

> 注意：工作区里 48 个文件显示 modified 只是 LF/CRLF 换行符差异（checkout 时产生），**不是真实改动**，不要提交。用 `git diff --ignore-space-at-eol --stat` 可确认真实改动只有上述文件。

---

## 7. 免费在线模型 / 胜率功能（2026-12-01 调研 + 落地）

### 在线模型现状
- MJAPI / MJAI Server（作者 9ns4esyx）本身是**免费**的：用户名/Secret 留空会自动注册；公共端点也支持试用码 `FREE_TRIAL_SPONSORED_BY_MJAPI_DiscordID_9ns4esyx`（`/user/trial`，每 24h 2000 次事件，仅 canary-v1/baseline）。
- 但两个官方域名当前均不可用（实测 2026-12-01：稳定域名 Cloudflare 1033，临时域名连接失败）。官方 2025-07 公告称已迁到临时服务器、模型大幅减少，服务端**未开源**，无法自建原版。
- 状态监控页：https://mjai-status.7xcnnw11phu.eu.org/

### 本项目落地方案（完全免费、无需外网）
1. **自托管 MJAPI 兼容端点**：`python mjapi_server.py --model models/mortal_official.pth --port 4001`
   - 用本地 Mortal 模型包一层 HTTP 服务，实现 `/user/*`、`/mjai/list|start|act|batch|stop|usage`。
   - 设置里把「MJAPI URL」填 `http://127.0.0.1:4001`、模型类型选 MJAPI 即可对接；也可给别的 MJAPI 客户端用。
   - 只监听 127.0.0.1；`--host 0.0.0.0` 才对外（注意风险）。
2. **影子在线模型**：设置中勾选「影子在线模型(仅提示不出牌)」并填端点 URL。主 bot 仍用本地模型出牌，影子端点异步对比推荐，分歧显示在 HUD（`🆚 在线推荐 X ≠ 本地 Y`）。超时/失败静默降级。
3. **实时胜率/顺位概率**：`game/winrate.py`（本地启发式，基于向听/进张/点数的蒙特卡洛），HUD 显示 `🎯 和牌x% 放铳y% | 顺位 a/b/c/d%`，并附模型置信度。设置项「显示胜率/顺位概率(粗略)」可关。
4. **MjapiClient 增强**：用 `requests.Session` 复用 TCP（官方指南要求）；支持试用码；`probe()` 探活。
5. **免费开源权重备选**：`mortal-582500.pth` / `mortal_298k.pth` 放 `models/` 用 `eval_models.py` 评测后再换。

> 提示：第三方端点会把牌谱发往对方服务器，有账号/隐私风险；自托管端点无此问题。

---

## 8. 参考链接

- MahjongCopilot 帮助：https://mjcopilot.com/help
- MahjongCopilot GitHub：https://github.com/latorc/MahjongCopilot
- Akagi（含模型获取说明）：https://github.com/shinkuan/Akagi
- Akagi Discord（模型/3P 文件）：https://discord.gg/Z2wjXUK8bN
- 正版 4P 模型直链：https://media.githubusercontent.com/media/caizizhen/cai_Akagi/refs/heads/main/mjai_bot/mortal/mortal.pth
- Hugging Face 备选模型：https://huggingface.co/Yuchen1457/mortal-582500
