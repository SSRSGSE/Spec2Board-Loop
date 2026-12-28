---
name: spec2board-loop
description: 使用 Spec2Board-Loop 与嘉立创 EDA 专业版 MCP（easyeda-gateway）执行“导出 → 任务书与网表/BOM/固件审计 → 分级自动修复 → 复检收敛”硬件验证闭环。
---

# Spec2Board-Loop AI 硬件闭环工作流

当用户要求检查、修复或验证嘉立创 EDA 专业版硬件工程（含 `spec.toml`）时，严格按以下 4 步执行闭环，禁止跳过导出校验或盲改高危电路。纯检查只读执行；`--apply-safe` 仅在用户明确授权本地固件编辑时使用；修改 EDA 原理图或库前必须取得该操作的明确授权。

## 第 1 步：确认工程并导出最新网表与 BOM

1. 调用 `easyeda-gateway` 的 `eda_project`（`get_status`）确认当前打开的原理图与目标 `spec.toml` 一致。
2. 调用 `eda_export` 同步导出最新 `Protel2` 网表与 `csv`（UTF-16 LE TSV）格式 BOM 到 `spec.toml` 中 `[artifacts]` 声明的路径。

## 第 2 步：运行闭环体检并生成分级修复工单

运行命令获取 JSON 工单（非交互模式，避免挂起）：

```bash
python -m spec2board loop <path/to/spec.toml> --format json --non-interactive
```

重点读取返回 JSON 中的：
- `converged` / `status`：若为 `PASS`，闭环结束，汇报结果即可；
- `remaining_actions`：按 `tier` 三级分类处理；
- `final_report.findings` 中的 `waived: true` 条目：**已登记特批例外，严禁“顺手改回去”**（例如 `J4` 纯表贴无孔封装的 `ATTRMATCHCODE` 告警）。

## 第 3 步：按风险分级执行修复

- **第一铁律**：先检查 `blocked_by_human_confirm`。为 `true` 时整轮冻结，`remaining_actions` 中所有动作 `executable = false`、`tier = frozen`；保留 `original_tier` 只用于解释。不得执行任何本地自动写入或 MCP 操作。JSON `final_report.findings` 保留原诊断，`final_report.next_actions` 为空。
- 只有 `blocked_by_human_confirm = false` 时，才继续查看以下动作。纯检查保持只读；只有用户明确授权本地固件写入时才使用 `--apply-safe`。
- **Tier 1 (`auto_safe`)**：确定性本地文件修复（如固件 `config.h` 引脚宏或 DMA 编号冲突）。可直接运行：
  ```bash
  python -m spec2board loop <path/to/spec.toml> --apply-safe --max-rounds 3 --non-interactive
  ```
  工具会自动备份到 `.spec2board_cache/backups/`；新错误或错误数无下降时回滚。若检测到并发编辑，不覆盖外部内容；若 `rollback_failed = true`，停止所有写入并按报告给出的备份路径人工恢复。
- **Tier 2 (`agent_mcp`)**：需要修改原理图连线、器件料号或 `Add into BOM` 属性。按 `mcp_steps` 调用 `easyeda-gateway`（`eda_schematic` / `eda_library`）逐项修正，每轮修完重新执行第 1 步导出。
- **`human_confirm` 原始等级**：涉及安全关键引脚、电气红线或 `spec.toml` 自身矛盾。计划中只要出现一项，闭环即冻结所有动作；先向用户展示 `final_report.findings` 中诊断，等待确认后重新导出和审计。不得按解冻前的工单直接操作。

## 第 4 步：复检收敛与汇报

- 重复第 1–3 步，最多不超过 3 轮；
- 最终以 `python -m spec2board check <spec.toml>` 返回 `PASS`（`errors = 0`）作为原理图/BOM/固件闭环完成标志，同时保留未闭环的物理实测项提醒（编译、示波器波形、温升测试等不得声称已通过）。
