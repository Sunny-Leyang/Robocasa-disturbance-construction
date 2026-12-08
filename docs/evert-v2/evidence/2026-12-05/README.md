# Dec 5 成功快照：实际文件归档补充

2026-12-07 从本地保留的成功审计材料读取并生成此小型证据包。补充 [原质量快照](../../2026-12-05-quality-snapshot.md) 中“尚未取得原始文件”的历史缺口；原文保持当时状态，不覆盖历史。本次不是新的数据扫描、物理复核或训练准备验收。

## 包含什么

- `quality_summary.selected.json`：真实机器摘要的选定字段、manifest 哈希、Family/split、标签计数，以及两种 stride 锚点的分开统计。
- `sample_findings.sanitized.csv`：原 33 条发现记录，去除绝对数据路径和未上传图像路径，保留样本 ID、parent、观察文字。26 ACCEPTABLE、6 视觉 REVIEW、1 回执 REVIEW；这是归档观察，不是本次人类复审。六条视觉 REVIEW 涉及 DeliverStraw、MakeFruitBowl、CandleCleanup、ReturnWashingSupplies、StackBowlsCabinet、StackCans；回执 REVIEW 也是 ReturnWashingSupplies。
- `loader_readback.json`：已有日志的 8 例 CPU 双视角读取。九帧输出形状 `[9,368,640,3]`，每例 verification 有效数为零。不能据此认定两视角已进入模型 forward。
- `provenance.json`：原文件和归档衍生物 SHA256；原脚本哈希已与摘要一致，两份原 manifest 哈希已与摘要一致，独立标签扫描哈希已核对。
- `archive_evidence.py`：重建上述衍生物的标准库脚本，只读取本地审计材料。它不是生成器，也不是数据质量审计脚本。

没有上传 6.9 MB 原机器摘要、原 manifest、数据、视频、模型或 PhD 源码；原 QA 报告、审计实现、标签扫描和发布回执只登记哈希，仍需访问受控原文件才能完全复核。归档表没有图像，不能替代视觉审阅。

## 证据支持的状态与边界

| 检查 | 实际证据 | 本次判定范围 |
|---|---|---|
| 审计文件身份 | `provenance.json` 与原文件重算哈希一致 | PASS：文件归档身份；没有重跑历史审计 |
| 数据完整性 | 原摘要 `metrics`：2,358 行、0 建议排除、完整 HDF5 hash 抽核 24 份 | 历史快照检查结果；不证明当前数据或全部物理正确 |
| 视觉／回执 REVIEW | 发现表 7 条 REVIEW | OPEN；未发现更新的关闭材料，不自动关闭 |
| 双视角读取 | 8 例日志 | 历史 CPU 读取成功；本次模型 forward NOT_RUN |
| 窗口覆盖 | `loader_anchor_label_census` | stride 1：649,083 窗口，9,432 正端点，2,358 onset；stride 16：42,843／682／39。未应用额外文本与平衡过滤 |
| 另一 stride 锚点 | `labels.fused.windows_stride16` | 合法连续段重新起步：44,481 有效窗口、6 正端点；与上一行不是同一抽样协议 |
| 正式 sampler / checkpoint / 最终冻结 | 此包无充分验收证据 | UNKNOWN；本次未执行相关验证 |

原标签是 fused visible-change onset 加四个 transition 尾段，不建立持续 PI 真值。verification-only 原配置有效窗口为零。物理、标签、工程、人工审阅和训练准备状态分别保留，不将 0 ERROR 写成“训练就绪”。

## 如何重建这份归档

在标准 Python 3 环境，以保留的 `evert_v2_quality` 审计目录为输入，输出到一个新目录：

```sh
python3 docs/evert-v2/evidence/2026-12-05/archive_evidence.py \
  --source "$AUDIT_DIR" --output "$NEW_ARCHIVE_DIR"
```

比较四个输出文件字节和 `provenance.json` 的摘要。此命令只重建分析归档，不重新运行实验。完全复现原审计仍需原始脚本、数据、相机视频、实际依赖环境与版本；这些不随本仓库提供，不能宣称仓库已有端到端 EVERT 复现能力。

本次未连接生产容器、使用 GPU、运行训练或改变生产／标签规则。实践建议见 [研究工作流](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/blob/ac505e66b35923fb659d472c0c984abb6d4adbcf/docs/research/research-first-workflow.md)。

```text
Stage: 2026-12-07 文档与证据归档
Goal: 补齐真实快照来源，并提供可持续的研究习惯。
What was done: 本地文件哈希核对、选字段归档、两次重建一致性检查、敏感路径扫描。
Key outputs (paths): 本目录与 docs/research/research-first-workflow.md。
Main results (with evidence): provenance.json；33 条发现、8 例历史 loader 记录；REVIEW 未关闭。
Interpretation and remaining uncertainty: 归档身份可核查，当前生产、正式 sampler 与模型 forward 未验证。
Method note: 从保留证据重建小型衍生物，不重复昂贵实验。
What could invalidate this: 原审计方法存在缺陷、材料与目标数据版本不符；哈希本身不证明科学正确。
Reproduction command/script and required inputs: 上述 archive_evidence.py 命令与受控原审计目录。
Next stage and applicable authorization: 文档可推送到已核验私有的文档分支；本次不授权训练或生产变更。
```
