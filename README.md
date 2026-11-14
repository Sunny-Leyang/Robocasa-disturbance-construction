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
