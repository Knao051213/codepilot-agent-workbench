# CodePilot · Python 仓库修复工作台

输入缺陷描述，CodePilot 在项目副本上运行 pytest，用失败日志检索函数和关联代码，再由 DeepSeek Flash 提交跨文件修改。你可以切换单次生成、工具调用与独立审查三种策略，在本机检查每一份补丁。

完整的开发路径、模块说明、复现实验和面试讲解见 [开发与复现手册](开发与复现手册.md)。

![CodePilot 工作台，展示订单价格匹配和分组累加两个文件的改动](docs/workbench.png)

## 先体验，再运行

Windows 下双击 **start.cmd**。需要 [uv](https://github.com/astral-sh/uv)，脚本使用 Python 3.12 并按锁文件安装依赖。第一次可能需要联网。按回车跳过密钥即可浏览已记录的结果。启动脚本自动选择本机可用端口，按 Ctrl+C 关闭。若终端已经配置 `DEEPSEEK_API_KEY`，则自动使用。

1. 在「修复工作台」选择「重复商品结算错误」。展开左边的失败记录，观察同一 SKU 的数量被覆盖，商品编码未归一化导致查价失败。
2. 查看「原始文件」「检索结果」「修改对比」，检查两个文件里的改动。点击「下载补丁」保存可用于 Git 的统一差异文件。
3. 切到「评测对比」。点击任何一个结果可以打开该次执行的回放。此页面展示随包附带的实验记录，后续新运行保存到 runs 目录。
4. 「入门实验」保留了 v0.1 的手写 Agent 循环与三个简单案例，仅在可信内置样例中用本机 pytest 验证固定运算符替换。

**导入自己的项目**时选择目录，填写带有函数名、异常或复现步骤的问题描述。按「检索代码」可在本机查找片段。点击「运行修复」并确认才调用 [DeepSeek](https://api-docs.deepseek.com/zh-cn/)，会产生模型费用。如果启动时没有配置密钥，可在确认框中仅为这次请求输入。客户端没有持久化密钥，服务不会将其写入评测记录。

真实运行和补丁复验需要 Docker 的 Linux 容器引擎。新电脑第一次使用请启动 Docker Desktop，在项目根目录运行以下命令构建测试镜像。复验另需 Git。

```powershell
uv sync --frozen --python 3.12
docker build -t codepilot-pytest:1 sandbox
uv run --frozen python -m codepilot web --port 8766
```

然后打开 http://127.0.0.1:8766 。镜像不可用时，仓库模式会停止，不会用宿主机执行导入的项目。

## 不调用模型就能做的实验

```powershell
# 在新目录里生成一份带缺陷的订单项目
uv run --frozen python -m codepilot sample invoice ./runs/shop-bug
uv run --frozen python -m codepilot search ./runs/shop-bug "charge group_lines"

# 把历史补丁应用到全新副本中，使用 Docker 重新验收
uv run --frozen python -m codepilot verify --task invoice --variant team
uv run --frozen python -m codepilot verify --task all --variant all
```

上述 sample 命令只在目标目录不存在时创建。工作台的「导入目录」可以选择生成的 shop-bug。运行 verify 不会改写这个目录。如果希望对某个下载的补丁另行核对，请在对应原始仓库运行 `git apply --check 补丁文件路径`。下载补丁后应先读差异，再决定是否采用。

## 调用真实模型

在终端配置好环境变量 `DEEPSEEK_API_KEY` 后再运行。第一条命令会将题目、文件名、部分源码及 pytest 结果发送到模型服务。第二条会运行 30 个付费任务，提交前请检查成本。默认 bench 只运行 invoice 的 team 模式。

```powershell
uv run --frozen python -m codepilot repair ./runs/shop-bug --issue "SKU 应忽略大小写和首尾空格，重复 SKU 的数量要累加并匹配目录价格" --variant team --send-to-deepseek
uv run --frozen python -m codepilot bench --task all --variant all
```

在 `runs/<运行编号>/trace.jsonl` 中查看事件，只有验收通过才有 `fix.patch`。批量运行的汇总在 `runs/bench-*/scores.json`。运行记录可能含有代码片段和报错，请留在本机。发布代码时不要包含 runs、.env 或 .venv。

## 实验与结论

模型为 deepseek-flash。订单和检索两个自建 Python 项目分别包含五道独立缺陷。每道题使用同一份初始仓库、公开失败日志、检索结果和验收方式，三种策略各运行一次。所有记录都包括使用相同模型和测试框架产生的运行时间。原始数据见 [scores.json](study/scores.json)，每次执行的 JSONL 文件与之同目录。

| 策略 | 通过任务 | 平均耗时 | 平均 Token | 请求总数 |
|---|---:|---:|---:|---:|
| once · 从初始检索片段一次生成 | 10/10 | 5.79 秒 | 1,992 | 10 |
| agent · 主动查代码，可根据失败反馈重试 | 10/10 | 8.23 秒 | 4,544 | 21 |
| team · 另起独立上下文审查，可驳回 | 10/10 | 10.38 秒 | 6,371 | 31 |

三组共 62 次模型请求、129,067 个 Token。三组都在首次提交补丁时通过，没有观察到额外审查带来的通过率提升。单次生成在这批任务上平均用量更低。所有组都使用检索，因此这组实验也无法单独验证检索的收益。10 道题规模小，且每个组合只跑一次，不能用来估算复杂仓库的修复成功率。拒绝与重试分支另用模拟接口覆盖。

每道内置题的验收测试独立保存在评测模块里，不参与检索和模型输入。导入自选项目时只复跑目录内可发现的测试，不会自动创建独立验收题。

## 工程结构与开源来源

| 模块 | 实现 |
|---|---|
| [pipeline.py](codepilot/pipeline.py) | 基于 [PocketFlow](https://github.com/The-Pocket/PocketFlow) 0.0.3 的 Node 和 Flow 实现复现、检索、生成、测试、审查、验收六个节点。修复与审查共用 Flash，消息上下文相互独立 |
| [repository.py](codepilot/repository.py) | AST 顶层符号切分，每片最多 64 行。使用 [BM25S](https://github.com/xhluca/bm25s) 0.3.17 做词项检索，叠加字符三元组余弦相似度与符号命中。权重 0.58、0.27、0.15 是经验设置。没有使用神经网络嵌入 |
| [sandbox.py](codepilot/sandbox.py) | 只读挂载新副本，禁网，非 root，1 CPU、384 MiB 内存、64 个进程上限、35 秒超时，日志只保留尾部 |
| [benchmark.py](codepilot/benchmark.py)、[rag_tasks.py](codepilot/rag_tasks.py) | 在两个正常样例上注入独立缺陷，记录逐题数据，再由 [verify.py](codepilot/verify.py) 用 Git 和 Docker 复验 |
| [studio.py](codepilot/studio.py) | FastAPI 本机服务，通过 NDJSON 流显示任务，支持中途请求停止 |
| [mcp_server.py](codepilot/mcp_server.py) | 使用 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 提供三个只读 stdio 工具 |
| [agent.py](codepilot/agent.py) | 保留早期手写工具循环，便于对照理解工作流与分支 |

PocketFlow 和 BM25S 通过依赖接入。许可证见 [PocketFlow](notices/PocketFlow.txt) 和 [BM25S](notices/BM25S.txt)。仓库工具、工作流节点、任务、评测器和工作台均为本项目实现。项目没有复制完整上游应用。

## 接入 MCP 与自动化测试

```powershell
# 让支持 stdio 的 MCP 客户端启动该命令，工作目录为项目根目录
uv run --frozen --extra mcp python -m codepilot mcp ./demo

# 普通测试无需模型
uv run --frozen python -m pytest -q

# 额外运行真实 Docker 和 MCP 握手测试
$env:CP_DOCKER_TEST="1"
$env:CP_MCP_TEST="1"
uv run --frozen --extra mcp python -m pytest -q
```

MCP 服务在启动时读取一次快照，只提供 list_files、search_code 和 read_lines。目录修改后需要重启该服务。客户端调用这些工具可能把检索内容交给它使用的模型，请自行选择可分享的项目。

## 支持范围

- 针对有可复现 pytest 失败用例的小型 Python 项目。最多 400 个 UTF-8 Python 文件，单文件 128 KB，总计 2 MB。路径各段只允许字母、数字、下划线开头，可包含点和连字符。忽略隐藏目录、虚拟环境和非 Python 资源。默认镜像只有 Python 3.12、pytest 与其依赖，依赖第三方框架、外部服务、配置文件或数据文件的测试需要自行适配。
- 基于唯一原文匹配顺序替换，每次最多 8 处、350 行差异。只改已有文件，禁止修改测试目录、标准测试文件、conftest.py 等。模型不能直接执行终端指令。临时副本不是运行任意不可信项目的完整安全边界。
- 最多 3 轮补丁、10 次请求。每次请求前若累计 Token 已达 40,000 则停止，最后一次可能超出阈值。节点之间检查取消状态与 240 秒时限。已发出的 API 请求可能仍会完成并计费。
- 本地过滤只识别部分常见密钥格式。请勿导入真实凭据、私有客户数据或未经许可的仓库。模型服务可能收到所选项目中的任意 Python 文件片段。
