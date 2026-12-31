# 示例 · 用户点击保存后，重新打开还能看到任务

这是虚构的演示数据。范围为同一台测试机、同一版本的系统和相同的 1000 条输入。每轮从空目录开始。收集成功与失败次数，分别记录耗时，不能丢弃超时请求。基线测于 2026-12-01，版本 a1b2c3d。目标由项目负责人于 2026-12-02 确认。下次修改存储路径时重新测量，最迟 2027-03-01 复查。

<!-- goals -->
| ID | Role | Parent | Metric | Unit | Baseline | Target | Measure |
| --- | --- | --- | --- | --- | --- | --- | --- |
| G1 | outcome | - | 从点击保存到确认的 p95 | ms | 140 | <=100 | `python3 bench/save_replay.py --metric confirm_p95` |
| D1 | driver | G1 | 写入环节 p95 | ms | 80 | <=50 | `python3 bench/save_replay.py --metric write_p95` |
| R1 | guardrail | G1 | 已确认但重启后找不到的任务 | count | 0 | <=0 | `python3 bench/restart_check.py --count-missing` |
<!-- /goals -->

D1 只有在保存的关键路径上才可能改善 G1。若 R1 非零，按 P1 放弃这个方案。实际项目应附带可复现的测量入口和证据位置，并记录目标由谁确认。

表格写法：Target 只能是 `?`、`<=数字` 或 `>=数字`，单位写在 Unit 列。单元格里的竖线写成 `\|`。outcome 的 Parent 填 `-`，driver 和 guardrail 的 Parent 填所属 outcome 的 ID。表头和分隔行照本例书写，每行以竖线开头和结尾。观测文件只有 `id,value,unit` 三列。

Measure 一栏写能重跑的命令，这里的脚本名是虚构的。G1 回放保存流程并按点击时间配对确认事件。D1 在同一轮请求中跟踪写入开始和结束。R1 在确认后停止进程，重启后按 ID 核对内容。

## 读懂评分

配套快照中，G1 为 92 ms，达到目标，但重启后丢了 1 条任务。此时 `by_outcome.G1.status` 为 `met`，`breaches` 列出 R1，整体状态为 `guardrail_breach`。即使 R1 的基线是 `?`，实测越界仍会报告。若只有 D1 未达标，G1 的结果不变，先检查 `missed_drivers` 中的环节是否仍在关键路径上。

`metrics.R1.missing` 列出该指标缺少的字段。顶层 `missing` 按基线、目标、测量方法和观测值列出待补的 ID。漏测 R1 时，`missing.observation` 和 `by_outcome.G1.unknown_guardrails` 都会列出 R1。`unknown_guardrails` 和 `unknown_drivers` 也包含有观测但缺目标、基线或测量方法的指标，要对照 `missing` 区分没测和没定目标。若根本没有定义护栏，`has_guardrail` 为 `false`。退出码 0 只表示所有已声明指标达标，是否上线仍需核对护栏覆盖范围和测量证据。

脚本只把观测值和 Target 比较，Baseline 的数值只作记录，不参与判定。Target 为 `?` 时，数值变好还是变差都是 `unknown`。要表达“不能比基线差”，先用同一版本的重复测量估出波动，等用户认可后写进 Target。越小越好的指标写 `<=` 基线值加容差，越大越好的写 `>=` 基线值减容差。
