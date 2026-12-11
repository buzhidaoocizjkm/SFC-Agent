# SFC Agent v0.1：本轮开发与代码阅读说明

2026-12-08。本轮交付独立工程 `SFC_Agent_Project`，含源代码、依赖快照、合成样例、测试、API契约和单机部署配置。

**是在你之前的Demo目录与职责基础上重构。原上传压缩包保留，没有直接覆盖。** 原客服业务工具与Prompt已替换，新增服务端、任务Worker、权限和持久状态。本版真正运行统计模型；另外四模型尚未接入，不能将本版描述成五模型全部完成的生产平台。

## 一、先理解两条执行路径

```mermaid
flowchart TD
    UI["Streamlit 前端"] --> API["FastAPI 认证与接口"]
    API --> PLAN["数据、预览与方案服务"]
    API --> AG["ReactAgent 显式图"]
    AG --> GW["工具网关"]
    GW --> READ["知识、结果与诊断读取"]
    PLAN --> DB["SQLite 状态与任务队列"]
    READ --> DB
    DB --> W["独立 Worker"]
    W --> CALC["统计计算与输出复核"]
    CALC --> CSV["三级 CSV 与产物登记"]
```

分析路径是固定工作流：登记数据 → 异步检查 → 展示数据情况 → 参数预览 → 建立方案 → 人工确认方案哈希 → 幂等提交 → Worker计算 → 输出复核 → 导出。

问答路径是：消息 → LangGraph规则路由 → 网关取证/查询 → 回答 → 保存会话检查点。默认回答抽取授权来源；配置并授权外部模型后，回答层使用实际LangChain `create_agent`，只暴露检索和已有结果读取工具。

模型不能通过聊天中的“批准了”直接绕过确认接口，也不能自己替换耦合公式、补齐缺失矩阵或提交任意代码。数据检查、计算、聚合、权限与参数门槛由程序控制。

## 二、与原Demo的逐项对应

| 原Demo模块 | 当前模块 | 当前职责 |
|---|---|---|
| app.py直接持有Agent | app.py | Streamlit客户端：上传/QC、参数与提交、任务结果、知识Wiki、聊天、Trace指标六个页签 |
| ReactAgent与create_agent循环 | agent/react_agent.py | 外层显式LangGraph：route→facts→answer；可选回答层使用create_agent |
| 天气/位置/模拟业务工具 | agent/tools/agent_tools.py | 检查、方案预览、提交、operation查询、结果、诊断与证据读取白名单 |
| monitor_tool日志装饰 | agent/tools/middleware.py | 权限复核、参数与返回契约、共享预算、超时、有限重试、Trace |
| 导入即创建云模型 | model/factory.py | 默认离线；按项目授权和环境变量按需创建外部模型 |
| Chroma检索模块 | rag/vector_store.py | 项目隔离BM25＋本地哈希词项向量；版本化来源与审核Wiki |
| prompt_loader | utils/prompt_loader.py及prompts | 保留加载职责，替换为SFC领域约束 |
| 普通logger/前端消息内存 | storage/database.py、LangGraph SQLite | 持久事件、身份、方案、任务、私有会话与检查点 |

这是目录与职责迁移，关键实现重新编写；没有声称原客服代码全部原样复用。直接按字节复用的是前一轮已验证的矩阵QC模块，位置为 `validators/matrix_qc.py`。原始文件路径及哈希、迁移说明在 `DEMO_PROVENANCE.json`。

## 三、这次五个阶段实际完成了什么

| 阶段 | 实现位置 | 已实现的门槛与行为 |
|---|---|---|
| 服务端schema与提交门槛 | schemas/contracts.py、services/analysis.py | 严格类型、禁止多余字段；显式ROI顺序；只提交已通过检查且确认过哈希的计划；复核原始文件及代码/数值依赖版本 |
| 工具网关与幂等/超时 | agent/tools、services/analysis.py | 白名单、每次鉴权、调用和deadline预算；默认单工具5秒；瞬态只读最多3次总尝试；副作用超时返回OUTCOME_UNKNOWN；事务化幂等请求账及任务唯一键 |
| 权限与持久状态 | services/security.py、storage、workers | token哈希、项目viewer/analyst/owner；私有聊天thread；SQLite WAL任务队列、租约心跳、逐记录checkpoint、取消、有限attempt与显式重试 |
| RAG/Wiki | rag/vector_store.py、services/seeds.py | 检索前按项目过滤；来源哈希；Wiki草稿、owner审核发布；来源更新使依赖页stale，过期内容不参与检索 |
| Trace与评测runner | API traces/metrics、evals/run_regression.py | 持久trace/span、工具参数/结果、模型输入快照与Prompt哈希；只读证据回放；回归报告及实际样本数；缺失质量与费用数据保留未知 |

状态接口不公开内部checkpoint。中间计算值需要完成输出复核和结果登记，才能作为正式结果读取。

## 四、一次统计任务的具体逻辑

1. 上传SC/FC、被试标识、FC表示类型及atlas；每个矩阵必须声明ROI排列。相同尺寸不代表顺序正确。
2. 原始矩阵保存为不可被预处理覆盖的NPY，并登记哈希。JSON中的非有限数用字符串`NaN/Inf/-Inf`传输，由QC报告；裸JSON NaN/Infinity拒绝。
3. 检查进入独立Worker：非方阵、维度/ROI错误、非有限值、SC负权、FC范围等按规则阻断；输出具体坐标、原因与处理建议。不能从矩阵推断原始配准是否正确。
4. 前端先展示数据与检查结果，再让你选择向量方向、保留零SC边、SC阈值/归一化、全脑/网络覆盖门槛。预览在副本上展示影响，不改原始数据。
5. 方案固化数据、检查、参数、适配器版本和运行环境指纹。人工确认的是具体`plan_hash`，客户端无法提交`approved=true`伪造批准。
6. 提交必须有`Idempotency-Key`。同键不同请求409；同计划换键复用任务并保存别名。HTTP只返回202和ID，长任务留在Worker中。
7. Worker按记录计算。默认Spearman、负FC置零、去对角线；**负SFC保留**。节点的未定义值以缺失及原因输出，网络/全脑对有效原生节点取算术平均，并给出有效数和覆盖率。
8. 输出复核独立检查身份、ROI/网络顺序、相关范围、有效计数和均值。低于已确认的覆盖门槛标记partial，不能悄悄视为完整成功。
9. 导出`nodes.csv`、`networks.csv`、`global.csv`，包含被试/session/run、模型、指标、方案哈希及相应质量字段。

目前每次JSON上传上限20MB，先做小批量。大队列分片/流式上传尚未实现。四节点样例仅用于验收工程逻辑，不代表真实被试。

## 五、失败后如何处理

| 失败类型 | 当前策略 |
|---|---|
| 参数不合法、越权、契约不匹配 | 直接失败并记录；不自动重试 |
| 矩阵NaN/Inf、维度或ROI声明不一致 | 阻断计算，报告坐标与排查建议；由研究者核对源数据后重新登记 |
| 瞬态只读工具超时 | 在父deadline内有限退避，最多3次总尝试 |
| 提交等副作用超时 | 标记执行结果未知，按幂等键查询；不能假定未执行 |
| Worker失联 | 有限attempt内由新租约接管，复用匹配计划的逐记录checkpoint；旧attempt不能发布 |
| 确定性计算失败 | 保存错误和Trace；原提交主体在总attempt小于3且输入/环境仍一致时显式重试；修改参数必须新方案 |
| 外部模型/配置失败 | 退回已经取得的授权证据；不自动切换到未经许可的供应商 |
| 无相关证据 | 明确说明未找到；不编造方法或结果 |

当前超时不会强杀Python线程，原生数值调用的取消也是协作式。多机调度、硬超时进程隔离、自动工单转人工未实现；人工通过错误报告与Trace处理。

## 六、RAG、Wiki、记忆与多角色的边界

来源是项目内的版本化文本。首版种子知识来自已审阅代码和已确认方法规则，并非完整论文PDF知识库。默认检索是BM25＋256维确定性哈希特征，**尚未接入训练的语义Embedding，也未迁移原Chroma索引**。

Wiki不是“把历史对话自动记成事实”。从来源生成摘录草稿后仍需审核；只有owner发布且证据版本当前的页面才能检索。来源变更后需要重新审阅依赖页。多源论文主张综合、PDF解析和来源级细粒度ACL仍待扩展。

短期会话由LangGraph SQLite checkpoint保存；长期项目知识由来源/Wiki保存；实验方案和结果是独立版本化对象。身份、token、DB连接和预算不进入会话checkpoint。前端刷新不拥有长任务状态。

Planner、QC解释、Reviewer、Reporter当前是工作流职责和提示词分工，**不是四个自治LLM互相协商**。只有当标注评测证明拆分有收益，才增加独立模型节点；科研判断的确认门槛继续保留在服务端。

## 七、Trace和指标怎样帮助定位问题

| 怀疑的问题 | 优先检查 |
|---|---|
| 知识没有召回 | rag.retrieve中的query、候选和选中文档ID、来源哈希 |
| 路由选错 | router.rules中的intent及路由规则版本 |
| 工具参数传错 | tool.*中的validated参数、schema错误和返回契约错误 |
| 下游计算失败 | worker.attempt、preprocessing、model.statistical、output.qc及错误码 |
| Prompt/模型回答错误 | llm.call、Prompt哈希、授权输入快照、工具证据、最终answer |
| 重复任务或恢复异常 | 幂等别名、task_key、attempt、worker_id及租约 |

`/metrics`统计任务终态成功率、任务首启至终态P95、各API路由P95、工具协议成功率、schema失败、重试、平均每轮工具/模型调用数及已知Token。平均步数定义为已启动工具与模型调用，失败也计入；不代表隐藏推理步数。

缺样本或供应商价格未知时显示null/unknown。工具语义准确率需要人工标注金标准，接口成功不能替代它。证据回放只读已记录的事件和模型输入，不重新执行付费API或工具。尚未接通LangSmith SaaS或OTel Collector，尚未做自动PII识别。

## 八、本次验证结果与限制

- 68项单元/集成测试通过，0失败、0错误，包含前期QC测试。
- 8条离线路由/检索/拒答用例全部通过；其中4条有目标来源的查询命中。样本很小，不推断线上准确率。
- 已通过真实本机HTTP API、两个独立Worker进程、CSV下载、LangGraph问答与Trace回放联通验证。
- Streamlit AppTest已验证登录后六个页签，0异常；未验证浏览器内文件拖拽上传交互。
- 可选LangChain工具循环以脚本模型验证；没有调用真实外部LLM、没有产生外部模型账单。
- 合成样例的节点为[-0.5,0.5,-0.5,-0.5]，全脑为-0.25，验证负SFC没有被错误清零。
- 没有完成真实被试科学验收、MATLAB/MEX、Windows实际启动、Docker构建或负载测试。当前是可运行单机版本，不能称为已验收的公网生产服务。

报告见`evals/latest_report.json`、`evals/live_smoke_report.json`、`BUILD_INFO.json`。

## 九、在你的PyCharm里运行

在解压后的`SFC_Agent_Project`工程根目录，使用Python 3.12：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe -m scripts.demo
.\.venv\Scripts\python.exe -m evals.run_regression
.\.venv\Scripts\python.exe -m scripts.bootstrap --data-dir .data --key-file .local_keys.json
```

依赖快照来自已测Linux/Python3.12；Windows可能额外解析平台依赖。本次未在Windows执行。

随后三个终端分别启动，工作目录均为工程根目录：

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
.\.venv\Scripts\python.exe -m workers.runner --data-dir .data
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

打开前端本机8501端口。用编辑器读取bootstrap生成的token，填入侧栏；不要将密钥文件上传或提交。API与Worker必须共用同一数据目录。先用`examples`合成数据，确认完整流程，再导入少量真实被试。

外部模型需环境变量配置并由项目owner单独开启`allow_external_llm`；默认无需密钥。已有调用/时间/输入字符/输出Token限额，尚无金额预算强制控制，真实API须另配供应商额度。Docker配置已提供，未做容器验收。

## 十、接下来的自定义入口

| 修改目标 | 改哪里 | 验证重点 |
|---|---|---|
| 界面字段与提交体验 | app.py | 前端字段必须对应服务端契约，不能只靠按钮保护 |
| 参数、模型选择和服务端门槛 | schemas/contracts.py、services/analysis.py | 显式语义、模型特异参数、禁止兼容性假设和默认静默更改 |
| 计算方法与输出 | computation、validators/output_qc.py | 与原脚本金标准对照，三层指标含义和缺失规则一致 |
| 新工具与故障策略 | agent/tools | 白名单、scope、入参与出参、幂等、timeout及故障注入 |
| 回答与受限路由 | prompts、agent/react_agent.py | 证据、拒答、正确工具路径及回归变化 |
| 语义检索/论文知识库 | rag | 替换检索实现；继续保留项目过滤、来源版本与Wiki审核 |
| 多人/多机生产化 | storage、workers、deploy | 数据迁移、事务/outbox、SSO、TLS、备份恢复、容量与硬超时 |

其余模型按“独立适配器→模型专属schema→原脚本对照测试→输出契约→Worker编排”的顺序接入。图谐波、通信、多层与生物物理模型的输出指标未必都是同一意义的SFC，不能直接统一名称或把所有模型都当Spearman。生物物理模型还需独立资源、时长与额外输入门槛。

建议代码阅读顺序：`README.md` → `ARCHITECTURE.md` → `schemas/contracts.py` → `api/main.py` → `services/analysis.py` → `workers/runner.py` → Agent与工具网关 → RAG/Wiki → tests及eval报告。
