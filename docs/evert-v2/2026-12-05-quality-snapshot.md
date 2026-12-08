# EVERT v2 — 数据质量与训练准备记录

日期：2026-12-05  
状态：生成仍在进行；本记录是一次审计快照，不是最终冻结的数据版本。  
数据集：`/data/rpcl/evert_disturbance_20261203/v2`  
旧 RPCL 生产记录与 EVERT v2 分开统计，不合并历史轨迹数量。

## 1. 本次快照的证据范围

本记录整理自项目负责人提供的 2026-12-05 独立审计完成报告。报告称扫描前后两份 manifest 的 SHA256 一致；本次 GitHub 整理没有重新连接 HPC、重新运行审计或读取该已完成快照的原始文件，因此下列数字是报告值，而非新的独立读数。实际 manifest 摘要及逐样本证据需随原始审计包归档。未使用此前 SSH 受阻的空审计结果代替成功快照。

## 2. 生产进度

| Family | Train | Val | 合计 | 目标 |
|---|---:|---:|---:|---:|
| D1 | 458 | 100 | 558 | 600 |
| D2 | 500 | 100 | 600 | 600 |
| D3 | 500 | 100 | 600 | 600 |
| D4 | 500 | 100 | 600 | 600 |
| 合计 | 1,958 | 400 | 2,358 | 2,400 |

完成率 98.25%；按当前目标剩余 42 条 D1 Train。覆盖 24 个 Task、1,628 个官方 Parent。报告未发现重复干预身份或 Train/Val 泄漏。

## 3. 独立 QA 结果

| 检查 | 报告结果 |
|---|---|
| 全量状态、动作、标签、时间戳、双相机同步 | 2,358 条通过完整性检查 |
| 官方前缀视频 SHA / 逐帧 PTS | 3,256 份核验 |
| 完整 HDF5 SHA | 抽核 24 份，每 Task 一份 |
| 视频解码 | 20 部完整视频及对应 20 部事件短片 |
| 补充抽样 | 共审阅 32 条轨迹，覆盖全部 24 个 Family × Task × split 分层 |
| 视觉发现 | 26 ACCEPTABLE、6 REVIEW |
| 生成回执 | 1 REVIEW；可能与视觉 REVIEW 重叠，不视作第 33 条轨迹 |
| D4 接触 | 针对性复核 4 例；已有画面与归档证据未确认非物理穿透 |
| 确认 ERROR / 建议排除 | 0 / 0 |

全量完整性检查与抽样物理 QA 的覆盖范围不同。零确认 ERROR 不证明所有轨迹均已逐物理子步验证，也不代表 REVIEW 已关闭。

## 4. 标签与训练窗口

EVERT v2 的实际监督目标是 fused visible disturbance onset：从检测到可见变化的 onset 起固定四个 transition 为正。未获有效监督的区间由 validity mask 表达 UNKNOWN；不能直接将 raw label 中的零视作负例。该协议与历史 RPCL 的逐 transition Physical Inconsistency（PI）真值不同。

| 指标 | 报告值 |
|---|---:|
| Positive transitions | 9,432 |
| Negative transitions | 695,073 |
| UNKNOWN transitions | 2,242,417 |
| K=8, stride 1 对照有效窗口 | 649,083 |
| stride 1 精确 onset 覆盖 | 2,358 / 2,358 |
| 原 Subtask 定位 stride 16 精确 onset 覆盖 | 39 / 2,358 |
| 现有 verification-only 基础配置有效监督窗口 | 0 |

9,432 = 2,358 × 4，与固定四 transition 正标签协议一致。有效窗口计数来自审计对照，不等于已验证的正式训练 loader 输出。训练时需要独立确认实际输入相机与融合 onset 的可观察性、K=8 末端监督、validity mask、provenance seam 和 Subtask 边界。stride 16 精确 onset 覆盖仅约 1.65%；不应将这等同于全部正监督覆盖率，也不应直接沿用此采样配置。

## 5. 新旧生成实现：已有源码审查结论与边界

此前源码审查记录指出，EVERT v2 使用 `rpcl_branch_controller_frame_fix.py::rebase_current_pose_goals()` 修正 OSC world/base goal 初始化；`evert_disturbance_v2/worker.py` 使用局部连续 warm-up、官方 prefix 与模拟 suffix、独立 nominal control branch、显式 provenance mask；`quality.py` 以分项物理单位误差替代整体 state L2 硬门槛；`geometry.py` 含 access interference 与 support union；`physical_readback.py` 区分注入前几何有效性与注入后合法接触；`admission.py` 做增量验收。

此前报告的源码级差异不等于已锁定每条生产数据的确切代码版本或实际 CONFIG。保留旧实验历史，不把旧 25 mm 注入扫掠规则描述为已全部取消；不将可见 onset 监督宣称为完整 PI 检测。

## 6. 质量监控决策与下一步

| 工作 | 当前决策 / 验收 |
|---|---|
| 剩余数据 | 完成 D1 剩余 42 条，重新冻结两份 manifest 及 SHA256，核对最终数量和增量产物 |
| REVIEW | 定向复核 6 项视觉发现及 1 项回执发现，记录是否为真实缺陷；无需全量重复物理 replay |
| 数据完整性 | 继续使用已有独立只读审计；仅针对新增/变更样本做增量检查，并在冻结后验证总清单和 split |
| 模型输入 | 明确 agent / wrist 视角契约，检查融合标签是否可由实际输入观察；不得悄悄改用旧 PI 定义 |
| Loader | 验证真实 batch、K=8 末端、UNKNOWN 掩码、seam、Subtask、state/action 对齐及有效窗口数量 |
| Sampler | 比较 stride 1 与 endpoint-aware 抽样，保留正事件覆盖；按训练 split 计算平衡权重与实际正负窗口数 |
| Stage B 配置 | 启用正确的 disturbance/onset 监督，确认非零有效窗口；固定数据版本、配置、代码和初始 checkpoint |
| 训练 | 尚未启动。完成冻结及上述验证，并获得单独授权后再开始；训练指标与数据 QA 指标分开记录 |

仅对确认的完整性或科学缺陷排除相应样本。不因合法碰撞、任务失败、部分可见或未经校准的阈值自动拒绝。原始产物保留。无需恢复旧版复杂的生产准入系统。

## 7. 可复现性与参考文件

SwanLab 私有 QA 快照（审计报告称 128/128 指标云端回读通过）：[EVERT v2 Dataset Quality](https://swanlab.cn/@yunfeng/evert_v2_dataset_quality/runs/02vt0chy/chart)。

| 原始文件（项目工作区内的相对位置） | 用途 |
|---|---|
| `audits/evert_v2_quality/audit_v2.py` | 独立审计实现 |
| `audits/evert_v2_quality/snapshot_verified_20261205/quality_summary.json` | 机器可读摘要、实际 manifest 摘要与检查范围 |
| `audits/evert_v2_quality/snapshot_verified_20261205/sample_findings.csv` | 逐样本发现、证据及复核 |
| `audits/evert_v2_quality/snapshot_verified_20261205/QA_REPORT.md` | 原始完整 QA 报告 |
| `audits/newest_disturbance_data/PRODUCTION_PROGRESS_20261113_ZH.md` | 历史研究进度与 EVERT 转换记录 |
| `物理不一致标签规范审计.md`、`PI_LABEL_PROTOCOL_REVIEW.md` | 历史 PI 定义，作为语义对照而非 EVERT 的已批准新标签规范 |

以上原始成功快照文件尚未在本次 GitHub 整理环境中取得，未复制或声称已经上传。后续归档真实脚本、摘要、发现表与报告时应核对来源、脱敏和 hash。不要提交数据集、HDF5、视频、模型资产、凭据、未脱敏日志或未经授权的第三方源码。

## 8. 后续记录模板

日期 / 数据版本 / manifest SHA256：

实际新增序列和最终 Family × split 统计：

执行的审计与证据路径：

确认 ERROR / REVIEW 及其处置：

实际 loader / sampler 验证及标签语义：

SwanLab 运行链接与代码 commit：

尚待解决问题、下一步与责任人：


## 9. 2026-12-07 归档补充

本地现已取得并核对上述成功审计原文件，新增[带来源哈希的脱敏证据包](evidence/2026-12-05/README.md)与[实践科研工作流](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/blob/ac505e66b35923fb659d472c0c984abb6d4adbcf/docs/research/research-first-workflow.md)。第 1、7 节保留 12 月 5 日整理时的历史状态；本补充没有重跑数据审计、关闭 REVIEW 或验证正式模型训练。原数据、第三方源码与主机配置未上传。
