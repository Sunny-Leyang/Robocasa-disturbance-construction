# RPCL disturbance analysis

本地研究分支提供 RPCL v2 genuine full HDF5 的只读结构验证。输入为研究者已合法持有的 RPCL 产物。生成端仍处于源码与运行环境核验阶段。

## 安装与检查

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/rpcl-validate-full --help
.venv/bin/rpcl-validate-full --evidence-only /path/to/full.hdf5
.venv/bin/python -m unittest discover -s analysis_tests
shasum -a 256 -c SOURCE.sha256
```

省略 `--evidence-only` 会要求同路径的 `.v2_validation.json` 接纳收据，并检查其路径、摘要、episode 和事件绑定。Evidence-only 检查已记录的执行标识、帧和 transition 对齐、有限值、递增时间戳及单 subtask 窗口。实际干预、人工 QA、源视频映射、visible onset、failure onset、PI 和训练配对需要各自的证据。固定 legacy 正区间及 UNKNOWN 不应作为新监督证据。

## 研究合同与来源

核心合同为生产容器 `/workspace/docs/todo/README.md`，SHA-256 为 `2b08640bce772a141983eaef5b8ba2fad44919f427418a0275694bf65c264ee9`。来源按官方 RoboCasa Composite Pretrain 逐 episode 核实，Target 排除出训练数据生产。Pretrain24 是一个特定任务划分，同 parent 派生样本需同 split。当前分支没有分发数据、视频或第三方模型资产。

`runtime/rpcl_v2_policy.json` 保留冻结的 family 门。D1 对应目标物体，D2 对应接收容器或参考物，D3 对应独立障碍物，D4 对应相关门或任务状态。D4 代表运行的 task-aware/ROI 源码由其独立收据标识。验证器按 (N) 帧、(N-1) transition 检查存储对齐。候选构造按半开帧区间保存窗口，输入 K 与 Verification tail-4 分别由候选规划和原始标签构造器确定。native substep、视频时间和 release 配对需要相应证据链。

## 复现记录

- `SOURCE.sha256` 与 `RUNTIME_RECEIPT.json` 绑定 D1 冻结源码的 18 个文件。历史脚本可能写入硬编码生产路径，请仅使用上面列出的验证命令。
- `provenance/full-receipts.json` 记录 D2 ep88、D3 ep20、D4 ep30 的 full 返回码和冻结文件逐条哈希读回，依次为 17/17、18/18、24/24。该文件还记录容器当前的 Python 与包元数据。
- `provenance/import-resolution.json` 记录当前容器默认及显式项目路径下的模块解析。项目版 robosuite 的 `MujocoEnv` 支持 `load_model_on_init`。系统 robosuite 1.5.2 的对应文件缺少该参数。RoboCasa、robosuite 项目源码的精确上游 commit、补丁集合及历史 Worker 实际 import 路径仍未核实。
- `provenance/readonly-analysis.json` 记录三个已有 full 的只读结构验证结果。独立本地 Python 3.14 venv 安装了分析 wheel，入口帮助和 fixture 通过。结果支持已有产物的结构分析复现。真实仿真、生成端安装、SwanLab 接入和跨机器数值复现均为 NOT_RUN。

## 已冻结 Job 的本地运行入口

在 Linux 隔离环境安装编排依赖用 `python -m pip install '.[runner]'`。仿真 Worker 另外需要匹配的 RoboCasa 与项目 robosuite、MuJoCo、EGL、FFmpeg、模型和官方数据。当前未提供完整已核验的仿真安装锁。使用 `PYTHONPATH` 显式提供 Worker 版本、mesh 模块目录和转换器目录，运行探针核对解析来源。探针不创建模型，目录检查只验证访问权限。

```sh
MUJOCO_GL=egl rpcl-check-env --assets /path/to/models --output-parent /path/to/local-work
rpcl-run check --trusted-contracts reviewed.json job.json
rpcl-run full --ledger /path/to/local-work/ledger --trusted-contracts reviewed.json job.json
rpcl-run queue --ledger /path/to/local-work/ledger --trusted-contracts reviewed.json job-a.json job-b.json
```

以上仿真命令是入口语法，真实 Job 验证为 NOT_RUN。`reviewed.json` 是已审核物理合同的指纹数组。Job 须包含与实际数据、运行源码和签核证据相符的绝对路径及摘要，且输出必须在独立 ledger 下。重定位发生在正式冻结之前。队列串行执行给定清单，逐项报告失败，并沿用原编排器的作业锁、重启对账、每阶段重试预算和独立 attempt。最后阶段是 pending archive。

`provenance/source-map.json` 对应 D2–D4 的必要 Python 源码，按摘要复用相同文件。不同版本存于 `frozen/`。该归档排除历史 smoke 调度器的重复拷贝和外部合同授权文件。D4 wrapper 要求保留相邻 runtime 布局。mesh 模块在 Worker 内按顶级模块名导入，所在目录需要进入模块搜索路径。转换器已从当前容器的明确路径归档。当前入口未使用 SwanLab。

启动器路径证据见 `provenance/launch-path-evidence.txt`。它将 D2 full 的启动器绑定到项目 RoboCasa、robosuite 和 mesh 搜索目录，将 D1/D3 full 的启动脚本绑定到 mesh 路径构造。D4 启动器保留既有 PYTHONPATH。记录为启动器源码证据，历史模块的实际 __file__、项目补丁的上游基准及 D4 审批合同内容仍未复建。归档转换器摘要只证明当前容器文件身份。

成功路径 fixture 使用真实 SQLite 编排器和合成产物，提交五个阶段，重新打开 ledger 后复用全部阶段。真实验证结果见下节。

`provenance/simulator-python-sha256.json` 锁定当前容器的项目 RoboCasa、项目 robosuite 和系统 robosuite Python 源码。项目 robosuite 有 14 个同路径文件内容不同，另有 10 个项目独有文件。该清单可用于校验外部只读源码快照，覆盖范围是 Python 文件。模型资产、其他文件、原始合同与历史 Worker 加载证据需独立提供。D4 原件应挂载在只读路径，并按 v12 清单核验原件摘要。

## 真实验证

`integration/replay_frozen.py` 调用各族冻结 wrapper，在指定 Linux EGL 镜像中完成四族代表 full。运行需要可读的原路径绑定、原版运行时文件和合同，临时模型 XML 写入独立资产目录。记录中的 D2 使用 2 核配额，后续 D1、D3、D4 使用 4 核，同样保持串行和冻结时限。具体输入、结果及产物摘要见 `provenance/isolated-full-attempt.txt`。

`integration/import_full_queue.py` 将这些真实 full 导入独立 SQLite ledger，复用正式准入、rollout 验证和后续四个阶段。四族均到达 pending archive，并重开 ledger 复核。Worker 启动由各族冻结 wrapper 完成。当前证据覆盖实跑生成和真实产物的队列处理。最终人工 QA、训练标签接纳、通用队列直接启动四族及 clean-room 仿真安装仍未验证。
