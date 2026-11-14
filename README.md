# RPCL Disturbance Data Construction Pipeline

RPCL 研究机器人执行过程中何时需要验证，包括子任务是否完成、执行是否失败，以及外部扰动是否出现。本仓库负责构造 RoboCasa 扰动轨迹。它从官方 **Composite Pretrain** 示教选取一个 parent episode 和事件时刻，在仿真里执行指定干预，保留完整回放及物理证据，用于后续构造和评估监督信号。Target 不进入训练数据生产。

## 数据集用来回答什么问题

RPCL 的 Verification Head 用连续观察判断机器人何时应该检查执行进展。正常完成子任务、执行失败、外部干预都可能触发检查，但三类事件需要各自的时间标注和独立评估。这里构造的是第三类。例如，D2 在放置动作中移动原本要接住物体的碗。对照是同一官方 parent 的正常执行。这样的配对让研究者检查模型是否响应任务相关变化，以及它是否会对正常动作或无关背景变化误报。

每个样本保留完整轨迹及可追溯的观察、动作、模拟状态和干预证据。常用输入是 9 帧对应 8 个 transition，只取同一有效子任务内的窗口。注入时刻、物理影响和相机中首次可见的变化分别记录。它们服务于不同的评估问题。失败和训练标签需要各自的证据与审核。原有生成器的固定正区间不应直接用于 onset 监督，UNKNOWN 保持未知。

## D1–D4

四类按被改变的实体在当前子任务中的角色区分。允许的阶段来自[冻结策略](runtime/rpcl_v2_policy.json)。

| 类型 | 干预对象和时机 | 已实跑代表任务 |
| --- | --- | --- |
| D1 | 移动机器人即将抓取的目标物体。在 `pick` 阶段，事件根据首次夹爪接触及核验过的提前量确定。 | KettleBoiling，ep60 |
| D2 | 移动当前放置动作的接收容器或参考物。在机器人正向该目标放置的 `place` 阶段干预。 | StoreLeftoversInBowl，ep88 |
| D3 | 在 `place` 阶段改变任务工作区附近的独立障碍物。是否实际接触或碰撞由回放证据判定。 | SteamInMicrowave，ep20 |
| D4 | 在 `pick` 或 `place` 阶段改变当前任务所依赖的状态，例如柜门。门状态与可见性按适用任务的冻结合同验证。 | StackBowlsCabinet，ep30 |

## Pipeline

1. **选源与定事件。** 核验官方注册表、episode、状态和源媒体，按 parent 固定 split。从合法 manipulation 阶段选择单一子任务内的事件。
2. **准备并冻结 Job。** 固定 source、event、mutation、运行环境、资源预算与适用合同。保留静态检查及连续 prefix 的证据，再运行 full。
3. **连续回放并施加干预。** 从源初态开始回放，在冻结事件处实际修改物理状态，继续执行到 episode 结束。记录 native substep、接触、状态和图像证据。每次尝试使用独立输出目录。
4. **验证并派生产物。** 先核对完整 HDF5 和执行日志，再从 full 裁出事件窗口、生成视频和待审清单。发布前另查物理内容去重、源媒体对应、配对、人工 QA 和标签资格。

目前可以在已验证的 Linux EGL 环境中，用各族冻结 wrapper 重跑四个代表样本。四个真实 full 已通过同一个正式 SQLite ledger 的产物处理流程。**从新 clone 一键生成仍有缺口**。回放脚本依赖冻结 Job、wrapper、合同和数据在历史挂载路径可读，仓库也没有提供完整仿真依赖锁。队列通过下文的 wrapper 配置直接启动四族，实跑证据见 [direct-queue.json](provenance/direct-queue.json)。下文给出了可独立运行的产物检查，以及现有回放验证的条件和边界。

## 从已有 full 开始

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
- `provenance/readonly-analysis.json` 记录三个已有 full 的只读结构验证结果。独立本地 Python 3.14 venv 安装了分析 wheel，入口帮助和 fixture 通过。结果支持已有产物的结构分析复现。四族真实仿真结果见下文。独立仿真安装、SwanLab 接入和跨机器数值复现尚未验证。

## 已冻结 Job 的本地运行入口

在 Linux 隔离环境安装编排依赖用 `python -m pip install '.[runner]'`。仿真 Worker 另外需要匹配的 RoboCasa 与项目 robosuite、MuJoCo、EGL、FFmpeg、模型和官方数据。当前未提供完整已核验的仿真安装锁。使用 `PYTHONPATH` 显式提供 Worker 版本、mesh 模块目录和转换器目录，运行探针核对解析来源。探针不创建模型，目录检查只验证访问权限。

```sh
MUJOCO_GL=egl rpcl-check-env --assets /path/to/models --output-parent /path/to/local-work
rpcl-run check --trusted-contracts reviewed.json job.json
rpcl-run full --ledger /path/to/local-work/ledger --trusted-contracts reviewed.json job.json
rpcl-run queue --ledger /path/to/local-work/ledger --trusted-contracts reviewed.json job-a.json job-b.json
```

上述通用 full/queue 入口直接启动冻结 Worker 的路径尚未经过真实仿真验证。已验证的是下文的专用 wrapper 和产物导入流程。`reviewed.json` 是已审核物理合同的指纹数组。Job 须包含与实际数据、运行源码和签核证据相符的绝对路径及摘要，且输出必须在独立 ledger 下。重定位发生在正式冻结之前。队列串行执行给定清单，逐项报告失败，并沿用原编排器的作业锁、重启对账、每阶段重试预算和独立 attempt。最后阶段是 pending archive。

`provenance/source-map.json` 对应 D2–D4 的必要 Python 源码，按摘要复用相同文件。不同版本存于 `frozen/`。该归档排除历史 smoke 调度器的重复拷贝和外部合同授权文件。D4 wrapper 要求保留相邻 runtime 布局。mesh 模块在 Worker 内按顶级模块名导入，所在目录需要进入模块搜索路径。转换器已从当前容器的明确路径归档。当前入口未使用 SwanLab。

启动器路径证据见 `provenance/launch-path-evidence.txt`。它将 D2 full 的启动器绑定到项目 RoboCasa、robosuite 和 mesh 搜索目录，将 D1/D3 full 的启动脚本绑定到 mesh 路径构造。D4 启动器保留既有 PYTHONPATH。记录为启动器源码证据，历史模块的实际 __file__、项目补丁的上游基准及 D4 审批合同内容仍未复建。归档转换器摘要只证明当前容器文件身份。

成功路径 fixture 使用真实 SQLite 编排器和合成产物，提交五个阶段，重新打开 ledger 后复用全部阶段。真实验证结果见下节。

`provenance/simulator-python-sha256.json` 锁定当前容器的项目 RoboCasa、项目 robosuite 和系统 robosuite Python 源码。项目 robosuite 有 14 个同路径文件内容不同，另有 10 个项目独有文件。该清单可用于校验外部只读源码快照，覆盖范围是 Python 文件。模型资产、其他文件、原始合同与历史 Worker 加载证据需独立提供。D4 原件应挂载在只读路径，并按 v12 清单核验原件摘要。

## 真实验证

`integration/replay_frozen.py` 调用各族冻结 wrapper，在指定 Linux EGL 镜像中完成四族代表 full。运行需要可读的原路径绑定、原版运行时文件和合同，临时模型 XML 写入独立资产目录。记录中的 D2 使用 2 核配额，后续 D1、D3、D4 使用 4 核，同样保持串行和冻结时限。具体输入、结果及产物摘要见 `provenance/isolated-full-attempt.txt`。

`integration/import_full_queue.py` 将这些真实 full 导入独立 SQLite ledger，复用正式准入、rollout 验证和后续四个阶段。四族均到达 pending archive，并重开 ledger 复核。Worker 启动由各族冻结 wrapper 完成。当前证据覆盖实跑生成和真实产物的队列处理。最终人工 QA、训练标签接纳、从公开依赖独立重建仿真环境仍未验证。

## 用队列启动冻结 wrapper

`integration/prepare_queue.py` 为四个代表样本生成队列 Job、合同指纹列表和 wrapper 配置。请从可信的冻结运行归档提供原始 Job、wrapper、合同证据及 wrapper SHA-256 清单（JSON 对象，键为 D1、D2、D3、D4）。归档根目录、额外 Python 搜索路径、配置输出和 ledger 可以在准备时指定。原 Job 中参与合同摘要的路径需在容器中按原路径挂载。

```sh
PYTHONPATH=runtime python integration/prepare_queue.py \
  --frozen-root "$FROZEN_ROOT" --ledger "$RUN_ROOT/ledger" \
  --output "$RUN_ROOT/jobs" --wrapper-hashes "$WRAPPER_HASHES" \
  --python-path "$MESH_MODULE_DIR" --python-path "$RPCL_SUPPORT_DIR" \
  --python-path "$ROBOCASA_SOURCE" --python-path "$ROBOSUITE_SOURCE"

rpcl-run queue --ledger "$RUN_ROOT/ledger" \
  --trusted-contracts "$RUN_ROOT/jobs/trusted.json" \
  --launchers "$RUN_ROOT/jobs/launchers.json" \
  "$RUN_ROOT/jobs/D1.json" "$RUN_ROOT/jobs/D2.json" \
  "$RUN_ROOT/jobs/D3.json" "$RUN_ROOT/jobs/D4.json"
```

执行端需要 Linux EGL、已验证的 Python 3.11.11 与 MuJoCo 3.3.1、匹配源码、Torch 2.4.1+cu121、torchvision 0.19.1+cu121 和 LeRobot 0.3.3。RoboCasa 对象加载器会在模型文件旁生成临时 XML。隔离运行使用可写目录树和指向只读模型原件的符号链接。源数据、冻结合同及发布证据均从只读挂载提供。运行结果保存在独立 ledger，`PENDING_ARCHIVE` 表示五阶段处理已完成并通过摘要复核。

`integration/direct_run.sh` 是本次镜像布局下的验证入口，从 checkout 的源码调用与已安装 `rpcl-run` 相同的 Python 入口。其中计算本地 wrapper 摘要的步骤依赖受控的只读归档。跨主机使用时，应从可信归档单独提供已核验摘要。镜像验证仍依赖外部运行环境和资产快照。


## 从干净 clone 构建并运行 EGL 镜像

需要 Linux、Docker、NVIDIA Container Toolkit、已分配的 GPU，以及能提供归档基底的本地镜像库。按 [environment.json](integration/environment.json) 核对基础镜像 ID 和已观察的直接依赖版本。镜像基底必须由项目归档提供。Dockerfile 从该基底离线构建并安装本仓库。Torch、torchvision 和对应动态库可以使用匹配的只读依赖快照。完整上游环境尚未从公开依赖重建。

```sh
git clone --branch release/rpcl-analysis <private-repo-url>
cd rpcl-disturbance-data-construction-pipeline
docker image inspect rpcl-egl-archive:f84915ef --format '{{.Id}}'
DOCKER_BUILDKIT=0 docker build --network none \
  --build-arg BASE_IMAGE=rpcl-egl-archive:f84915ef \
  -t rpcl-egl:local -f integration/Dockerfile .
python3 integration/run_container.py /path/to/replay-config.json
```

配置包含 `image`（如 `rpcl-egl:local`）、`gpu`（预约设备编号）、`output`（未使用的宿主目录）与 `readonly_mounts`（容器绝对路径到宿主输入的映射）。挂载模型原件到 `/model-input`，再挂载可信的四族 wrapper 摘要 JSON 到 `/wrapper-hashes.json`。将 Job 间接引用的官方数据、运行时、合同和发布证据按冻结文件记录的容器路径挂载。宿主源目录可以改变。将 checkout 的 `runtime/` 挂载为 `/workspace/data_construction`，并提供版本锁要求的 Torch 与 torchvision 安装快照。输出目录和可写模型目录由启动器创建，容器使用 `--rm`。

本次从 Git bundle 干净 clone，离线构建并安装 wheel。首次运行四族均生成 full，安装包缺少 Verification 校验模块导致阶段提交失败。补齐模块并从另一个干净 clone 重建镜像后，在同一份配置加入 `"resume": true`，用 `run_container.py` 重新启动队列。四族均达到 `PENDING_ARCHIVE`，队列退出码为 0。详见 [clean-clone-queue.json](provenance/clean-clone-queue.json)。

### 离线移植

离线包包含 `image.tar.gz`（已安装 RPCL wheel 的 Linux amd64 EGL 镜像）和 `torch.tar.gz`（Torch、torchvision、torchgen 和相应 NVIDIA 动态库）。这套交付格式要求维护者通过私有渠道提供两个归档及 `SHA256SUMS`。当前共享主机的 Docker 临时卷空间不足以安全导出镜像，镜像归档尚未生成。归档不进入 Git。收到完整归档后在 Linux 主机运行：

```sh
cd "$RPCL_BUNDLE"
sha256sum -c SHA256SUMS
gzip -dc image.tar.gz | docker load
mkdir torch-deps
tar -xzf torch.tar.gz -C torch-deps
docker image inspect rpcl-egl-clean-fixed --format '{{.Id}}'
```

镜像 ID 应为 `sha256:8cc1c3a98e02d9d421c70063014cd3b6d89951179f94e223984a8faed6af37ba`。配置的 `image` 设为 `rpcl-egl-clean-fixed`。把 `torch-deps/` 中每个归档条目单独只读挂到 `/opt/conda/lib/python3.11/site-packages/<同名条目>`。镜像内容由镜像 ID 固定，外挂依赖由归档 SHA-256 固定。

- **官方源数据。** 按 RoboCasa 官方文档获取四个代表任务的 Composite Pretrain 人类示教。保留冻结 Job 指定版本的 episode、Parquet、重放 extras 和源视频。Job 的来源校验仍须通过。相同任务名可能对应多个版本或 split。 [官方数据下载](https://robocasa.ai/docs/build/html/datasets/using_datasets.html)
- **模型和 RPCL 私有输入。** 官方厨房资产的安装方式见官方文档。已验证的模型树、项目源码衍生件、四族原始 Job 与 wrapper、注册绑定、候选和 prefix 证据、D4 原始合同，以及可信 wrapper 摘要清单，由有权访问项目归档的维护者通过只读快照提供。冻结 Job 引用的所有文件需按其原容器路径挂载。 [官方模型安装](https://robocasa.ai/docs/introduction/installation.html)

从干净 clone 将已获取的输入写为 `replay-config.json`，选一个全新 `output`，运行 `python3 integration/run_container.py replay-config.json`。四个 Job 均达到 `PENDING_ARCHIVE` 且程序退出 0 时，代表队列验证完成。

修复后的镜像已从全新 clone、空 ledger、`resume=false` 一次完成 D1–D4。四族各有一次 rollout，五阶段产物均经过独立 SHA-256 读回。[空 ledger 验证记录](provenance/fresh-ledger-queue.json)

[依赖文件清单](provenance/torch-files.sha256) 可在解压后的 `torch-deps/` 内用 `sha256sum -c /path/to/torch-files.sha256` 校验实际安装文件。归档传输与镜像导入仍需保留归档级校验记录。
