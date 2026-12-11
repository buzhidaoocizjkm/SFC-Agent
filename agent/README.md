# agent

智能体编排、领域任务状态与工具边界。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `agents/` | 四个角色及只读证据 Agent 的共用实现。 | — |
| `tools/` | 白名单工具、严格参数与统一调用网关。 | — |
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `language.py` | 离线命令识别与模型名称、统计请求和参数修改的有限解析。 | `mentioned_models`、`is_statistics`、`stats_decision`、`model_edit` |
| `plan_executor.py` | 完整 Plan-and-Execute 执行器；保存十步计划、依赖、每步观察和受约束的重规划。 | `PlanExecutor` |
| `react_agent.py` | Agent 主编排入口；以 LangGraph 保存对话状态，路由规划、问答、结果和统计请求，组合工具事实与模型回答。文件名中的 React 不代表所有任务都采用同一种 ReAct 循环。 | `AgentState`、`route_message`、`general_knowledge_request`、`readonly_result_request`、`compact_result`、`answer_facts`、`validate_interpretation`、`ModelAudit`、`ReactAgent` |
| `task_workflow.py` | 持久化领域流程；管理检查、方案、确认、计算、缺失条件和任务恢复。 | `offline_decision`、`TaskWorkflow` |
