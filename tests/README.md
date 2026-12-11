# tests

自动化回归用例。测试在临时数据目录中运行，不能替代真实队列验收。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `test_agent_workflow.py` | 验证Agent 路由、任务确认、故障对账和会话流程。 | `AgentWorkflowTests` |
| `test_atlas_knowledge_pipeline.py` | 验证官方图谱坐标与知识库自动处理。 | `AtlasKnowledgeTests` |
| `test_chat_ui_v102.py` | 验证聊天消息生命周期、局部更新及私有缓存。 | `ClientCacheTests`、`fixture_client`、`ChatUITests` |
| `test_document_translation.py` | 验证原文关联翻译、续跑和产物。 | `TranslationTests` |
| `test_knowledge_projects_v11.py` | 验证Wiki 进入模型请求、项目权限、删除与恢复。 | `KnowledgeProjectsTests` |
| `test_model_connection_v101.py` | 验证模型连接协议和供应商错误分类。 | `failure`、`FailureTests`、`ConnectionTests`、`ConnectionUITests` |
| `test_multimodel.py` | 验证多模型数值与执行覆盖。 | `fixture`、`settings`、`NumericalModels`、`MultiModelAPI` |
| `test_pdf_extraction.py` | 验证PDF 解析、页码来源和提取错误。 | `make_pdf`、`PdfExtractionTests` |
| `test_project.py` | 验证基础项目、认证、方案、任务和证据版本。 | `dataset_fixture`、`parameters`、`ProjectTests`、`ModelFactoryTests`、`GatewayTests` |
| `test_qc_original.py` | 验证原始质检规则与一致性。 | `MatrixInspectionTests`、`RunTests` |
| `test_result_agent.py` | 验证结果解读、真实数值和模型请求边界。 | `ResultAgentTests` |
| `test_statistics_workspace.py` | 验证统计协议、工作台状态和导出。 | `cohort`、`StatisticsWorkspaceTests` |
| `test_team_knowledge_ops.py` | 验证多角色协作、知识来源和后台操作。 | `TeamKnowledgeOps` |
| `test_text_encoding.py` | 验证中英文文件解码和 Windows 编码。 | `EncodingTests` |
| `test_user_workflow.py` | 验证按真实用户步骤导入、选择、计算及结果读取。 | `Upload`、`ParserTests`、`WorkflowTests` |
| `test_v03.py` | 验证v0.3 数值一致性、上传命名和连接协议。 | `Upload`、`NumericalTests`、`V03Tests` |
| `test_v09_workflow.py` | 验证v0.9 批量上传、坐标关联、会话恢复与提示词映射。 | `Workflow09Tests` |
| `test_v10_knowledge.py` | 验证段落切分、中英检索、失败重试及删除恢复。 | `KnowledgeV10Tests` |
| `test_v10_orchestration.py` | 验证完整计划、自主接续、重规划与统计门控。 | `OrchestrationTests` |
