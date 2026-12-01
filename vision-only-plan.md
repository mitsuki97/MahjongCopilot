# 纯视觉 + 复用 Mortal 模型方案（低封号风险）

> 目标：不修改 MahjongCopilot 一个字，另起一个纯视觉项目，截屏识别牌面 → 生成 MJAI 事件流 → 复用已训练的 Mortal 模型出建议。
> 全程不启动 MITM、不装根证书、不代理游戏 HTTPS 流量，把封号风险降到最低。
> 本文基于 2026-12-01 对 MahjongCopilot 源码的实证核对写成。

---

## 0. 一句话结论

**可行，且模型能 100% 复用。** 关键发现：`libriichi.mjai.Bot` 是一个 MJAI 协议状态机，你只要按序喂标准麻将事件，它**内部自动构造 1012 维 obs** 并调用模型出建议——外部完全不需要碰 obs。视觉项目的真正工作是把画面转成"顺序正确、完整的 MJAI 事件流"。

---

## 1. 为什么这个方案能降风险（以及不能降什么）

### 风险来源分析
MahjongCopilot 的主要风险特征是它自身运行的 **mitmproxy**：
- 在系统根证书存储装 MITM CA 证书
- 代理游戏的所有 HTTPS WebSocket 流量
- 这些从网络侧/系统侧都是可检测特征

### 本方案消除的风险
- ✅ 不启动 mitmproxy
- ✅ 不装根证书
- ✅ 不代理任何网络流量
- ✅ 不注入游戏进程、不修改游戏内存
- ✅ 只读屏幕像素（和人眼看屏幕等价）

### 诚实说明：风险降低 ≠ 零
- 第三方辅助程序本身可能违反游戏 ToS，风险由用户自担
- 纯截图在无遮挡、默认皮肤下识别率高，但动画中/换皮肤/窗口遮挡会掉准确率
- **对手手牌永远识别不到**（隐藏信息）——但 MJAI 协议里对手手牌本来就是 `?`，不影响模型输入

---

## 2. 核心架构（已实证）

```
┌──────────────────────────────────────────────┐
│  MahjongVision（新项目，独立运行）             │
│                                              │
│  ① 截屏 (mss / PIL ImageGrab / cv2)           │
│  ② 牌面识别 (ViT 分类模型)                     │
│  ③ MJAI 事件流生成器（有状态、按序）            │
│  ④ libriichi.mjai.Bot + 复用 .pth 权重         │
│     └─ 内部自动构造 obs(1012,34) → 出建议      │
│  ⑤ 显示层（自建 overlay / 小窗口）             │
└──────────────────────────────────────────────┘
         │ 只读引用（不改一个字）
         ▼
E:\Code\MahjongCopilot\
  ├─ models\my_mortal.pth         ← 自训练权重（或 mortal_official.pth）
  ├─ bot\local\engine.py          ← get_engine() 加载 .pth
  ├─ bot\local\model.py           ← Brain / DQN 网络定义
  └─ common\mj_helper.py          ← meta_to_options() 解析建议
```

### 实证记录（2026-12-01），captain 实测
```python
import riichi, json
from bot.local.engine import get_engine
eng = get_engine('models/my_mortal.pth')       # ✅ 加载自训练模型成功
eng.name = 'mortal'
b = riichi.mjai.Bot(eng, 0)
b.react(json.dumps({'type':'start_kyoku', ..., 'can_act':False}))  # → None（只更新状态）
r = b.react(json.dumps({'type':'tsumo','actor':0,'pai':'6s'}))
# → {"type":"reach","meta":{"q_values":[...],"mask_bits":...,"shanten":0,...}}
```
关键结论：
- `start_kyoku` 带 `can_act:False` 只更新状态不触发决策
- `tsumo` 触发真实推理，输出带 q_values / shanten / mask_bits
- `riichi.consts.obs_shape(4) = (1012, 34)`，`ACTION_SPACE = 46`
- `mjai.Bot.react()` 文档明确：`can_act` 或事件里的 `can_act:False` 可强制只更新状态不反应

---

## 3. 需要识别的 MJAI 事件（完整性 = 关键）

`mjai.Bot` 是有状态的状态机。**事件漏了、顺序错了，构造的 obs 就错，建议也会错。** 必须按时间顺序生成以下事件：

| 事件 | MJAI type | 识别来源 | 难度 |
|---|---|---|---|
| 开局 | `start_kyoku` | 场风/局/本场/庄家/宝牌指示/各家分数 | ⭐⭐ |
| 摸牌（自己） | `tsumo` actor=self | 手牌区新增牌 | ⭐ |
| 打牌（各家） | `dahai` | 牌河按序 | ⭐⭐ |
| 摸牌（他人） | `tsumo` actor=other, pai=`?` | 轮次/牌河变化推断 | ⭐⭐ |
| 吃/碰/杠 | `chi`/`pon`/`kan`（+`ankan`/`kakan`） | 副露区 | ⭐⭐⭐ |
| 立直 | `reach` + `reach_accepted` | 立直棒/牌竖倒 | ⭐⭐ |
| 宝牌翻开 | `dora` | 宝牌指示区变化 | ⭐ |
| 和牌/流局 | `hora`/`ryukyoku` | 结算画面 | ⭐⭐ |
| 拔北（三麻） | `nukidora` | —（本项目先做四麻） | — |

### 让自己回合出建议的最简事件序列
```json
{"type":"start_kyoku","bakaze":"E","dora_marker":"3m","honba":0,
 "kyoku":1,"kyotaku":0,"oya":0,"scores":[25000,25000,25000,25000],
 "tehais":[["1m","2m",...13张],["?"]*13,["?"]*13,["?"]*13],"can_act":false}
{"type":"tsumo","actor":0,"pai":"6s"}
```
→ bot.react() 输出 `dahai`/`reach` 建议，再用 `meta_to_options()` 转成可读牌+概率。

> 实证：上述序列在 my_mortal.pth 上实测输出 `{"type":"reach","meta":{"q_values":[...],"shanten":0,...}}`，证明闭环成立。

---

## 4. 牌面识别方案选型

### 推荐：复用开源 ViT（准确率高、省训练）
| 项目 | 说明 |
|---|---|
| [krmin/mahjong_vision](https://huggingface.co/krmin/mahjong_vision) | ViT 牌面分类，测试准确率 **99.67%** / F1 0.9966，apache-2.0 |
| [pjura/mahjong_vision](https://huggingface.co/pjura/mahjong_vision) | 同源模型，权重约 343MB |
| [mahjong-sight](https://github.com/MuYangv/mahjong-sight) | 现成工具：自动定位窗口、识别手牌+副露、给切牌建议，**只读不点击**，可参考其 ROI/参数设计 |
| [cvmaj](https://github.com/yangruihan/cvmaj) | SIFT 特征配准，对窗口缩放/边框鲁棒，可参考其画面定位 |

### 备选：模板匹配（零模型、轻量但脆）
- 34 种牌面小图 + mask，固定 ROI 逐张比对
- MahjongCopilot 已有可复用代码：`game/img_proc.py` 的 `img_avg_diff(base, input, mask)`（带 mask 忽略区域）
- 优点：无依赖、快；缺点：换皮肤/牌背/缩放会失效

### 画面定位
- 若只截 MahjongCopilot 的浏览器 viewport（固定 16:9，如 3840×2160），坐标可直接按 16×9 归一化（项目里 `Positions` 就是这么做的）
- 若截独立游戏窗口，参考 cvmaj 的 SIFT 配准：把截图重投影到标准模板坐标

---

## 5. 工程分阶段（建议里程碑）

### 阶段 1：最小闭环（1–2 天）⭐ 先做这个
- [ ] 新项目骨架 `E:\Code\MahjongVision\`
- [ ] 只读引用 MahjongCopilot 的 engine / model / mj_helper（sys.path 加入项目根，不修改任何文件）
- [ ] 截屏 → 手工标注/临时假数据喂 MJAI 事件 → 调 `libriichi.mjai.Bot.react()` → `meta_to_options()` 打印建议
- [ ] **验收**：喂一段真实对局手牌，日志输出合理的切牌建议（q_values/shanten 与 MITM 版一致）

### 阶段 2：视觉识别自己手牌（2–3 天）
- [ ] 下载 ViT 权重（343MB），本地推理
- [ ] 定位手牌 ROI（底部 13–14 张），逐张分类
- [ ] 处理赤 5（5mr/5pr/5sr）、牌重叠、摸牌动画
- [ ] **验收**：连续识别 10 手牌，准确率 ≥ 95%

### 阶段 3：完整 MJAI 事件流（2–3 天，最难）
- [ ] 牌河按序识别 → `dahai` 事件（各家、顺序）
- [ ] 副露识别 → `chi`/`pon`/`kan` 事件
- [ ] 立直/宝牌/开局信息 → 对应事件
- [ ] 做"状态机 + 差分检测"：只在新牌出现时产生事件，避免重复/漏帧
- [ ] **验收**：录一段真实对局回放，生成的事件流喂 bot 后建议与 MITM 版一致

### 阶段 4：显示层（1 天）
- [ ] 自建 overlay（参考本项目 `game/browser.py` 的 canvas 绘制 + HUD 样式）
- [ ] 显示建议牌 + 概率 + 向听数 + 现物标记（复用本项目的 genbutsu 逻辑）
- [ ] **验收**：画面上实时显示建议，无 MITM 进程

### 阶段 5：风险与稳定性收尾（1 天）
- [ ] 确认无 mitmproxy / 根证书 / 代理进程
- [ ] 皮肤/缩放/遮挡的降级提示
- [ ] 长时间运行稳定性（内存、帧率）

**总计约 7–10 个工作日**（阶段 1 先验证核心假设，1–2 天就能知道值不值得继续）。

---

## 6. 依赖与环境

```txt
# 新项目 requirements.txt（建议）
torch                      # 复用现有 2.4.1+cpu / 或 2.14.1+cu126
riichi>=0.1.1              # libriichi.mjai.Bot，从 Akagi release 装
transformers               # ViT 牌面分类
pillow, numpy, opencv-python
mss                        # 截屏（Windows 快）
# 无需 mitmproxy / playwright / protobuf / pydivert
```

模型文件：直接引用 `E:\Code\MahjongCopilot\models\my_mortal.pth`（自训练）或 `mortal_official.pth`。

---

## 7. 关键风险与对策

| 风险 | 对策 |
|---|---|
| 识别漏牌/错序导致 obs 错 | 差分检测 + 事件去重 + 置信度过滤；错时宁可不喂 |
| 识别延迟跟不上牌局节奏 | 只识别变化区域（增量），ViT 单牌分类 <50ms |
| 换皮肤/牌背识别失效 | 用默认皮肤；或为常用皮肤各备一套 ROI/模板 |
| 对手手牌不可见 | 属预期，MJAI 里也是 `?`，不影响 |
| ToS 风险 | 只读不点击；不上传任何数据；风险自担 |

---

## 8. 与现有项目的边界

- **MahjongCopilot 保持原样**：所有已有改动（端口 11018、协议兼容、genbutsu/警戒/横幅）不受影响
- **新项目只读引用**：通过 `sys.path.insert(0, r'E:\Code\MahjongCopilot')` 后 `from bot.local.engine import get_engine` 等，不写原项目任何文件
- **两个项目可并存**：MITM 版与纯视觉版各自独立运行，按场景切换

---

## 9. 参考链接

- 原项目加载逻辑：`E:\Code\MahjongCopilot\bot\local\engine.py:94`（get_engine）
- MJAI Bot 状态机：`bot\bot.py:97`（`libriichi.mjai.Bot(engine, seat)`）
- 建议解析：`common\mj_helper.py:218`（meta_to_options）
- 牌面识别模型：[krmin/mahjong_vision](https://huggingface.co/krmin/mahjong_vision) · [pjura/mahjong_vision](https://huggingface.co/pjura/mahjong_vision)
- 现成视觉工具参考：[mahjong-sight](https://github.com/MuYangv/mahjong-sight) · [cvmaj](https://github.com/yangruihan/cvmaj)
- MJAI 协议：https://mjai.app
