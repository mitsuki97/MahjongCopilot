# 归档文档索引（docs/archive/）

这里存放**已完成或已过时**的一次性方案/评估文档，仅供追溯，**不是当前有效信息**。

> 当前有效文档见：
> - [AGENTS.md](../AGENTS.md) — AI 调试入口
> - [docs/ARCHITECTURE.md](../ARCHITECTURE.md) — 架构与线程模型
> - [docs/DEBUGGING.md](../DEBUGGING.md) — 排查手册
> - [docs/CONFIGURATION.md](../CONFIGURATION.md) — 设置项参考
> - [optimization_checklist.md](../../optimization_checklist.md) — 待办清单（已核实）

| 文件 | 内容 | 归档原因 |
|---|---|---|
| `execution_plan_2026-12-01.md` | 全面测试+优化执行清单 | 已执行完毕，结论并入 `optimization_checklist.md` |
| `pending_fixes.md` | 未修复/待跟踪项 | 已核实并合并进 `optimization_checklist.md` |
| `packaging_plan.md` | 打包分发路线 A/B/C 评估 | 已落地（B1 绿色包 + 轻量包），见 `make_portable*.ps1` |
| `skin_unlock_plan.md` | 全解锁技术方案 | 已实现，见 `game/skin_unlock.py` |
| `warning_display_plan.md` | 预警呈现方案 | 已实现（雷达/徽章），见 `game/hud_style.py` |
| `vision-only-plan.md` | 纯视觉+复用 Mortal 方案 | 已实现，见 `vision_launcher.py` |
| `architecture_assessment_2026-12-02.md` | 非 Python 架构可行性评估 | 结论已采纳（走 A→B 路线，不做全重写） |

## 仍保留在根目录/活跃位置的有效文档

| 文件 | 说明 |
|---|---|
| `AGENTS.md` | **AI 入口**，硬约束 + 速查表 |
| `docs/ARCHITECTURE.md` `docs/DEBUGGING.md` `docs/CONFIGURATION.md` | 三大参考手册 |
| `optimization_checklist.md` | 待办清单（2026-12-02 已核实） |
| `agent.md` | 装机备忘（依赖/证书踩坑，仍有价值） |
| `readme.md` | 项目说明 + 开发测试指引 |
| `train-mortal-guide.md` | 模型训练指南（仍在用，尤其三麻训练） |
| `feature_proposals.md` | 功能提案（部分待做） |
| `model_hunting_2026.md` | 外部模型调研（参考） |
| `model_comparison_report.md` | 新旧模型强度对比结论 |
| `warning_system_plan.md` | 预警系统设计（规则仍在演进） |
