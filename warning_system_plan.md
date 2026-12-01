# 规则驱动预警系统方案规划（2026-12-01）

## 目标
把现有"按固定轮次/单一花色占比"的简单预警，升级为**多维度规则引擎**：
- 综合副露数、牌河、宝牌、立直、巡目、点数
- 对手"吃碰后只剩 4 张手牌"这类强信号要能识别
- 输出"对手最可能胡什么（疑似役种 + 高危牌集合）"
- 防御/进攻两套规则，可在 HUD 开关

## 核心原则（先说清边界）
- **不作弊**：不看对手手牌（mjai 里是 `?`），全部基于公开信息推断
- **输出是概率/倾向**，不是结论；UI 统一用"疑似/倾向/风险高"
- **规则可解释**：每条预警要能告诉用户"因为什么触发"（如"副露3次+饼子占80%"）
- **性能**：每次决策时算，规则必须轻量（纯计数/集合运算，毫秒级）

---

## 第一步：补数据层（前置，必须做）

现有数据 (`game/game_state.py:KyokuState`)：
- ✅ `discards_by_player`：每家牌河（normalize 后的牌集合）
- ✅ `player_reach`：立直旗标
- ✅ `doras_ms`：宝牌指示牌
- ✅ `turn`：巡目（≈ discard_count//4+1）
- ✅ `player_scores`：点数（`GameState.player_scores`）
- ❌ **对手副露（吃/碰/杠）—— 无记录**（`game_state.py:470-505` 只生成 MJAI 消息喂 bot，没存）
- ❌ **副露牌的具体内容 —— 无记录**
- ❌ 各家立直后的新增牌河时间序列 —— 只有集合，无先后

### 改动 1：`KyokuState` 新增字段
```python
self.melds_by_player: list[list[dict]] = [[] for _ in range(4)]
# 每项: {'type':'chi'|'pon'|'daiminkan'|'ankan'|'kakan', 'tiles':[mjai牌...], 'called':牌, 'seat':副露者}
self.discard_order_by_player: list[list[str]] = [[] for _ in range(4)]  # 牌河时序（早巡/晚巡判断）
```

### 改动 2：`game_state.py` 副露处理处记录
- `LiqiAction.ChiPengGang`（L470-505）：已有 `actor`/`consumed_mjai`/`tile_mjai`/type → 追加到 `melds_by_player[actor]`
- `LiqiAction.AnGangAddGang`（L509-551）：同理记 ankan/kakan
- `LiqiAction.DiscardTile`（L406-448）：追加 `tile_mjai` 到 `discard_order_by_player[actor]`

> 这是整个方案的地基。没有副露数据，"吃碰剩4张"和役种推断都做不了。

---

## 第二步：规则引擎（game/warning_rules.py 新建）

设计一个 `WarningEngine`，输入一个简单的 `BoardView`（从 KyokuState + GameInfo 组装），输出 `list[Warning]`。

### 数据结构
```python
@dataclass
class BoardView:
    seat: int                       # 我的座位
    turn: int                       # 巡目
    discards: list[list[str]]        # 每家牌河时序
    melds: list[list[dict]]          # 每家副露
    reach: list[bool]               # 立直旗标
    dora_indicators: list[str]
    scores: list[int]
    my_hand34: list[int]
    my_shanten: int
    my_ukeire: int
    furiten: bool                   # 我方振听

@dataclass
class Warning:
    kind: str        # 'defense'|'offense'|'field'
    level: str       # 'info'|'warn'|'danger'
    title: str       # '下家疑似清一色'
    reason: str      # '副露2次均为饼子 + 牌河饼子占80%'
    tiles: list[str] # 相关高危牌（防御时）
```

### 规则清单（每条 = 一个函数，返回 Warning | None）

#### A. 防御类（核心）

| 规则 ID | 触发条件 | 输出 | 优先级 |
|---|---|---|---|
| `R1_melds_low_tiles` | 对手副露数 ≥2 且手牌剩余 ≤4（=3副露）→ 几乎听牌 | "⚠ {家}副露3次，仅余4张，极可能已听牌" | 高 |
| `R2_chinitsu` | 牌河+副露中某花色占比 ≥0.65 且总数 ≥8 | "疑似清一色/混一色" + 该花色高危牌 | 高 |
| `R3_yakuhai_pon` | 对手碰了 P/F/C 或场风/自风 | "役牌碰，有役，打牌注意" | 中 |
| `R4_kokushi` | 牌河字牌种类 ≥6 且无副露顺子 | "疑似国士无双，字牌危险" | 中 |
| `R5_chiitoi` | 牌河成对牌种类 ≥5 且无副露 | "疑似七对子，对子牌危险" | 中 |
| `R6_dora_heavy` | 对手牌河/副露中宝牌指示的下一张出现 ≥2 | "疑似宝牌路线，打点高" | 中 |
| `R7_multi_reach` | ≥2 家立直 | "多家立直，优先现物/筋" | 高 |
| `R8_late_reach` | 对手在 ≥10 巡后才立直 | "晚立直，可能大牌/愚形，谨慎" | 中 |

#### B. "最可能胡什么"推断（你的核心诉求）

不做单一结论，而是输出**按概率排序的候选役种 + 对应高危牌**：
```python
def infer_opponent_hand(board, seat) -> list[YakuGuess]:
    # YakuGuess = {'yaku':'清一色','confidence':0.8,'danger_tiles':['1p'...]}
```
规则：
- 花色集中 → 清一色/混一色候选
- 役牌碰 → 役牌候选
- 字牌多且散 → 国士候选
- 对子多 → 七对候选
- 副露多+宝牌 → 一般高打点候选
- 结合副露数推剩余手牌张数 → 听牌可能性（`4 - 3*副露数`）

综合思路：每种候选役给一个**启发式分数**（0-1），取 top2 展示；把该役种下最可能的待牌（该花色/该字牌/宝牌）标为高危。

#### C. 进攻类

| 规则 | 触发 | 输出 |
|---|---|---|
| `O1_tenpai` | `my_shanten==0` | "已听牌：X 剩余 N 枚" |
| `O2_ukeire_dry` | `my_ukeire < 8` | "进张枯竭，考虑转防守" |
| `O3_riichi_timing` | 听牌且无振听、巡目 ≤8 | "可立直（早巡收益高）" |
| `O4_furiten` | `my_furiten` | "已振听，立直无法荣和" |
| `O5_win_miss` | 我的听牌在某家牌河里（现物） | "对该家荣和无望" |

#### D. 场况类

| 规则 | 触发 | 输出 |
|---|---|---|
| `F1_low_score` | 我方点数 < 8000 | "被飞风险，避免铳大牌" |
| `F2_rank_push` | 我方 4 位且接近 3 位 | "需争一，别缩" |
| `F3_endgame` | `turn >= 12` | "终盘，保现物" |

### 引擎调度
```python
class WarningEngine:
    def __init__(self, settings): ...
    def evaluate(self, board: BoardView) -> list[Warning]:
        warnings = []
        for rule in RULES:
            if not rule.enabled(settings): continue
            w = rule.check(board)
            if w: warnings.append(w)
        return sorted(warnings, key=lambda w: LEVEL_ORDER[w.level])
```
规则注册用列表，方便开关和扩展。

---

## 第三步：接入与呈现

### 数据流
```
game_state (记录副露/牌河时序)
    → bot_manager._build_board_view()   # 组装 BoardView
    → WarningEngine.evaluate()
    → browser.overlay_update_analysis(warnings_to_lines(warnings))
```
- 复用现有的 `hud_style.js_draw_analysis` 面板（不用新建 UI）
- 分析面板按 防御 → 进攻 → 场况 分组显示，最多 6 行（避免刷屏）
- 每条 warning 一行：`⚠ 下家副露3次仅余4张，疑似已听牌`
- 高危牌可以像现有 AI 候选一样标注在舍牌建议旁（可选，第二步做）

### 设置
- 新增 `enable_warning_engine`（总开关，默认开）
- 复用 `hud_data_mode`（实时/仅复盘/关闭）
- 可选：每类规则单独开关（先不做，避免过度复杂）

---

## 第四步：验证方案

1. **单元测试**：为每条规则造 BoardView 测试（触发/不触发），特别是 R1（副露3次剩4张）、R2（花色占比）、R7（多家立直）
2. **对照测试**：`infer_opponent_hand` 用几手典型牌谱（清一色/役牌/国士）验证推断合理性
3. **性能测试**：每巡 evaluate 耗时应 < 5ms（纯计数运算）
4. **渲染测试**：HUD 面板零 JS 错误（复用已有 playwright 方法）

---

## 工作量与优先级

| 阶段 | 内容 | 估时 |
|---|---|---|
| 1 | 数据层（副露/牌河时序记录） | 小 |
| 2 | 规则引擎 + BoardView + 核心防御规则（R1-R8） | 中 |
| 3 | "最可能胡什么"推断 | 中 |
| 4 | 进攻/场况规则 + HUD 接入 | 小 |
| 5 | 测试验证 | 小 |

建议顺序：**1 → 2（防御规则） → 4（接入） → 推断 → 测试**，先让"副露剩4张/清一色"这类强信号生效，再逐步加推断。

---

---

## ✅ 已确定的设计决策（2026-12-01 grillme 结果）

| 决策项 | 你的选择 | 落地含义 |
|---|---|---|
| 输出详略 | **分级显示** | HUD 显示一句话概要；详情（触发原因/候选役种/高危牌）放桌面控制台 |
| 阈值策略 | **先用固定值** | 花色占比 0.65、副露 2 次等先写死合理默认，跑起来再调；不做设置项 |
| 胡牌推断 | **候选役种+置信度** | 输出如"清一色 75% / 役牌 40%" + 高危牌；非精确听牌 |
| 规则范围（第一批） | **副露剩4张/听牌 + 清一色/役种推断 + 多家立直/晚立直** | 先做防御类 R1-R8；进攻 O1-O5 / 场况 F1-F3 **暂缓** |
| 提醒方式 | **HUD 面板持续 + 顶部醒目横幅** | 概要常驻分析面板；高危预警(R1/R7)额外触发顶部红色横幅；不做声音 |

### ⚠️ "分级显示"的技术约束（重要）
现有 HUD 是 **canvas + `pointerEvents='none'`（鼠标穿透）**，无法响应悬停/点击，所以"悬停展开详情"**在当前架构下做不到**。
分级显示的落地方式调整为：
- **第一级（HUD）**：每行一句话概要，如 `⚠ 下家副露3次仅余4张，疑似已听牌`
- **第二级（桌面控制台）**：MainGUI 新增"预警详情"区，显示完整 `reason` + 候选役种置信度 + 高危牌列表
- 若将来要真正的悬停交互，需把预警面板改成可交互 DOM 浮层（局部脱离 canvas，工作量较大，本轮不做）

### 调整后的工作量
| 阶段 | 内容 | 状态 |
|---|---|---|
| 1 | 数据层（副露/牌河时序记录） | ✅ 完成 |
| 2 | 防御规则 R1-R8（副露剩4张、清一色、役牌、国士、七对、宝牌、多家立直、晚立直） | ✅ 完成 |
| 3 | 候选役种+置信度推断 | ✅ 完成 |
| 4 | HUD 概要 + 顶部横幅 + HUD角落按钮详情浮层 + 桌面预警详情区 | ✅ 完成 |
| — | 进攻 O1-O5 / 场况 F1-F3 / 可调阈值 | **暂缓** |

**实际落地的"分级显示"**（按用户 grillme 选择）：
- HUD 分析面板：一句话概要（最多4条）
- HUD 顶部横幅：danger 级预警（如副露3次/多家立直）
- HUD 角落 `ⓘ` 小按钮：点击展开详情浮层（触发原因 + 候选役种置信度 + 高危牌）——canvas 主体仍穿透，仅此按钮是小 DOM
- 桌面控制台：新增「🛡 预警详情」只读区，完整详情（与 HUD 浮层同源）

**新增文件**：`game/warning_rules.py`；**改动文件**：`game/game_state.py`(数据层)、`bot_manager.py`(引擎接入)、`game/browser.py`(DOM按钮/浮层)、`gui/main_gui.py`(桌面详情区)、`common/settings.py`+`lan_str.py`+`gui/settings_window.py`(总开关 `enable_warning_engine`，默认开)。

**验证**：R1/R2/R3/R7/R8 规则单测 + 候选役种推断测试全部通过；角落详情按钮 DOM 交互（点击展开/收起）Playwright 测试通过；全量 py_compile 通过。

**使用**：设置→「学习与防御 HUD」→「规则预警(防御)」开关（默认开）；对局中预警常驻分析面板，高危弹顶部横幅，点 HUD 左上角 ⓘ 看详情，桌面控制台同步显示。

> 说明：副露数据记录（`game_state.py`）仍是地基，你虽未在选项中单独确认，但这是实现 R1 等规则的必要条件，将随第一批一起做。
