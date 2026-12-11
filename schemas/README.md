# schemas

严格的数据格式、参数与请求契约。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `contracts.py` | API、数据集、方案、工具、知识引用及模型连接等严格 Pydantic 契约。 | `StrictModel`、`ProjectInput`、`ProjectRename`、`KnowledgeRef`、`KnowledgeRead`、`KnowledgeList`、`WikiEdit`、`AtlasNode`、`MatrixRecord`、`Coordinate`、`Coordinates`、`DatasetInput`、`ImportStart`、`ReportInput` 等 |
| `execution.py` | 十步完整计划的结构、依赖验证和有限重规划策略。 | `ExecutionStep`、`ReplanDecision`、`default_steps`、`validate_steps` |
| `model_parameters.py` | 共享预处理与通信、图谐波、多层、生物物理模型参数，区分建议默认值与已确认参数。 | `Settings`、`Preprocessing`、`Communication`、`Harmonic`、`Multilayer`、`Biophysical`、`ModelParameters` |
| `statistics.py` | 元数据和统计请求的类型化协议，不接受可执行 Python 或猜测分组。 | `StatsSchema`、`MetadataInput`、`StatisticsRequest`、`StatisticsInput` |
| `workspace.py` | 工作台更新字段及版本一致性检查参数。 | `WorkspacePatch` |
