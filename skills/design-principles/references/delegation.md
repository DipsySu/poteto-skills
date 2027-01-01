# 什么时候可以询问放权

先核对 `PRINCIPLES.md` 的授权范围和原始答复。脚本只能读表。它不能证明预测先于答复，也不能替用户授权。没有明确答复就保留待办，别填标签或授权事件。

在项目的 `calibration/` 下按实际收到答复的顺序追加，不按题号排序。三份文件都要保留表头。下面是虚构的演示，用户先拒绝自动决定导出格式，后来主动授权，随后推翻了一次决定。

**predictions.csv**

```csv
case,choice,rule
Q8,A,P1
Q10,B,none
Q9,A,P1
L1,kept,P1
L2,kept,P1
Q11,B,P1
```

**labels.csv**

```csv
case,kind,choice,source
Q8,export,A,human
Q10,delegation,B,human
Q9,export,A,human
L1,export,kept,human
L2,export,overruled,human
Q11,export,B,human
```

**delegation.csv**

```csv
after_case,kind,event
Q10,export,declined
Q9,export,granted
```

- `Q10` 的 B 在本题中表示拒绝。每道已答的放权题只对应一个目标类别，必须有一条明确事件。不可从 A 或 B 猜测同意与否。拒绝写 `declined`，授权写 `granted`，撤回写 `revoked`。管理类别 `delegation` 本身不可放权。
- 事件在指定的 human 标签之后生效。用户主动表态时，写当时最后一条 human 标签的 ID。在所有样本之前主动授权用 `START`。不同类别分别记录，按标签行序排列，同一位置同一类别只能发生一次。日期、用户原话或点选选项、范围与证据另记在收件箱或 `calibration/evidence.md`。
- `Q9` 虽然题号小，答复晚于 `Q10`。授权后保留的 `L1` 单列为 kept。推翻 `L2` 在总回放里算一次错，自动结束这次授权并重新计数，无须重复写撤回。拒绝、撤回也会清零该类的当前计数。未授权时的推翻只算错。重新授权须有用户明确表态。
- 全量历史仍见 `by_kind` 和 `by_source`。门槛只看 `delegation.by_kind.export`。本例的 `last_reset` 是 L2，`status` 是 overruled，之后只有 Q11 猜对，故 `eligible_to_ask` 为 false。达到门槛也只可提问。旧的自由格式 ID 仅供回放，不计入门槛。需要沿用既有授权时，先按原始记录补齐事件，别把缺失记录当作同意。
- `Q<n>` 和 `L<n>` 的编号从 1 开始，无前导零。前者只允许 A 或 B，后者固定预测 kept，裁定为 kept 或 overruled。其他历史 ID 可在预测中写 `?` 暂缓。只将明确的用户选择标为 human。
- 标准文件名同目录时会自动读相邻的 `delegation.csv`。自定义路径用 `--events PATH`。只有用户调整门槛后才用 `--min-correct N` 和 `--max-wrong N`。退出 1 仍有完整的报告，退出 2 需先修复数据。

## 同一答复后连续变更

如果用户刚授权就撤回，直接停止代决。保留原始答复，不要编造新问题。没有新标签时，可把事件表扩成以下四列。把所有已有行的 `sequence` 设为 0，随后在同一位置依次追加 1、2 等。换到另一条标签后从 0 重新开始。相同位置、序号和类别不可重复。放权题的第 0 批只写这道题的一个目标，后续批次用于用户另行表态。

```csv
after_case,kind,event,sequence
Q10,export,granted,0
Q10,export,revoked,1
Q10,print,granted,2
```

这个例子与上文相互独立。Q10 的答复只授权导出，随后撤回，再单独授权打印。导出已不在授权范围，重置位置是 Q10 的第 1 批。首题之前的主动授权和撤回也可用 `START` 加序号记录。没有样本时，先保存原始依据和授权范围，等出现真实的预测和标签后再回放。

放权提议没答时沿用原问题，别重复提议。用户明确选择了 A、B 之外的方案时，按收件箱说明单列排除。若同时明确授权或撤回某个范围，按主动表态记录在最近一个有效的 human 标签之后。没有明确授权的部分继续先问。
