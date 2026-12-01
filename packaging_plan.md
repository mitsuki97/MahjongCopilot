# 打包分发可行性评估（2026-12-01）

目标：发给别人测试，不用装 Python 环境。

## 现状体检

| 项 | 状态 | 说明 |
|---|---|---|
| PyInstaller | ❌ 未安装 | `.venv-test` 里没有，需先 `pip install pyinstaller` |
| `.spec` 文件 | ⚠️ 过于简陋 | `datas=[]`、`hiddenimports=[]`，资源/模型/浏览器都不会被打包 |
| 依赖体积 | 🔴 巨大 | venv 共 **1,766 MB**，其中 torch **1,112 MB**、playwright 浏览器 **289 MB** |
| 模型 | ⚠️ 125 MB ×2 | `models/` 被 .gitignore，打包需显式加入 |
| 硬编码绝对路径 | ✅ 仅评测脚本 | `eval_models.py`/`parse_eval.py`/`read_tb.py` 用 `/home/administrator`，非运行时，不影响 |
| 运行时路径解析 | ✅ 打包友好 | `common/utils.py` 用 `sys._MEIPASS.parent`（onedir 模式下 = exe 所在目录，OK） |
| 原生依赖 | 🔴 高风险 | torch / mitmproxy / riichi(pyd) / playwright chromium 全是原生库，PyInstaller 经常漏 hook |

## 三条路线

### 路线 A：PyInstaller onedir（真·编译）
- 产物：`dist/MahjongCopilot/` 文件夹（exe + _internal），约 **2 GB**
- 优点：对方双击 exe 即用，不装 Python
- 缺点：
  - 首次打包要装 PyInstaller + 反复调 spec（hiddenimports、datas）
  - torch/mitmproxy/playwright 极易打包失败或运行崩溃
  - 2 GB 传输不便（压缩包也要 ~1 GB）
  - **必须在同版本 Windows + 同 Python 3.12 上打，跨版本可能崩**
- 适合：长期分发

### 路线 B：绿色便携包（推荐测试用）⭐
- 把整个项目 + `.venv-test` 直接 zip（约 **1.5 GB 压缩后**）
- 对方解压后双击 `一键运行.bat`
- 优点：
  - **零打包风险**——就是我们现在跑通的环境原样搬迁
  - 保留全部功能（浏览器、MITM、模型、HUD）
  - 出问题对方改 Settings 方便
- 缺点：
  - 体积大
  - 对方机器最好也是 Win10/11 x64（Python 3.12 原生模块 ABI 一致）
  - `.venv-test` 里 record 的 Python 路径是绝对路径——需验证搬迁后是否失效（venv 里 `pyvenv.cfg` + Scripts 用相对路径，通常可搬迁；但 playwright 环境变量要重设）
- 适合：**快速给几个人测试**

### 路线 C：源码 + 一键安装脚本
- zip 只含源码（几 MB），对方双击 `安装.bat` 装依赖
- 优点：体积极小、透明
- 缺点：对方要联网下载 ~1.5 GB 依赖、可能踩我们踩过的坑

## 我的建议
测试阶段走 **路线 B（绿色便携包）**：现在环境是跑通的，原样打包成功率最高。
后续要正式分发再投入 PyInstaller。

## 打包前要处理的共性问题（两条路线都要）
1. `settings.json` 里的账号 token / API key 要清空再发（隐私）
2. `mitm_config/` 证书别带（对方要自己装/自动生成）
3. `browser_data/`（浏览器 profile/登录态）别带
4. `log/`、`replays/` 清空
5. 确认 `PLAYWRIGHT_BROWSERS_PATH=0` 在对方机器生效（脚本已设置）

## ✅ 最终决定（2026-12-01）
- 走 **B1 绿色便携包**（源码 + .venv-test，模型单发外置）
- 只打四麻 Copilot，不带 MahjongVision
- 隐私全清：账号/token、浏览器 profile、MITM 证书、日志、牌谱全部不进包
- 打包脚本：`make_portable.ps1`；产物：`dist_release/MahjongCopilot_portable.zip`（约 922 MB）
- 已实测：包内 venv python/Chromium 齐全、无模型、settings 密钥为空
- 对方操作：解压 → 把 .pth 放进 models/（默认名 mortal_official.pth）→ 双击 一键运行.bat

---

## 模型单发后的打包方案（2026-12-01 更新）

用户选择：模型文件单独发送，程序包不含模型。此时包体大幅缩小，方案如下：

### 方案 C1：源码包 + 安装脚本（模型外置）⭐ 推荐
- 包内容：源码 + `install.bat`/`install.ps1` + `一键运行.bat`/`run.ps1` + 干净 `settings.json` + **空 `models/` 目录**
- 体积：**几 MB**
- 对方操作：解压 → 双击 `install.bat`（联网装依赖）→ 把收到的 `.pth` 丢进 `models/` → 双击 `一键运行.bat`
- 关键：`bot/factory.py` 用 `sub_file(Folder.MODEL, settings.model_file)`，模型名默认 `mortal_official.pth`；
  若对方改文件名，需在设置里改 `model_file`（或在 `settings.json` 直接改）
- 优点：最小包、透明、出错好排查

### 方案 A1：PyInstaller onedir + 模型外置
- 包内容：`dist/MahjongCopilot/`（exe + _internal），**不含模型**
- 体积：约 **1.5-2 GB**（torch 1.1G + 浏览器 289M 是大头）
- 对方操作：解压 → 把 `.pth` 放进 `MahjongCopilot/models/` → 双击 exe
- 关键：`common/utils.py:105` 用 `sys._MEIPASS.parent`（onedir = exe 所在目录），所以 `models/` 放 exe 旁边能被找到
- 风险：torch/mitmproxy/playwright/riichi 的原生库打包易漏，需反复调 spec
- 优点：对方完全不用装 Python

### 方案 B1：绿色 venv 包 + 模型外置
- 包内容：源码 + `.venv-test` 整个目录，**不含模型**
- 体积：压缩后约 **1.3-1.5 GB**（venv 1.7G 压缩）
- 对方操作：解压 → 放 `.pth` 到 `models/` → 双击 `一键运行.bat`
- 优点：零安装、成功率最高（就是当前跑通的环境原样搬迁）
- 风险：venv 是否可跨机器搬迁（一般可以，但 playwright 环境变量脚本会重设）

### 我的推荐
先走 **C1**——包只有几 MB，发起来最快；模型你单独发，对方丢进 `models/` 就行。
如果对方不想装 Python/嫌联网下载麻烦，再考虑 B1（绿色包）或 A1（exe）。

### 模型文件名约定（重要）
`settings.json` 默认 `model_file = "mortal_official.pth"`。发模型时：
- 要么让对方把文件**改名为 `mortal_official.pth`** 放进 `models/`（最省事）
- 要么告诉对方在设置窗口「本地模型文件(四麻)」里选实际文件名
