# agent/tools

白名单工具、严格参数与统一调用网关。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `agent_tools.py` | 注册数据、检查、结果、知识和提交等工具及其严格参数结构。 | `DatasetRef`、`ObjectRef`、`RunRef`、`ResultRef`、`AnalysisRef`、`Query`、`Submit`、`SubmissionRef`、`register_tools` |
| `middleware.py` | 统一工具网关；执行权限、预算、超时、有限重试、来源校验和持久审计。 | `TransientReadError`、`ToolGateway` |
