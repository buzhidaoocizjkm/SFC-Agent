# 自有代码逐文件索引

这是根据本次上传源码核对的文件职责索引。第三方虚拟环境和 Eigen 库按依赖边界说明，不把它们算作自行实现的业务模块。所有原有 Python/C++/MATLAB 文件保持原字节。

## agent/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## agent/agents/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## agent/agents/evidence_agent.py

QC/Reviewer 的共享只读 Agent 基类；限制可用工具和循环步数，并缓存有来源版本的结构化建议。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Advice` | 本文件的类型或执行对象。 |
| 类 | `EvidenceAgent` | 本文件的类型或执行对象。 |
| 方法 | `EvidenceAgent.tools` | 该类的公开操作。 |
| 方法 | `EvidenceAgent.run` | 该类的公开操作。 |

## agent/agents/planner.py

Planner；把用户要求与当前事实转为类型化规划/重规划决定，不接收模型生成的任意代码。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `PlannerAgent` | 本文件的类型或执行对象。 |
| 方法 | `PlannerAgent.decide` | 该类的公开操作。 |
| 方法 | `PlannerAgent.replan` | Replan the remaining work using actual execution observations. |

## agent/agents/qc.py

QC 角色及其质检证据工具白名单；科学质检规则由确定性程序执行。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `QCAgent` | 本文件的类型或执行对象。 |

## agent/agents/reporter.py

Reporter；围绕已登记事实解释结果、统计，并分段翻译文献。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ReporterAgent` | Own report prompt/context; no permission to submit or approve. |
| 方法 | `ReporterAgent.translate_chunk` | 该类的公开操作。 |
| 方法 | `ReporterAgent.interpret` | 该类的公开操作。 |
| 方法 | `ReporterAgent.explain_statistics` | 该类的公开操作。 |

## agent/agents/reviewer.py

Reviewer 角色；读取方案、质检、结果或统计报告做独立复核。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ReviewerAgent` | 本文件的类型或执行对象。 |

## agent/agents/team.py

组装四个 Agent 角色实例，提供统一协作入口。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `AgentTeam` | 本文件的类型或执行对象。 |
| 方法 | `AgentTeam.qc_review` | 该类的公开操作。 |
| 方法 | `AgentTeam.review` | 该类的公开操作。 |

## agent/language.py

离线命令识别与模型名称、统计请求和参数修改的有限解析。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `mentioned_models` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `is_statistics` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `stats_decision` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `model_edit` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## agent/plan_executor.py

完整 Plan-and-Execute 执行器；保存十步计划、依赖、每步观察和受约束的重规划。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `PlanExecutor` | 本文件的类型或执行对象。 |
| 方法 | `PlanExecutor.start` | 该类的公开操作。 |
| 方法 | `PlanExecutor.run` | 该类的公开操作。 |
| 方法 | `PlanExecutor.execute` | 该类的公开操作。 |

## agent/react_agent.py

Agent 主编排入口；以 LangGraph 保存对话状态，路由规划、问答、结果和统计请求，组合工具事实与模型回答。文件名中的 React 不代表所有任务都采用同一种 ReAct 循环。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `AgentState` | 本文件的类型或执行对象。 |
| 函数 | `route_message` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `general_knowledge_request` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `readonly_result_request` | A result question can never turn into scientific writes via the planner. |
| 函数 | `compact_result` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `answer_facts` | Bounded, structured evidence. Do not truncate a serialized object midway. |
| 函数 | `validate_interpretation` | Catch empty planning and unsupported inference, not claim semantic accuracy. |
| 类 | `ModelAudit` | 本文件的类型或执行对象。 |
| 方法 | `ModelAudit.on_chat_model_start` | 该类的公开操作。 |
| 方法 | `ModelAudit.on_llm_end` | 该类的公开操作。 |
| 方法 | `ModelAudit.on_llm_error` | 该类的公开操作。 |
| 类 | `ReactAgent` | 本文件的类型或执行对象。 |
| 方法 | `ReactAgent.response` | 该类的公开操作。 |
| 方法 | `ReactAgent.execute` | 该类的公开操作。 |
| 方法 | `ReactAgent.execute_stream` | 该类的公开操作。 |
| 方法 | `ReactAgent.history` | 该类的公开操作。 |

## agent/task_workflow.py

持久化领域流程；管理检查、方案、确认、计算、缺失条件和任务恢复。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `offline_decision` | Narrow explicit commands for offline acceptance, not a pretend language model. |
| 类 | `TaskWorkflow` | 本文件的类型或执行对象。 |
| 方法 | `TaskWorkflow.load` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.save` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.call` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.new` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.invalidate` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.select_dataset` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.compact_inspection` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.inspect` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.prepare` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.approve` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.submit` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.reconcile` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.advance` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.public` | 该类的公开操作。 |
| 方法 | `TaskWorkflow.narrative` | 该类的公开操作。 |

## agent/tools/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## agent/tools/agent_tools.py

注册数据、检查、结果、知识和提交等工具及其严格参数结构。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `DatasetRef` | 本文件的类型或执行对象。 |
| 类 | `ObjectRef` | 本文件的类型或执行对象。 |
| 类 | `RunRef` | 本文件的类型或执行对象。 |
| 类 | `ResultRef` | 本文件的类型或执行对象。 |
| 类 | `AnalysisRef` | 本文件的类型或执行对象。 |
| 类 | `Query` | 本文件的类型或执行对象。 |
| 类 | `Submit` | 本文件的类型或执行对象。 |
| 类 | `SubmissionRef` | 本文件的类型或执行对象。 |
| 函数 | `register_tools` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## agent/tools/middleware.py

统一工具网关；执行权限、预算、超时、有限重试、来源校验和持久审计。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `TransientReadError` | 本文件的类型或执行对象。 |
| 类 | `ToolGateway` | 本文件的类型或执行对象。 |
| 方法 | `ToolGateway.register` | 该类的公开操作。 |
| 方法 | `ToolGateway.call` | 该类的公开操作。 |

## api/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## api/main.py

FastAPI 应用工厂和 HTTP 路由；负责认证、项目权限、请求契约、后台对话启动、查询与导出。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `create_app` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## app.py

Streamlit 界面入口；连接本机 API、选择项目，并在工作台与设置之间切换。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## computation/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## computation/aggregation.py

共享预处理及节点→网络/全脑聚合、有效节点数和覆盖率汇总。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `aggregate_nodes` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `prepare` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/biophysical.py

固定种子 FastDMF 生物物理仿真和 G 参数搜索，输出拟合损失及仿真产物。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `ssim` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `normalise` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `next_g` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `simulate_trial` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/communication.py

34 类通信特征、PCA 与回归的通信 SFC；明确要求真实且匹配的 XYZ。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `matching_index` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `path_predictors` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `mfpt` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `navigation` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `predictors` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/fastdmf_native.py

ctypes 加载本平台 FastDMF 动态库，核对构建指纹并调用仿真接口。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `status` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `simulate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/graph_harmonic.py

组合拉普拉斯低频图谐波回归，按参数输出指标，默认低频 √R²。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/multilayer.py

SC/FC 两层正连接邻域重叠；处理孤立节点与无效覆盖。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/native_trial.py

固定的仿真子进程入口，隔离原生代码的内存与失败影响。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/registry.py

声明模型能力和前提条件，校验模型参数/坐标并统一分派数值计算。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `bundle_version` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `capabilities` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `validate_coordinates` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `validate_plan_models` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## computation/statistical.py

统计 SFC；预处理后按节点计算 SC 与 FC 连接轮廓的相关，默认有符号 Spearman。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `preprocess` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `calculate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## evals/browser_ui_v08.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `free_port` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/browser_ui_v09.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `free_port` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/compare.py

对比验收报告或原始数值实现，检查退化与一致性。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `compare` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/compare_original.py

对比验收报告或原始数值实现，检查退化与一致性。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `original_functions` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `compare` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v02.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v03.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v04.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v05.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v06.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v07.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v08.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v09.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v10.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v102.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/live_ui_v11.py

对应历史版本的端到端界面验收脚本；保留旧路径。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/mock_provider.py

模拟模型服务，用于协议验证，不代表真实模型回答质量。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Handler` | 本文件的类型或执行对象。 |
| 方法 | `Handler.log_message` | 该类的公开操作。 |
| 方法 | `Handler.do_POST` | 该类的公开操作。 |
| 函数 | `simulator` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/run_regression.py

执行自动回归与小规模离线路由/检索评估，输出 UTF-8 验收报告。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `evaluate` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `save_report` | Write portable UTF-8 JSON, independent of the host locale. |

## evals/verify_knowledge_v10.py

对真实配对样例或 PDF 流水线执行受限验证。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/verify_pdf_ingestion.py

对真实配对样例或 PDF 流水线执行受限验证。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/verify_real_pipeline.py

对真实配对样例或 PDF 流水线执行受限验证。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Upload` | 本文件的类型或执行对象。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/verify_real_pipeline_v09.py

对真实配对样例或 PDF 流水线执行受限验证。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Upload` | 本文件的类型或执行对象。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## evals/verify_real_pipeline_v10.py

对真实配对样例或 PDF 流水线执行受限验证。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Upload` | 本文件的类型或执行对象。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## model/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## model/diagnostics.py

提取可展示的服务错误与最终正文，区分参数、模型名、额度和截断问题，不泄露凭据或隐藏推理。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `EmptyModelAnswer` | 本文件的类型或执行对象。 |
| 类 | `IncompleteModelAnswer` | 本文件的类型或执行对象。 |
| 函数 | `provider_details` | Use the provider reason for classification; never publish its raw body. |
| 函数 | `model_failure` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `final_text` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## model/factory.py

创建真实 ChatOpenAI/OpenAI 兼容或 Ollama 模型客户端，处理超时、思考模式和流式兼容配置。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `create_http_client` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `ChatModelFactory` | 本文件的类型或执行对象。 |
| 方法 | `ChatModelFactory.generator` | 该类的公开操作。 |

## native/sfc_fastdmf.cpp

C++ 导出包装层；将固定 FastDMF 核心暴露为 ctypes 可调用接口。

## rag/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## rag/chunking.py

按段落、句子和窗口分割文本，保留原文字符位置，并扩展中英领域检索词。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `clean` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `chunks` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `expand_query` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## rag/local_index.py

持久化本地哈希特征向量及索引版本，按内容复用已有片段。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `identifier` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `get` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `build` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## rag/semantic.py

可选真实 Embedding 服务、批处理、增量索引及结果融合；需显式配置和授权。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `EmbeddingSettings` | 本文件的类型或执行对象。 |
| 函数 | `get_settings` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `save` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `embed` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `fuse` | RRF; embed only previously indexed documents. Search never bulk-uploads a corpus. |
| 函数 | `build` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## rag/vector_store.py

本项目来源与 Wiki 的版本管理、BM25/本地特征检索；过滤删除和失效证据。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `tokens` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `vector` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `VectorStoreService` | 本文件的类型或执行对象。 |
| 方法 | `VectorStoreService.add_source` | 该类的公开操作。 |
| 方法 | `VectorStoreService.replace_source` | 该类的公开操作。 |
| 方法 | `VectorStoreService.draft_wiki` | 该类的公开操作。 |
| 方法 | `VectorStoreService.suggest_draft` | 该类的公开操作。 |
| 方法 | `VectorStoreService.publish_wiki` | 该类的公开操作。 |
| 方法 | `VectorStoreService.documents` | 该类的公开操作。 |
| 方法 | `VectorStoreService.search` | 该类的公开操作。 |

## reference/models/CommunicationModel.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/DefaultParams.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/MyTuxieboCodeNew.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/communicability_wei.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/distance_bin.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/distance_wei_floyd.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/fcn_flow_graph.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/get_components.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/matching_ind_und.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/mean_first_passage_time.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/navigate.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/path_transitivity.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/retrieve_shortest_path.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/communication_fcn/search_information.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/evaluate_G_with_SSIM.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## reference/models/optimize_G_with_SSIM.m

原始模型或函数参考，文件名对应原作者实现；不替换当前 computation 计算入口。

## schemas/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## schemas/contracts.py

API、数据集、方案、工具、知识引用及模型连接等严格 Pydantic 契约。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `StrictModel` | 本文件的类型或执行对象。 |
| 类 | `ProjectInput` | 本文件的类型或执行对象。 |
| 类 | `ProjectRename` | 本文件的类型或执行对象。 |
| 类 | `KnowledgeRef` | 本文件的类型或执行对象。 |
| 类 | `KnowledgeRead` | 本文件的类型或执行对象。 |
| 类 | `KnowledgeList` | 本文件的类型或执行对象。 |
| 类 | `WikiEdit` | 本文件的类型或执行对象。 |
| 类 | `AtlasNode` | 本文件的类型或执行对象。 |
| 类 | `MatrixRecord` | 本文件的类型或执行对象。 |
| 类 | `Coordinate` | 本文件的类型或执行对象。 |
| 类 | `Coordinates` | 本文件的类型或执行对象。 |
| 类 | `DatasetInput` | 本文件的类型或执行对象。 |
| 类 | `ImportStart` | 本文件的类型或执行对象。 |
| 类 | `ReportInput` | 本文件的类型或执行对象。 |
| 类 | `StatisticalParameters` | 本文件的类型或执行对象。 |
| 类 | `PlanInput` | 本文件的类型或执行对象。 |
| 类 | `PreviewInput` | 本文件的类型或执行对象。 |
| 类 | `ConfirmInput` | 本文件的类型或执行对象。 |
| 类 | `SubmitInput` | 本文件的类型或执行对象。 |
| 类 | `JobOutput` | 本文件的类型或执行对象。 |
| 类 | `ToolInput` | 本文件的类型或执行对象。 |
| 类 | `SourceInput` | 本文件的类型或执行对象。 |
| 类 | `SourceEdit` | 本文件的类型或执行对象。 |
| 类 | `WikiClaim` | 本文件的类型或执行对象。 |
| 类 | `WikiInput` | 本文件的类型或执行对象。 |
| 类 | `ParameterPatch` | Only reviewed scientific settings; approval/identity are deliberately absent. |
| 类 | `ChatInput` | 本文件的类型或执行对象。 |
| 类 | `TaskConfirmation` | 本文件的类型或执行对象。 |
| 类 | `AnalysisDecision` | LLM tool-call contract. A model cannot approve or submit a plan directly. |
| 类 | `RouteDecision` | 本文件的类型或执行对象。 |
| 类 | `MembershipInput` | 本文件的类型或执行对象。 |
| 类 | `ProjectSettings` | 本文件的类型或执行对象。 |
| 类 | `ModelConnectionInput` | 本文件的类型或执行对象。 |

## schemas/execution.py

十步完整计划的结构、依赖验证和有限重规划策略。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ExecutionStep` | 本文件的类型或执行对象。 |
| 类 | `ReplanDecision` | 本文件的类型或执行对象。 |
| 函数 | `default_steps` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `validate_steps` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## schemas/model_parameters.py

共享预处理与通信、图谐波、多层、生物物理模型参数，区分建议默认值与已确认参数。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Settings` | 本文件的类型或执行对象。 |
| 类 | `Preprocessing` | 本文件的类型或执行对象。 |
| 类 | `Communication` | 本文件的类型或执行对象。 |
| 方法 | `Communication.positive` | 该类的公开操作。 |
| 类 | `Harmonic` | 本文件的类型或执行对象。 |
| 类 | `Multilayer` | 本文件的类型或执行对象。 |
| 类 | `Biophysical` | 本文件的类型或执行对象。 |
| 方法 | `Biophysical.coherent` | 该类的公开操作。 |
| 类 | `ModelParameters` | 本文件的类型或执行对象。 |

## schemas/statistics.py

元数据和统计请求的类型化协议，不接受可执行 Python 或猜测分组。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `StatsSchema` | 本文件的类型或执行对象。 |
| 类 | `MetadataInput` | 本文件的类型或执行对象。 |
| 类 | `StatisticsRequest` | 本文件的类型或执行对象。 |
| 类 | `StatisticsInput` | 本文件的类型或执行对象。 |

## schemas/workspace.py

工作台更新字段及版本一致性检查参数。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `WorkspacePatch` | 本文件的类型或执行对象。 |

## scripts/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## scripts/backup.py

离线、带校验的运行数据备份/恢复，可选择包含私有配置。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `backup` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `restore` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/bootstrap.py

创建本机用户和登录 Token 文件，拒绝覆盖已有令牌。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## scripts/build_native.py

使用目标平台 C++ 编译器生成 FastDMF 动态库及构建指纹。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `library_path` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/check_pdf.py

本机 PDF 诊断命令，与后端使用相同提取器。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/demo.py

隔离的合成数据端到端演示：API、质检、确认、计算与 CSV。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run_demo` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/multimodel_demo.py

隔离的五模型合成验收与产物整理。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/pdf_extract.py

固定 PDF 解析子进程，支持双解析器、页数/文本限制及清晰错误。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ParseIssue` | 本文件的类型或执行对象。 |
| 函数 | `check_count` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `append_text` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `extract` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## scripts/statistics_demo.py

隔离的合成队列、计算、对话及统计分析演示。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## services/activity.py

将 Agent、工具、计算和写作事件合并为统一运行动态。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `get` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/analysis.py

数据登记、质检任务、方案预览与确认、幂等运行提交、取消和结果查询。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `public_job` | Expose validated job status without internal numerical checkpoints. |
| 函数 | `runtime_fingerprint` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `file_hash` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `create_dataset` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `inspect_dataset` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `queue_inspection` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `create_plan` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `preview_parameters` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `confirm_plan` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `submit_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `get_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `cancel_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `retry_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/assistant_requests.py

立即受理聊天请求，持久保存请求状态并在后台处理，避免界面等待时重复发送。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `enqueue` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `public` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `process` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `run_pending` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/atlas_catalog.py

读取固定版本官方图谱质心，逐个核对 ROI 编号/名称，并关联真实坐标。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `PresetInput` | 本文件的类型或执行对象。 |
| 函数 | `load` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `matches` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `coordinates` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `catalog` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `attach` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/conversation_context.py

生成面向路由的统计上下文和列目录，不把完整被试分数直接铺进提示词。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `statistics_context` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/document_translation.py

文献译文任务、分段进度、原文关联和中英对照 Markdown 产物。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `identifier` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `create_once` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `status` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `request_translation` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render_markdown` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/identity.py

统一分析显示编码：数据名称、上海时区时间戳和短后缀；内部 ID 仍保持不变。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `create` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `active` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `bind_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `for_run` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `decorate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/ingestion.py

按被试成对导入；不完整的上传批次不能发布为可分析数据集。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `start` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `owned` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `pair` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `finalize` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/knowledge_access.py

项目资料目录、指定文献/Wiki 的分页读取、相关证据注入以及 Wiki 编辑/删除。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `valid_wiki` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `catalogue` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `read` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `explicit_request` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `named_refs` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `relevant` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `wiki_hash` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `edit_wiki` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `delete_wiki` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `create_note` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/knowledge_management.py

利用保存的原件重试失败文档，并软删除或恢复文档及来源。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `original_path` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `retry` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `set_deleted` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/knowledge_pipeline.py

组织一次上传的原件保存、解析、索引、Wiki 和可选向量化流程。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `KnowledgeUpload` | 本文件的类型或执行对象。 |
| 函数 | `process` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `overview` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/model_presentation.py

把各模型参数转为中文说明，不混淆不同模型指标。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `model_parameter_rows` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/model_settings.py

保存项目模型连接与私有密钥，验证地址并执行分阶段连接测试。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `secret_path` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `read_connection` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `validate_url` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `save` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `status` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `test_connection` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/pdf_extraction.py

隔离 PDF 提取进程，执行格式/规模限制，并返回结构化失败原因。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `validate` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `run_extraction` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/pdf_ingestion.py

PDF 原文逐页入库与文档 Wiki 草稿；不执行 OCR 或在线抓取。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `PDFInput` | 本文件的类型或执行对象。 |
| 函数 | `ingest` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `document_wiki` | Source-linked excerpts spanning all text pages; never auto-published claims. |

## services/presentation.py

将已有任务、参数、检查和结果转换为可读表格与确定性说明。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `parameter_rows` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `inspection_tables` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `result_tables` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `summarize_result` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `task_context` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `narrate_context` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `format_time` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `timeline_rows` | Use recorded durations or span start/end; never render an unexplained None. |

## services/projects.py

项目列表、改名、软删除及恢复；正在运行的任务会阻止删除。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `owned` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `listing` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `rename` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `remove` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `restore` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/reports.py

生成独立技术导出文件，并验证项目范围、路径和文件哈希。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `create` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `download` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/result_analysis.py

从完整运行记录提取描述事实和模型内差异，不重新执行 SFC 或凭两人差异推断显著性。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `_valid` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `describe_results` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `summarize_records` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `narrate_analysis` | Useful fallback, clearly marked by the caller as local descriptive analysis. |

## services/security.py

主体/项目权限、受限对象读取、调用预算和统一领域异常。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `DomainError` | 本文件的类型或执行对象。 |
| 类 | `Context` | 本文件的类型或执行对象。 |
| 方法 | `Context.require` | 该类的公开操作。 |
| 方法 | `Context.object` | 该类的公开操作。 |
| 方法 | `Context.consume` | 该类的公开操作。 |

## services/seeds.py

初始化内置方法知识；只迁移已识别且未被用户改动的旧内置来源。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `seed_knowledge` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `upgrade_builtin_knowledge` | Update only known byte-identical historical built-ins; retain old versions and stale Wiki. |

## services/statistics.py

被试级描述统计、独立/配对检验、相关、置换与 BH-FDR，保存协议和报告。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `import_metadata` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `valid` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `selected_records` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `permutation_correlation` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `_safe_number` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `compute` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `public_report` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `narrate` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## services/workspace.py

持久保存每个用户/项目当前的数据集、对话、运行和参数选择。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `identifier` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `get` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `update` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `bind_reply` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `activate_dataset` | Bind a completed upload at the server, independent of UI reruns. |
| 函数 | `summary` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## storage/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## storage/database.py

SQLite 数据结构、对象存取、账号令牌、事件、任务和成本记录。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `uid` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `canonical` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `digest` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `Database` | 本文件的类型或执行对象。 |
| 方法 | `Database.connect` | 该类的公开操作。 |
| 方法 | `Database.issue_user` | 该类的公开操作。 |
| 方法 | `Database.authenticate` | 该类的公开操作。 |
| 方法 | `Database.role` | 该类的公开操作。 |
| 方法 | `Database.put` | 该类的公开操作。 |
| 方法 | `Database.get` | 该类的公开操作。 |
| 方法 | `Database.list` | 该类的公开操作。 |
| 方法 | `Database.event` | 该类的公开操作。 |
| 方法 | `Database.events` | 该类的公开操作。 |

## tests/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## tests/test_agent_workflow.py

验证Agent 路由、任务确认、故障对账和会话流程。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `AgentWorkflowTests` | 本文件的类型或执行对象。 |
| 方法 | `AgentWorkflowTests.chat` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.resume` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.prepared` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.confirm` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_full_conversation_inspect_prepare_approve_run_results` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_text_confirmation_and_prompt_injection_cannot_approve` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_parameter_edit_invalidates_old_confirmation` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_question_about_parameter_does_not_change_draft` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_repeated_confirm_and_resume_never_create_duplicate_job` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_new_analysis_is_explicit_new_batch` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_nan_blocks_plan_and_reports_locations` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_empty_graph_threshold_blocks_without_approval` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_dataset_switch_changes_plan_and_invalidates_old_card` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_multiple_datasets_require_selection` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_missing_xyz_never_silently_runs_statistical` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_viewer_cannot_create_plan_or_confirm_other_thread` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_state_and_pending_approval_survive_api_restart` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_actual_gateway_timeout_reconciles_committed_submission` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_model_decision_uses_real_sdk_validated_tool_schema` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_model_planner_failure_never_falls_back_to_new_writes` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_decision_contract_rejects_forged_approval_and_invalid_params` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_tool_order_and_persisted_checkpoint_trace` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_discarded_draft_cannot_be_confirmed` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_inspect_only_then_request_plan` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_draft_tool_lost_reply_recovers_same_plan_nonce` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_runtime_change_invalidates_agent_approval_before_submit` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_selected_existing_run_can_be_discussed_without_replacing_task` | 该类的公开操作。 |
| 方法 | `AgentWorkflowTests.test_inspection_lost_reply_recovers_same_operation` | 该类的公开操作。 |

## tests/test_atlas_knowledge_pipeline.py

验证官方图谱坐标与知识库自动处理。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `AtlasKnowledgeTests` | 本文件的类型或执行对象。 |
| 方法 | `AtlasKnowledgeTests.atlas` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.catalog_dataset` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.upload` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.enable_embeddings` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_official_centroids_match_all_names_and_are_not_rgb` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_no_coordinate_guess_from_node_count_or_wrong_label` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_preset_new_dataset_keeps_old_result_refs_and_selected_metadata` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_text_upload_builds_persistent_index_wiki_and_reuses_content` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_pdf_upload_all_pages_indexed_and_locatable` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_partial_index_failure_retries_without_duplicate_sources` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_embedding_batch_cache_and_response_order_are_checked` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_bad_semantic_contract_keeps_local_index_and_drafts` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_upload_and_preset_permissions_and_invalid_documents` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_legacy_documents_remain_visible` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_repeat_after_publication_reuses_reviewed_wiki` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_old_coordinate_instructions_upgrade_without_replacing_user_edits` | 该类的公开操作。 |
| 方法 | `AtlasKnowledgeTests.test_semantic_rebuild_advances_beyond_first_200_chunks` | 该类的公开操作。 |

## tests/test_chat_ui_v102.py

验证聊天消息生命周期、局部更新及私有缓存。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ClientCacheTests` | 本文件的类型或执行对象。 |
| 方法 | `ClientCacheTests.setUp` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_connection_is_reused_and_cached_json_is_not_mutated_by_callers` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_workspace_and_history_remain_live_without_opt_in_cache` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_write_invalidates_read_cache_before_next_read` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_changed_result_reference_never_reuses_a_previous_result` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_project_and_authentication_changes_do_not_share_private_cached_content` | 该类的公开操作。 |
| 方法 | `ClientCacheTests.test_expired_cache_is_fetched_again` | 该类的公开操作。 |
| 函数 | `fixture_client` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `ChatUITests` | 本文件的类型或执行对象。 |
| 方法 | `ChatUITests.app` | 该类的公开操作。 |
| 方法 | `ChatUITests.poll` | 该类的公开操作。 |
| 方法 | `ChatUITests.test_messages_have_explicit_roles_and_model_source_inside_a_chat_frame` | 该类的公开操作。 |
| 方法 | `ChatUITests.test_submitted_question_stays_visible_during_wait_and_is_not_duplicated_after_completion` | 该类的公开操作。 |
| 方法 | `ChatUITests.test_more_history_and_polling_preserve_the_selected_window` | 该类的公开操作。 |
| 方法 | `ChatUITests.test_model_selection_updates_both_regions_without_rerunning_the_page` | 该类的公开操作。 |

## tests/test_document_translation.py

验证原文关联翻译、续跑和产物。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `TranslationTests` | 本文件的类型或执行对象。 |
| 方法 | `TranslationTests.upload` | 该类的公开操作。 |
| 方法 | `TranslationTests.enable` | 该类的公开操作。 |
| 方法 | `TranslationTests.tr` | 该类的公开操作。 |
| 方法 | `TranslationTests.sdk` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_english_original_persists_without_model_and_chinese_is_not_retranslated` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_real_english_pdf_translates_persists_indexes_and_downloads_bilingual` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_interrupted_translation_resumes_without_repeating_saved_chunks` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_truncated_model_output_cannot_be_saved_as_complete_translation` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_viewer_cannot_trigger_translation` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_long_document_yields_between_batches_and_finishes_on_another_worker` | 该类的公开操作。 |
| 方法 | `TranslationTests.test_original_source_limit_no_longer_fails_at_200_fragments` | 该类的公开操作。 |

## tests/test_knowledge_projects_v11.py

验证Wiki 进入模型请求、项目权限、删除与恢复。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `KnowledgeProjectsTests` | 本文件的类型或执行对象。 |
| 方法 | `KnowledgeProjectsTests.note` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.search` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_draft_wiki_is_readable_and_used_in_actual_model_request` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_knowledge_catalogue_and_paged_paper_reader` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_ordinary_chat_retrieves_wiki_without_explicit_reference` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_note_edit_delete_and_restore_do_not_leave_old_retrievable_body` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_wiki_reference_cannot_cross_project_or_read_deleted_content` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_gateway_rejects_invented_text_even_with_valid_source_hash` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_legacy_document_can_be_deleted_and_restored_without_upload_record` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_project_rename_trash_restore_preserves_knowledge` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_project_controls_require_owner_and_nonempty_name` | 该类的公开操作。 |
| 方法 | `KnowledgeProjectsTests.test_delete_project_cancels_queued_jobs_but_blocks_active_job` | 该类的公开操作。 |

## tests/test_model_connection_v101.py

验证模型连接协议和供应商错误分类。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `failure` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `FailureTests` | 本文件的类型或执行对象。 |
| 方法 | `FailureTests.test_thinking_stream_reason_is_identified_without_leaking_provider_body` | 该类的公开操作。 |
| 方法 | `FailureTests.test_plain_400_does_not_assert_a_tool_or_thinking_failure` | 该类的公开操作。 |
| 方法 | `FailureTests.test_404_includes_region_and_access_without_asserting_bad_model_name` | 该类的公开操作。 |
| 方法 | `FailureTests.test_free_quota_is_not_misreported_as_a_model_permission_error` | 该类的公开操作。 |
| 方法 | `FailureTests.test_output_length_and_tool_policy_have_distinct_reasons` | 该类的公开操作。 |
| 方法 | `FailureTests.test_tool_contract_failure_is_not_an_endpoint_failure` | 该类的公开操作。 |
| 类 | `ConnectionTests` | 本文件的类型或执行对象。 |
| 方法 | `ConnectionTests.save` | 该类的公开操作。 |
| 方法 | `ConnectionTests.response` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_snapshot_and_three_stages_are_preserved_for_success` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_failed_plain_text_does_not_run_tool_probes` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_tool_failure_preserves_text_capability` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_stream_profile_really_sends_stream_and_handles_tool_round_trip` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_factory_error_becomes_a_test_failure_instead_of_server_500` | 该类的公开操作。 |
| 方法 | `ConnectionTests.test_full_endpoint_is_rejected_and_model_whitespace_is_trimmed` | 该类的公开操作。 |
| 类 | `ConnectionUITests` | 本文件的类型或执行对象。 |
| 方法 | `ConnectionUITests.test_save_and_test_uses_the_edited_form_and_displays_the_failed_stage` | 该类的公开操作。 |

## tests/test_multimodel.py

验证多模型数值与执行覆盖。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `fixture` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `settings` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `NumericalModels` | 本文件的类型或执行对象。 |
| 方法 | `NumericalModels.test_harmonic_matches_independent_projection_and_r2_variant` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_harmonic_rejects_ambiguous_cutoff` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_multilayer_true_zero_and_missing_are_distinct` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_communication_34_features_analytical_paths_and_matching` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_ssim_matches_independent_valid_convolution` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_native_actual_finite_seeded_run` | 该类的公开操作。 |
| 方法 | `NumericalModels.test_bio_all_failed_no_fake_best_and_explicit_retry` | 该类的公开操作。 |
| 类 | `MultiModelAPI` | 本文件的类型或执行对象。 |
| 方法 | `MultiModelAPI.make_plan` | 该类的公开操作。 |
| 方法 | `MultiModelAPI.test_four_models_really_compute_separate_metrics_and_export` | 该类的公开操作。 |
| 方法 | `MultiModelAPI.test_partial_failure_retries_only_failed_model` | 该类的公开操作。 |
| 方法 | `MultiModelAPI.test_xyz_new_version_preserves_old_hash` | 该类的公开操作。 |
| 方法 | `MultiModelAPI.test_missing_tr_and_roi_rgb_rejected` | 该类的公开操作。 |
| 方法 | `MultiModelAPI.test_all_five_native_actual_and_artifact_paths` | 该类的公开操作。 |

## tests/test_pdf_extraction.py

验证PDF 解析、页码来源和提取错误。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `make_pdf` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `PdfExtractionTests` | 本文件的类型或执行对象。 |
| 方法 | `PdfExtractionTests.setUp` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.run_pdf` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_plain_pdf_has_original_page_reference_and_coverage` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_password_required_is_distinct_from_scanned_or_corrupt` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_empty_password_readable_pdf_is_not_rejected_just_for_encryption_flag` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_no_text_is_reported_after_both_backends` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_page_limit_is_explicit_and_does_not_silently_drop_pages` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_complex_content_switches_to_actual_pdfium` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_primary_timeout_uses_remaining_budget_for_actual_fallback` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_missing_fallback_returns_install_command` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_malformed_pdf_is_not_labeled_scan` | 该类的公开操作。 |
| 方法 | `PdfExtractionTests.test_invalid_child_page_coverage_is_rejected` | 该类的公开操作。 |

## tests/test_project.py

验证基础项目、认证、方案、任务和证据版本。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `dataset_fixture` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `parameters` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `ProjectTests` | 本文件的类型或执行对象。 |
| 方法 | `ProjectTests.setUp` | 该类的公开操作。 |
| 方法 | `ProjectTests.post` | 该类的公开操作。 |
| 方法 | `ProjectTests.get` | 该类的公开操作。 |
| 方法 | `ProjectTests.dataset` | 该类的公开操作。 |
| 方法 | `ProjectTests.inspected` | 该类的公开操作。 |
| 方法 | `ProjectTests.plan` | 该类的公开操作。 |
| 方法 | `ProjectTests.submit` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_authentication_required` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_metrics_count_real_calls_and_separate_schema_errors` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_status_endpoints_hide_internal_checkpoint` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_cross_project_forbidden` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_viewer_cannot_upload_or_submit` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_forged_approved_and_user_id_rejected` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_nonstandard_json_nan_rejected` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_raw_nan_blocks_and_locates` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_roi_order_not_inferred_from_shape` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_dimension_error_blocks` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_fisher_z_above_one_allowed` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_r_above_one_blocked` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_unconfirmed_and_wrong_hash_blocked` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_model_scientific_policy_not_silently_changed` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_idempotent_submission_and_durable_restart` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_same_idempotency_key_different_request_conflicts` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_deduplicated_alias_key_still_bound_to_payload` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_changed_runtime_requires_new_plan` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_parameter_preview_does_not_modify_inputs` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_empty_graph_threshold_rejected` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_failed_analysis_can_explicitly_retry` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_same_thread_concurrency_is_rejected` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_analyst_cannot_publish_wiki` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_revoked_token_rejected` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_tampered_input_refused_after_qc` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_cancel_queued_run` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_lease_single_claim_and_recovery` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_max_lease_retries_bounded` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_wiki_publish_and_stale_evidence` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_cross_project_wiki_evidence_cannot_be_used` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_langgraph_chat_checkpoint_and_private_thread` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_chat_cannot_submit_analysis_and_no_evidence_abstains` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_trace_replay_has_no_side_effect` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_unknown_tool_and_capabilities` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_no_online_semantic_accuracy_fabricated` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_external_failure_degrades_to_evidence_and_keeps_unknown_cost` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_output_qc_catches_wrong_aggregation` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_auto_wiki_draft_is_unpublished` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_model_configuration_error_degrades_without_call` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_long_valid_chat_is_bounded_for_retrieval` | 该类的公开操作。 |
| 方法 | `ProjectTests.test_actual_langchain_tool_loop_with_scripted_model` | 该类的公开操作。 |
| 类 | `ModelFactoryTests` | 本文件的类型或执行对象。 |
| 方法 | `ModelFactoryTests.test_offline_factory_no_network_model` | 该类的公开操作。 |
| 方法 | `ModelFactoryTests.test_unknown_model_mode_rejected` | 该类的公开操作。 |
| 类 | `GatewayTests` | 本文件的类型或执行对象。 |
| 方法 | `GatewayTests.asyncSetUp` | 该类的公开操作。 |
| 方法 | `GatewayTests.test_transient_reads_retry_at_most_three` | 该类的公开操作。 |
| 方法 | `GatewayTests.test_side_effect_timeout_is_unknown_not_retried` | 该类的公开操作。 |
| 方法 | `GatewayTests.test_budget_exhaustion_no_handler_execution` | 该类的公开操作。 |
| 方法 | `GatewayTests.test_invalid_parameters_are_traced` | 该类的公开操作。 |
| 方法 | `GatewayTests.test_invalid_tool_response_not_success` | 该类的公开操作。 |

## tests/test_qc_original.py

验证原始质检规则与一致性。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `MatrixInspectionTests` | 本文件的类型或执行对象。 |
| 方法 | `MatrixInspectionTests.setUp` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.check` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.codes` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_valid_input_and_no_mutation` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_nan_and_inf_location_and_serialization` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_singleton_and_non_square_rejected` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_roi_count_mismatch` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_complex_and_text_rejected` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_r_and_z_are_not_conflated` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_asymmetry_and_directed_declaration` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_extreme_finite_values_do_not_make_invalid_json` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_negative_sc_is_blocked` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_empty_structural_graph_is_blocked` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_negative_fc_reported_without_mutation` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_isolated_and_disconnected_sc` | 该类的公开操作。 |
| 方法 | `MatrixInspectionTests.test_pearson_diagonal_one_is_not_an_out_of_range_error` | 该类的公开操作。 |
| 类 | `RunTests` | 本文件的类型或执行对象。 |
| 方法 | `RunTests.create_inputs` | 该类的公开操作。 |
| 方法 | `RunTests.test_end_to_end_reports_logs_readonly_and_negative_preview` | 该类的公开操作。 |
| 方法 | `RunTests.test_bad_matrix_blocks_and_has_complete_location_file` | 该类的公开操作。 |
| 方法 | `RunTests.test_duplicate_record_id_is_not_silently_overwritten` | 该类的公开操作。 |
| 方法 | `RunTests.test_file_read_failure_is_logged_and_record_blocked` | 该类的公开操作。 |
| 方法 | `RunTests.test_pair_shape_mismatch_is_explicit` | 该类的公开操作。 |
| 方法 | `RunTests.test_output_directory_not_overwritten` | 该类的公开操作。 |
| 方法 | `RunTests.test_manifest_error_logged_and_not_zero_record_success` | 该类的公开操作。 |

## tests/test_result_agent.py

验证结果解读、真实数值和模型请求边界。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ResultAgentTests` | 本文件的类型或执行对象。 |
| 方法 | `ResultAgentTests.screenshot_run` | Reader fixture, not matrix computation or the user's missing second FC. |
| 方法 | `ResultAgentTests.activate` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.sdk` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.response` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_screenshot_result_gets_analysis_not_planning_note` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_offline_analysis_has_difference_ranking_and_scope` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_empty_reasoning_response_is_marked_failed_with_local_analysis` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_internal_plan_and_unsupported_pvalue_are_rejected` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_provider_failure_is_actionable_and_does_not_log_key` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_summary_uses_all_records_not_first_five` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_invalid_coverage_values_do_not_enter_descriptive_mean` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_model_profile_is_explicit_and_old_config_remains_valid` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_tool_probe_checks_full_three_step_protocol` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_profile_exposes_four_roles_and_prompt_files` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_comparison_can_target_subjects_after_first_twelve` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_new_key_invalidates_previous_connection_test` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_reasoning_blocks_never_become_final_answer` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_common_read_queries_never_go_through_write_planner` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_grounded_network_difference_alone_is_a_valid_answer` | 该类的公开操作。 |
| 方法 | `ResultAgentTests.test_mechanism_question_can_retrieve_methods_without_changing_result` | 该类的公开操作。 |

## tests/test_statistics_workspace.py

验证统计协议、工作台状态和导出。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `cohort` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `StatisticsWorkspaceTests` | 本文件的类型或执行对象。 |
| 方法 | `StatisticsWorkspaceTests.run_cohort` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.metadata` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.stats` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.workspace` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_descriptive_actual_values_and_csv` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_independent_student_and_welch_match_scipy` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_network_fdr_explicit_family` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_spearman_matches_scipy_and_seeded_permutation` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_exact_permutation_ties_known_result` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_missing_and_non_numeric_scores_excluded_not_zero` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_repeated_subjects_are_not_independent` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_metadata_rejects_duplicates_unknown_subjects_and_extra_fields` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_multiple_models_never_mixed_and_bio_not_fake_sfc` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_workspace_private_revision_and_dataset_switch` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_chat_automatic_run_statistics_memory_and_export` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_node_query_reads_actual_roi` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_readonly_chat_keeps_new_controls_and_metadata_can_be_cleared` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_paired_t_aligns_subject_ids_not_row_order` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_followup_score_column_and_uncorrected_p_not_q` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_document_wiki_spans_pages_and_stays_draft` | 该类的公开操作。 |
| 方法 | `StatisticsWorkspaceTests.test_natural_model_and_parameter_changes_and_no_text_approval` | 该类的公开操作。 |

## tests/test_team_knowledge_ops.py

验证多角色协作、知识来源和后台操作。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `TeamKnowledgeOps` | 本文件的类型或执行对象。 |
| 方法 | `TeamKnowledgeOps.response` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.call` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_four_roles_execute_real_sdk_tool_loops_and_read_actual_results` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_readonly_agents_cannot_see_submit_or_approve_tools` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_pdf_pages_have_real_locators_and_ocr_missing_is_reported` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_semantic_index_protocol_and_fallback_are_explicit` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_wiki_claim_exact_support_and_version_staleness` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_builtin_upgrade_preserves_custom_sources_and_old_versions` | 该类的公开操作。 |
| 方法 | `TeamKnowledgeOps.test_checksummed_backup_restore_refuses_overwrite` | 该类的公开操作。 |

## tests/test_text_encoding.py

验证中英文文件解码和 Windows 编码。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `EncodingTests` | 本文件的类型或执行对象。 |
| 方法 | `EncodingTests.test_report_round_trip_with_gbk_default` | 该类的公开操作。 |

## tests/test_user_workflow.py

验证按真实用户步骤导入、选择、计算及结果读取。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Upload` | 本文件的类型或执行对象。 |
| 类 | `ParserTests` | 本文件的类型或执行对象。 |
| 方法 | `ParserTests.test_subjects_and_realistic_schaefer_format` | 该类的公开操作。 |
| 方法 | `ParserTests.test_folder_matching_reports_missing_and_duplicate_files` | 该类的公开操作。 |
| 类 | `WorkflowTests` | 本文件的类型或执行对象。 |
| 方法 | `WorkflowTests.metadata` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_cohort_metadata_accepts_228_and_does_not_publish_missing_records` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_folder_import_idempotency_conflict_owner_and_finalize` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_asymmetric_sc_requires_explicit_method_declaration` | 该类的公开操作。 |
| 方法 | `WorkflowTests.completed_run` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_chat_persists_transcript_task_context_and_clear_selection` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_overview_limits_node_payload_and_preserves_exact_values` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_chat_can_query_a_subject_beyond_the_first_five` | 该类的公开操作。 |
| 方法 | `WorkflowTests.test_technical_reports_are_separate_authorized_files` | 该类的公开操作。 |

## tests/test_v03.py

验证v0.3 数值一致性、上传命名和连接协议。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Upload` | 本文件的类型或执行对象。 |
| 类 | `NumericalTests` | 本文件的类型或执行对象。 |
| 方法 | `NumericalTests.test_original_script_symmetrization_matches_nodes_and_aggregation` | 该类的公开操作。 |
| 方法 | `NumericalTests.test_subject_file_names_are_not_renamed_or_appended_twice` | 该类的公开操作。 |
| 方法 | `NumericalTests.test_timeline_explains_missing_durations_and_derives_span_time` | 该类的公开操作。 |
| 类 | `V03Tests` | 本文件的类型或执行对象。 |
| 方法 | `V03Tests.test_new_batches_compute_new_jobs_same_plan_remains_idempotent` | 该类的公开操作。 |
| 方法 | `V03Tests.test_approved_symmetrization_does_not_hide_nan` | 该类的公开操作。 |
| 方法 | `V03Tests.test_old_adapter_plan_is_not_silently_reused_as_new` | 该类的公开操作。 |
| 方法 | `V03Tests.connection` | 该类的公开操作。 |
| 方法 | `V03Tests.test_project_model_secrets_permissions_and_real_sdk_tool_loop` | 该类的公开操作。 |
| 方法 | `V03Tests.test_invalid_model_endpoint_is_rejected_without_sending_credentials` | 该类的公开操作。 |

## tests/test_v09_workflow.py

验证v0.9 批量上传、坐标关联、会话恢复与提示词映射。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Workflow09Tests` | 本文件的类型或执行对象。 |
| 方法 | `Workflow09Tests.workspace` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.upload` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.chat` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_exact_file_discovery_covers_all_and_flags_missing_or_multiple_formats` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_import_inspection_plan_worker_and_csv_cover_25_subjects` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_inspection_does_not_reset_chosen_models_and_parameter_changes_sync` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_missing_coordinates_then_switch_model_recovers_on_resume` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_xyz_attach_binds_new_version_without_manual_conversation_switch` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_incomplete_qc_cannot_approve_entire_cohort` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_prompt_roles_are_explicit_and_template_count_is_truthful` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_confirmed_coordinates_survive_new_upload_with_exact_roi_identity` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_changed_controls_reject_confirmation_of_previous_plan` | 该类的公开操作。 |
| 方法 | `Workflow09Tests.test_legacy_workspace_with_old_thread_repairs_automatically` | 该类的公开操作。 |

## tests/test_v10_knowledge.py

验证段落切分、中英检索、失败重试及删除恢复。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `KnowledgeV10Tests` | 本文件的类型或执行对象。 |
| 方法 | `KnowledgeV10Tests.upload` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.search` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_chunks_preserve_exact_original_ranges_and_clean_wrapped_words` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_chinese_domain_query_retrieves_english_passage_and_respects_document_filter` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_deleted_document_disappears_from_retrieval_and_can_be_restored` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_failed_pdf_retries_from_saved_original_without_new_upload` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_old_failed_record_can_be_deleted_even_if_original_is_missing` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_interrupted_entry_is_not_permanently_disabled_in_management` | 该类的公开操作。 |
| 方法 | `KnowledgeV10Tests.test_viewer_cannot_delete_or_retry_documents` | 该类的公开操作。 |

## tests/test_v10_orchestration.py

验证完整计划、自主接续、重规划与统计门控。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `OrchestrationTests` | 本文件的类型或执行对象。 |
| 方法 | `OrchestrationTests.workspace` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.prepared` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.wait_request` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.confirm` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_full_plan_is_saved_before_confirmation_and_autonomously_finishes` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_transient_failure_replans_preserves_completed_steps_and_retries` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_missing_model_requirements_are_all_reported_without_dropping_models` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_async_messages_report_status_and_reuse_current_conversation` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_typed_statistics_is_gated_until_actual_results_exist` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_new_analysis_has_distinct_display_code_without_changing_old_run_id` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_plan_validator_rejects_skipped_confirmation_and_future_dependencies` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_replan_stop_remains_paused_until_an_explicit_new_plan` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_foreign_private_activity_and_requests_are_not_visible` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_import_upload_automatically_enters_agent_plan_without_manual_chat` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_all_five_models_follow_one_plan_and_publish_four_sfc_metrics_and_bio` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_actual_sdk_accepts_full_plan_and_replanning_tool_schema` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_failed_model_job_is_replanned_and_retried_without_new_run` | 该类的公开操作。 |
| 方法 | `OrchestrationTests.test_statistics_updates_the_same_plan_after_results` | 该类的公开操作。 |

## ui/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## ui/activity_panel.py

统一显示当前规划、审查、计算、翻译和写作活动。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/chat_page.py

历史独立对话页面；当前 app.py 不再导入，依用户要求保留原文件。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `show_task` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/chat_panel.py

独立聊天区域、角色颜色、待处理消息合并、历史翻页与本轮来源展示。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `phase_for` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `message_label` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `bubble` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `active_pending` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/client.py

会话级 API 客户端、连接复用和短时只读缓存；写入后失效并隔离账号/项目。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `ApiClient` | 本文件的类型或执行对象。 |
| 方法 | `ApiClient.request` | 该类的公开操作。 |
| 方法 | `ApiClient.get` | 该类的公开操作。 |
| 方法 | `ApiClient.post` | 该类的公开操作。 |
| 方法 | `ApiClient.put` | 该类的公开操作。 |

## ui/components.py

共享标签、质检表格、技术导出和会话显示辅助。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run_label` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `model_label` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `inspection_view` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `technical_export` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `remember_reply` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/coordinate_controls.py

通信模型专用官方或自定义 XYZ 关联控件。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/data_page.py

历史独立数据页面；当前由 upload_panel/workbench 承接，保留原文件。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/knowledge_panel.py

资料/Wiki 两页管理，指定内容交给 Agent 阅读和知识库提问。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `ask_agent` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/model_controls.py

类型化数值模型参数编辑器，服务于工作台配置。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/parsing.py

浏览器上传文件的清单、图谱、矩阵、坐标和文件名配对解析。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `parse_subjects` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `parse_atlas` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `file_index` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `match_folders` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `discover_subjects` | Derive identities from exact basenames; unmatched modalities remain visible. |
| 函数 | `matrix_values` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `parse_coordinates` | Only an explicitly headed table can be interpreted as XYZ, never order.txt RGB. |

## ui/project_panel.py

侧栏项目新建、改名、删除和回收站恢复。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `create` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `manage` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `reset_project_state` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/refresh.py

刷新当前局部区域，必要时退回整页重跑。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `refresh` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/result_page.py

历史独立结果页面；当前由工作台结果区域承接，保留原文件。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/settings_page.py

模型连接、知识库、诊断和 Agent 设计设置；切换栏目时保持视图生命周期。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `trace_rows` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `model_connection` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `show_model_test` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `diagnostics` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `architecture` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/theme.py

界面颜色、字体、布局、聊天气泡和原生侧栏控制所需样式。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `apply` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `header` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `section` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `context_chips` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `journey` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/upload_panel.py

当前工作台的 SC/FC、ROI 与分组量表上传入口。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `patch_workspace` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `metadata` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## ui/workbench.py

综合工作台；数据与参数、质检、完整计划、对话、结果和统计入口。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `configuration` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `inspection` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `history_panel` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `task_card` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `result_panel` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `report_panel` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `submit_message` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `statistics_panel` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `setup_panel` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `render` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## utils/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## utils/prompt_loader.py

从固定目录加载和组合角色/报告提示词。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `load_system_prompts` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `load_report_prompts` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `load_planner_prompts` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `load_rag_prompts` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## utils/text_io.py

统一文件解码，避免乱码或静默替换字符。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `decode_text` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## validators/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## validators/matrix_qc.py

SC/FC 只读预检查；尺寸、ROI、非有限值、对称性、连通性和结构化诊断。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `timestamp` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `write_json` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 类 | `EventLog` | 本文件的类型或执行对象。 |
| 方法 | `EventLog.emit` | 该类的公开操作。 |
| 方法 | `EventLog.step` | 该类的公开操作。 |
| 方法 | `EventLog.close` | 该类的公开操作。 |
| 函数 | `issue` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `positions` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `components` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `inspect_matrix` | Inspect without mutating matrix. All element locations are one based. |
| 函数 | `load_matrix` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `sha256_file` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `run_preflight` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `main` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## validators/output_qc.py

验证数值结果结构、有效节点、聚合和指标范围。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `validate_statistical_output` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## workers/__init__.py

Python 包标记；保留包导入语义。

无顶层函数/类；通常为包标记或在脚本顶层执行初始化。

## workers/multimodel_runner.py

按记录×模型执行并保存阶段产物；部分失败不伪装为全部成功。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `write_csv` | 职责见文件说明；以函数名和类型化参数区分操作。 |
| 函数 | `run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## workers/runner.py

后台 Worker 主循环；领取任务、租约、检查、计算、失败重试和结果发布。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 类 | `Worker` | 本文件的类型或执行对象。 |
| 方法 | `Worker.claim` | 该类的公开操作。 |
| 方法 | `Worker.check_lease` | 该类的公开操作。 |
| 方法 | `Worker.heartbeat` | 该类的公开操作。 |
| 方法 | `Worker.run_one` | 该类的公开操作。 |

## workers/translation_runner.py

按租约分批翻译，保存进度并让计算任务获得执行机会。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `run` | 职责见文件说明；以函数名和类型化参数区分操作。 |

## workers/workflow_continuation.py

Worker 完成后恢复持久化领域计划，不依赖浏览器保持打开。

| 类型 | 名称 | 源码说明或定位 |
|---|---|---|
| 函数 | `resume` | 职责见文件说明；以函数名和类型化参数区分操作。 |
