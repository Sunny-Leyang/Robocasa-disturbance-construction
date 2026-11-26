# RPCL 无人值守服务操作

本次升级沿用同一个 Supervisor、调度控制锁、候选数据库、GPU0 Broker 和 Ledger。服务在 HPC 生产恢复容器 （由实验室指定） 中运行；不依赖 Mac、交互 SSH 或 Codex 存活。不是另一套生产系统。

在该容器中执行下列四个命令：

```sh
/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1/rpcl_pipeline start
/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1/rpcl_pipeline status
/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1/rpcl_pipeline stop
/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1/rpcl_pipeline resume
```

`start` 幂等：已有 Supervisor 时不再启动第二个。默认准备自动 GPU0 派发，每个实际作业仍须通过原 Broker 的全套资源和物理准入。`start --cpu-only` 可显式关闭 GPU 派发，但不会将已经运行的服务在线换模式。

`stop` 禁止领取新任务并等待在途物理作业按原门禁收尾；不强杀 Worker，不停止其他训练。等待 `status` 显示服务已停止后再 `resume`。`resume` 只归档本操作入口写入的 STOP，保留资源 HOLD、原始失败轨迹、锁和全部历史证据。若陌生 STOP、未知所有者、代码哈希变化或原始预检失败，恢复会拒绝并要求处理确切原因。

## 自动执行的范围

- 周期性沿用官方 Source 库存和已经批准的 Task 配方；有界补充 Static 候选，并保留实际扫描/拒绝缓存。
- 实际 Static 结果对账；通过已有 Restock Source-State Branching 接口运行连续性检查、冻结 Full、注册精确路径及 CPU 包装/发布程序。
- 同一调度器消费原来已经通过 `export_gpu_eligible` 与 `qualification_capacity` 的原生路线，保留原验证器；分支路线仍须精确注册。未被批准的配方不因这个调度修复获准。缺首次 Full 的 Task 优先；没有合格缺口候选时允许配额内的合格后备。
- 单个候选失败后保留证据并推进其他候选；卡在没有 lease 的旧 dispatch intent 会隔离为待对账，不自动重做物理实验。
- 外部 Broker 明确拒绝且 `phase_started=false`、零 attempts、身份/规格哈希一致时，允许同一逻辑作业最多三次准入重试，退避 60/120/240 秒；每次使用新的 lease 名称并保存原拒绝证据。已经开始的部分运行不会自动重试。
- Full 后由原生命周期接口执行媒体、独立 Readback、原始受锁保护的 canonical publication 及 native-origin 绑定；没有新 AI 指令的要求。真正的实现、完整性或协议失败仍会阻塞相应路径，不能由服务猜测修复。
- CPU 补给每 tick 只做一个有界主要阶段；超时仅收尾本次新建的 CPU 子进程组及经身份确认的后代，不接触物理 Worker 或其他训练。重复 CPU 实现错误明确记录并安全停止。

原生路线的资格筛选未改动；StackBowlsCabinet 仍仅 D4。LoadFridgeFifo 明确禁止派发。Train/Val 隔离、0.09、官方 Source、扰动定义、时序、RGB、物理、去重和独立 Readback 均保持。未接通的 Val/Task 专用 Full 接口仍需一次性的工程实现和原有验证，不能宣称已能自主完成所有 24 Task。

## 状态与证据

`status` 报告实际 Supervisor 存活、阶段、活动 Task、各阶段队列、拒绝分类、GPU0 利用率及原 Broker 准入状态、各 Family 600 目标与已证实 injection、工程 Full、独立 Readback、acceptance/PI/eligible 的各自状态、最后发布/注入时间和最近一小时实测吞吐。历史工程 Full 不折算为 injection；未知保留 UNKNOWN。

状态由现有 orchestrator 心跳定时更新，不需要额外的 AI 或调度器。原根目录的 `AUTONOMOUS_STATUS.json` 是操作状态，当前发布包的 `PUBLIC_STATUS.json` 为自动生成的脱敏状态；两者不是新的科学 QA 回执。

当前真实限制：磁盘资源 HOLD；GPU0 新完整运行与连续多个样本端到端闭环演示未执行。不得把存活进程或 CPU 测试夹具称为真实生产闭环通过。资源恢复须按原运维流程检查持久化挂载、空间及中断实验，经过明确复核后处理原有 HOLD 和 Dispatcher 的锁存；本服务永不自动清除这些门禁。

## GitHub

`progress_git_sync.py` 为不依赖 LLM 的可选单文件同步器，只允许指定私有项目和开发分支，快进更新并只提交 `monitoring/PUBLIC_STATUS.json`。它保留冲突和本地未推送提交，不覆盖他人改动，不读取/记录凭据，不上传原始数据、视频、模型或数据库。

当前 HPC 没有已核实的项目 Git 工作区和远端认证，因此远端同步未启用。需要管理员一次性提供合法的专用 Git 工作区/认证，再通过版本化配置启用；禁止从聊天连接复制凭据到 HPC。在此之前，脱敏状态仍持续生成，状态明确为 REMOTE_AUTH_NOT_CONFIGURED。

## 回滚与限制

前一配置、操作脚本字节、进程身份和激活记录保存在每个发布包的 activation 目录。回滚必须先 `stop` 并确认安全 drain，再恢复所记录的上一版操作入口及配置；不得并行启动旧服务。冻结数据、历史失败和 Ledger 不随回滚改写。

本次目标仍为 D1–D4 各 600 successful injections，共 2,400。所有 per-sample 人审、acceptance、PI-positive 和 training eligibility 保持独立；不启动新的 disturbance Stage B 训练。
