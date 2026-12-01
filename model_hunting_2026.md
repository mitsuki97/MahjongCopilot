# 更强麻将模型调研清单（2026-11-30，第二轮网络恢复后深挖更新）

背景：用户已完成自训模型 vs 官方基线的 1v3 配对评测（1200 局，自训弱约 10pt）。
本清单回答"网上有没有胜率更高的四麻/三麻模型"，按**能否下载 + 能否塞进 MahjongCopilot**分层。

> MahjongCopilot 本地模型要求：Mortal V4，`version=4`、`obs=[1012,34]`、46 动作、`current_dqn` 等字段齐全的 `.pth`。
> 不满足这些的权重，即使更强也不能直接替换 `models/` 里的文件。

---

## 🔥 第二轮深挖的三个关键新发现（2026-11-30）

1. **Epsilon-Prism 4P 权重已公开**（2026-11-05）：[GitHub release](https://github.com/KoutaChan/Epsilon/releases/tag/epsilon-prism-v760)，权重 MIT，代码 GPL-3.0。
   - 下载：`epsilon-prism-v760.zip`（7.1MB，SHA256 `d1c269fb…`）或 `epsilon-prism-1.0-SNAPSHOT-all.jar`（18.6MB）。
   - 模型：1.94M 参数，纯自对战约 4860 万半庄训练（不用人类牌谱），天凤东南战规则。
   - **强度**：RiichiLab 近两月排名第 9（R=1895，平均顺位 2.405，6124 局）——但这是"自报"的强者 arena，与 Mortal 无法直接换算。release 有 benchmark 图但页面未展开文字。
   - **不能塞进 MahjongCopilot**：Java + DJL/PyTorch 的 jar/zip 权重，非 Mortal V4 `.pth` 格式；需 Java 21 + libtorch 2.11。
   - 作者明确禁止用于在线对局作弊/赌博。

2. **Epsilon-Prism 3P（三麻）权重也已公开**（2026-11-16，pre-release）：[GitHub release](https://github.com/KoutaChan/Epsilon/releases/tag/epsilon-prism-3p-u3-v413)。
   - 下载：`epsilon-prism-3p-u3-v413.zip`（18MB，SHA256 `63094459…`），权重 MIT。
   - 模型：4.89M 参数，纯自对战约 5180 万半庄，天凤三麻东南战。
   - benchmark 标注 **N/A**（作者未公布强度数据）。
   - 同样非 MahjongCopilot 格式，需 Java 21 运行。

3. **Mortal 官方强度表（100 万局 1v3 重复对局）拿到**，可作为"Mortal V4 基线到底多强"的标尺：
   - 4.1c/4.1b/4.1a 对 4.0：avg_pt 分别 +0.25 / +0.38 / +0.42（挑战者视角），差距很小；
   - 4.0 对 3.1：avg_pt +1.23；3.1 对 akochan：+1.89；akochan 侧 -5.67。
   - 这些是**官方内部版本对比**，权重均未公开，只作参考。
   - 来源：[Mortal 官方强度页](https://mortal.ekyu.moe/perf/strength.html)。

---

## 一、四麻（4P）

### A. 能下载、且可能直接兼容（优先尝试）

| 模型 | 关键事实 | 强度证据 | 来源 |
|---|---|---|---|
| `mortal-582500.pth`（Yuchen1457） | Mortal V4，582,500 steps，obs `[1012,34]`，46 动作，DQN 输出 47；SHA256 `738e0d6e…`；Akagi integration 使用的 checkpoint | 步数远多于你的 30k~52k；但是否强于你手里的基线**未知**，需实测 | [HuggingFace](https://huggingface.co/Yuchen1457/mortal-582500) |
| `mortal_298k.pth`（Akagi-MjaiBot-Mortal） | Mortal V4，298k steps | koba 的测评中用它替换"同梱的不太强"的 mortal.pth，说明 298k 明显强于早期权重 | [koba::blog](https://kobalab.net/liulian/blog/mjai-test-server) |
| 你当前的 `mortal_official.pth` | 来自 caizizhen/cai_Akagi 的 `mjai_bot/mortal/mortal.pth`，125MB，SHA256 `72a7f6ee…7e32` | 社区野权重，**不是** Mortal 官方原始权重（官方从未公开） | [agent.md](agent.md) / [下载源](https://media.githubusercontent.com/media/caizizhen/cai_Akagi/refs/heads/main/mjai_bot/mortal/mortal.pth) |

### B. 有强评测数据，但拿不到权重 / 不兼容

| 模型 | 强度证据 | 可得性 | 来源 |
|---|---|---|---|
| Mortal 官方 v4.1a/b/c | v4.1b 对比 akochan 约 +2.6pt/局，推测天凤 9 段以上；v4.1 对 v4.0 平均顺位 2.485~2.494 | ❌ 作者证实**任何官方权重都未公开** | [Qiita](https://qiita.com/Cryolite/items/ca471277c4a45e06f820) / [namu.wiki](https://ja.namu.wiki/w/Mortal(%eb%a7%88%ec%9e%91%20%ec%97%94%ec%a7%84)) |
| NAGA アナンタ / ウロボロス（2026-10） | 42 万半庄 AI 对战中，比旧十段 NAGA 稳定段位 +1.67~+2.08（特上式）；アナンタ避四、ウロボロス争一 | ❌ 付费解析服务，无权重 | [Qiita](https://qiita.com/Cryolite/items/ca471277c4a45e06f820) |
| LuckyJ（腾讯） | 天凤特上 1321 战达十段，稳定段位 10.68，显著高于 Suphx 8.74 —— 人类对局公认最强记录 | ❌ 不公开 | [Qiita](https://qiita.com/Cryolite/items/ca471277c4a45e06f820) |
| Suphx（微软） | 稳定段位 8.74 | ❌ 不公开 | 同上 |
| RiichiLab 头部 bot（zero-test2 / Mootal / NO.24 等） | 2026-11-07 公开 API：zero-test2 R=2073 平均顺位 2.069；Mootal R=2044 / 2.071；NO.24 R=1982 / 2.182 | ❌ 平台规则是"不上传权重到服务器"，拿不到 | [RiichiLab](https://riichi.dev/docs) / [Qiita](https://qiita.com/Cryolite/items/ca471277c4a45e06f820#2) |
| Epsilon-Prism v760（4P） | RiichiLab 近两月第 9，R=1895，平均顺位 2.405（6124 局）；纯自对战 4860 万半庄，1.94M 参数 | ✅ 权重 MIT / 代码 GPL-3.0，**2026-11-05 已公开**，但格式是 Java jar/zip，非 Mortal V4 `.pth` | [GitHub release](https://github.com/KoutaChan/Epsilon/releases/tag/epsilon-prism-v760) / [RiichiLab](https://qiita.com/Cryolite/items/ca471277c4a45e06f820#2) |
| TanyaoDojo（Twu31） | 严格 1v3（对 Mortal v4 基线，100k 局）：headline `-4.66±0.535`；最强 anchored value line `-0.75`（paired +1.75, z=2.58）；即从零训练的 JAX 模型**最多与 Mortal v4 基线打平，多数更弱** | ✅ MIT，但 `.pkl`（JAX/Flax），**不兼容** MahjongCopilot | [HuggingFace](https://huggingface.co/Twu31/TanyaoDojo) |
| `hhim8826/mortal3-b40c192` | Mortal **v3** 四麻，obs 与 v4 不同 | ✅ 但版本不兼容 | [码力雷达](https://www.maliradar.cn/discover?topic=game-ai&sort=newest) |

---

## 二、三麻（3P）

MahjongCopilot 的三麻模式原生只认 `libriichi3p` 的 `.pyd` + 三麻 `.pth`（obs≈775），且三麻支持文件在 Akagi Discord 限 Donor 获取。

| 方案 | 强度 | 权重可得性 | 接入难度 | 来源 |
|---|---|---|---|---|
| Akagi Discord Donor `bot_3p_0.1.1.zip` + 三麻 pth | 官方推荐路径，与本项目配套 | ❌ 需 Discord Donor 资格 | ✅ 原生支持（拿到即可用） | [mjcopilot.com/help](https://mjcopilot.com/help) |
| Mateces/mortal-sanma | 无公开强度数据；AGPL-3.0，三人版 libriichi | 代码开源，releases 仅 cp314 Linux `.so` | ❌ 需自编译 Windows py3.12 `.pyd` | [GitHub](https://github.com/Mateces) |
| VictorZXY/Meowjong | 首个三麻深度 RL AI（2022 CoG 论文），5 CNN 预训练 + self-play RL | 代码开源，权重情况需查 releases | ❌ 非 Mortal 格式 | [GitHub](https://github.com/VictorZXY/Meowjong) |
| **Epsilon-Prism 3P u3-v413** | 无 benchmark（作者标 N/A）；4.89M 参数，纯自对战 5180 万半庄，天凤三麻东南战 | ✅ **权重 MIT，2026-11-16 已公开**（zip 18MB）；但 Java jar/zip 格式 | ❌ 非 MahjongCopilot 格式，需 Java 21 | [GitHub release](https://github.com/KoutaChan/Epsilon/releases/tag/epsilon-prism-3p-u3-v413) |
| Gandhara2077/MahjongAI-Sanma-Training | 完整三麻训练管线（01-07 脚本） | 代码开源 | ❌ 需自训 | GitHub |
| 极雀 Gokujan 三麻：RIGEL 1.4 / NOVA 1.2 / HALO 1.2 / MAGNETAR 1.2 | RIGEL 1.4 在百万局直对中"明显领先基线"；NOVA 一位率最高；HALO 避三；MAGNETAR 高打点 | ❌ 付费会员服务，无权重下载 | ❌ | [极雀模型介绍](https://gokujan.com/posts/models-overview) |
| Akagi v3 内置纯 Rust 三麻 | 2026-11-07 起内置模型支持四人/三人自动切换 | 内置二进制（非 `.pth`） | ❌ 格式与 MahjongCopilot 不同 | [开源榜](https://kaiyuanbang.cn/zh-hant/repo/shinkuan-akagi.html) |

> 线索：你项目里那个被标为"假模型"的 5MB `obs=775` 权重，很可能正是**三麻模型**——775 是三麻观测维度，
> 缺的只是能加载它的 `libriichi3p` 编译产物。见 [Meowjong 论文](https://github.com/VictorZXY/Meowjong) 对三麻编码的说明。
> 但权重来源不可信（第三方卖家），加载前务必确认哈希与出处。

---

## 三、结论与建议

1. **"最强"和"能下载"基本不重叠**：LuckyJ / NAGA 新型 / 极雀 / RiichiLab 头部 bot 都是闭源或付费服务，拿不到权重。
2. **能直接塞进 MahjongCopilot 的候选只有 Mortal V4 野权重**：`mortal-582500` 与 `mortal_298k`。它们训练步数（30 万~58 万）远高于你自训的 3~5 万，是最值得实测的"可能更强"对象。
   - 注意 Epsilon-Prism 4P/3P 虽然强度有数据支撑，但**权重格式不兼容**，不能放进 `models/`。想用它们只能单独跑 jar 做牌谱分析，或自行改造成 MJAI bot。
3. **不要指望自训轻松超过 Mortal v4 基线**：TanyaoDojo 用 JAX +  heavier RL、10 万局严格评测，最强也就与 Mortal v4 打平（-0.75pt），多数版本更弱。你自训弱 10pt 属于正常水平。
4. **可立即执行的验证**：下载 `mortal-582500.pth` 放进 `models/`，用上一轮产出的 `eval_models.py` + `parse_eval.py` 做 1v3 配对（challenger=582500，champion=你现在的 `mortal_official.pth`），1200 局约 17 分钟即可得出"到底强多少、是否显著"的结论。
5. **三麻**：最省事是搞到 Akagi Discord Donor 文件；想走开源就从 `mortal-sanma` 编译 cp312 Windows `.pyd`，再用那个 obs=775 权重试加载。

### 安全提示
`torch.load` 使用 pickle，**只加载可信来源的 `.pth`**。582500 / 298k 来自 HuggingFace 与开源仓库，相对可信；第三方卖家的 5MB 模型已确认是假货，勿用。
