# services

按业务划分的服务层，负责对象版本和跨模块流程。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `activity.py` | 将 Agent、工具、计算和写作事件合并为统一运行动态。 | `get` |
| `analysis.py` | 数据登记、质检任务、方案预览与确认、幂等运行提交、取消和结果查询。 | `public_job`、`runtime_fingerprint`、`file_hash`、`create_dataset`、`inspect_dataset`、`queue_inspection`、`create_plan`、`preview_parameters`、`confirm_plan`、`submit_run`、`get_run`、`cancel_run`、`retry_run` |
| `assistant_requests.py` | 立即受理聊天请求，持久保存请求状态并在后台处理，避免界面等待时重复发送。 | `enqueue`、`public`、`process`、`run_pending` |
| `atlas_catalog.py` | 读取固定版本官方图谱质心，逐个核对 ROI 编号/名称，并关联真实坐标。 | `PresetInput`、`load`、`matches`、`coordinates`、`catalog`、`attach` |
| `conversation_context.py` | 生成面向路由的统计上下文和列目录，不把完整被试分数直接铺进提示词。 | `statistics_context` |
| `document_translation.py` | 文献译文任务、分段进度、原文关联和中英对照 Markdown 产物。 | `identifier`、`create_once`、`status`、`request_translation`、`render_markdown` |
| `identity.py` | 统一分析显示编码：数据名称、上海时区时间戳和短后缀；内部 ID 仍保持不变。 | `create`、`active`、`bind_run`、`for_run`、`decorate` |
| `ingestion.py` | 按被试成对导入；不完整的上传批次不能发布为可分析数据集。 | `start`、`owned`、`pair`、`finalize` |
| `knowledge_access.py` | 项目资料目录、指定文献/Wiki 的分页读取、相关证据注入以及 Wiki 编辑/删除。 | `valid_wiki`、`catalogue`、`read`、`explicit_request`、`named_refs`、`relevant`、`wiki_hash`、`edit_wiki`、`delete_wiki`、`create_note` |
| `knowledge_management.py` | 利用保存的原件重试失败文档，并软删除或恢复文档及来源。 | `original_path`、`retry`、`set_deleted` |
| `knowledge_pipeline.py` | 组织一次上传的原件保存、解析、索引、Wiki 和可选向量化流程。 | `KnowledgeUpload`、`process`、`overview` |
| `model_presentation.py` | 把各模型参数转为中文说明，不混淆不同模型指标。 | `model_parameter_rows` |
| `model_settings.py` | 保存项目模型连接与私有密钥，验证地址并执行分阶段连接测试。 | `secret_path`、`read_connection`、`validate_url`、`save`、`status`、`test_connection` |
| `pdf_extraction.py` | 隔离 PDF 提取进程，执行格式/规模限制，并返回结构化失败原因。 | `validate`、`run_extraction` |
| `pdf_ingestion.py` | PDF 原文逐页入库与文档 Wiki 草稿；不执行 OCR 或在线抓取。 | `PDFInput`、`ingest`、`document_wiki` |
| `presentation.py` | 将已有任务、参数、检查和结果转换为可读表格与确定性说明。 | `parameter_rows`、`inspection_tables`、`result_tables`、`summarize_result`、`task_context`、`narrate_context`、`format_time`、`timeline_rows` |
| `previous_builtin_sources.json` | 已知旧内置知识内容，用于只迁移未被用户改动的来源；不能当旧报告删除。 | — |
| `projects.py` | 项目列表、改名、软删除及恢复；正在运行的任务会阻止删除。 | `owned`、`listing`、`rename`、`remove`、`restore` |
| `reports.py` | 生成独立技术导出文件，并验证项目范围、路径和文件哈希。 | `create`、`download` |
| `result_analysis.py` | 从完整运行记录提取描述事实和模型内差异，不重新执行 SFC 或凭两人差异推断显著性。 | `_valid`、`describe_results`、`summarize_records`、`narrate_analysis` |
| `security.py` | 主体/项目权限、受限对象读取、调用预算和统一领域异常。 | `DomainError`、`Context` |
| `seeds.py` | 初始化内置方法知识；只迁移已识别且未被用户改动的旧内置来源。 | `seed_knowledge`、`upgrade_builtin_knowledge` |
| `statistics.py` | 被试级描述统计、独立/配对检验、相关、置换与 BH-FDR，保存协议和报告。 | `import_metadata`、`valid`、`selected_records`、`permutation_correlation`、`_safe_number`、`compute`、`public_report`、`narrate` |
| `workspace.py` | 持久保存每个用户/项目当前的数据集、对话、运行和参数选择。 | `identifier`、`get`、`update`、`bind_reply`、`activate_dataset`、`summary` |
