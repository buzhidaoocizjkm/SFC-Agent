# v0.9 实际模块

| 层 | 入口 | 作用 |
|---|---|---|
| 应用 | app.py、ui/theme.py、.streamlit/config.toml | 工作台/设置导航，统一样式与窄屏布局 |
| 工作台 | ui/workbench.py、upload_panel.py | 上传、配置、当前上下文、方案、对话和产物 |
| 通信坐标 | ui/coordinate_controls.py、services/atlas_catalog.py | 官方质心校验、完整编号/名称匹配、版本化关联 |
| 设置 | ui/settings_page.py、knowledge_panel.py | 连接、知识、诊断与Agent设计，按需加载 |
| API | api/main.py、schemas | 认证、项目权限、严格契约、状态和导出 |
| Agent | agent/react_agent.py、agent/agents | LangGraph编排Planner/QC/Reviewer/Reporter |
| 固定流程 | agent/task_workflow.py | 检查、预览、方案、版本确认、幂等提交、接续 |
| 工具 | agent/tools/middleware.py | 角色白名单、权限、schema、调用预算、有限重试与对账 |
| 数值 | computation、workers | 五模型计算、检查点、失败与产物，沿用v0.7 |
| 统计 | services/statistics.py | 确定性描述统计、t/相关/置换、BH、协议和报告 |
| 当前上下文 | services/workspace.py | 每用户/项目的dataset/run/thread/metadata和参数偏好 |
| 文档流水线 | services/knowledge_pipeline.py、pdf_ingestion.py | 自动解析、去重、阶段状态、索引、Wiki与可选Embedding |
| 文献翻译 | services/document_translation.py、workers/translation_runner.py、Reporter | 分段翻译、续跑、原文引用、中文索引、Wiki草稿与中英对照下载 |
| 本地索引 | rag/local_index.py、vector_store.py | 持久哈希向量、BM25、版本校验与来源定位 |
| 语义索引 | rag/semantic.py | 已授权真实Embedding、批处理/缓存、增量补全、RRF |
| 证据/Wiki | rag/vector_store.py | 来源版本、带原文摘录的claim、草稿/审核/过期 |
| 追踪/评测 | storage/database.py、evals | 请求、角色、模型/工具、RAG、文档阶段、Token与回归 |

四角色按需顺序运行，Worker和索引服务是确定性服务。结果不从论文猜测，科学计算不由LLM口算；人工确认不属于Agent工具。对话检查点、业务任务与数值产物分开持久化。当前仍是单机SQLite集成部署，分布式队列/数据库和真实供应商语义质量验收未完成。

旧ui/chat_page.py、data_page.py、result_page.py保留为历史参考，app.py不再导入。旧文档以对应版本为准；当前设计与覆盖步骤见DESIGN_v0_9.md和UPGRADE_v0_9.md。四角色对应七份模板，具体用途和运行时组合见设置→Agent设计。
