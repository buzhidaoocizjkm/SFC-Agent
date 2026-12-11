# agent/agents

四个角色及只读证据 Agent 的共用实现。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `evidence_agent.py` | QC/Reviewer 的共享只读 Agent 基类；限制可用工具和循环步数，并缓存有来源版本的结构化建议。 | `Advice`、`EvidenceAgent` |
| `planner.py` | Planner；把用户要求与当前事实转为类型化规划/重规划决定，不接收模型生成的任意代码。 | `PlannerAgent` |
| `qc.py` | QC 角色及其质检证据工具白名单；科学质检规则由确定性程序执行。 | `QCAgent` |
| `reporter.py` | Reporter；围绕已登记事实解释结果、统计，并分段翻译文献。 | `ReporterAgent` |
| `reviewer.py` | Reviewer 角色；读取方案、质检、结果或统计报告做独立复核。 | `ReviewerAgent` |
| `team.py` | 组装四个 Agent 角色实例，提供统一协作入口。 | `AgentTeam` |
