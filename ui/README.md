# ui

Streamlit 界面与本机 HTTP 客户端。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `activity_panel.py` | 统一显示当前规划、审查、计算、翻译和写作活动。 | `render` |
| `chat_page.py` | 历史独立对话页面；当前 app.py 不再导入，依用户要求保留原文件。 | `show_task`、`render` |
| `chat_panel.py` | 独立聊天区域、角色颜色、待处理消息合并、历史翻页与本轮来源展示。 | `phase_for`、`message_label`、`bubble`、`active_pending`、`render` |
| `client.py` | 会话级 API 客户端、连接复用和短时只读缓存；写入后失效并隔离账号/项目。 | `ApiClient` |
| `components.py` | 共享标签、质检表格、技术导出和会话显示辅助。 | `run_label`、`model_label`、`inspection_view`、`technical_export`、`remember_reply` |
| `coordinate_controls.py` | 通信模型专用官方或自定义 XYZ 关联控件。 | `render` |
| `data_page.py` | 历史独立数据页面；当前由 upload_panel/workbench 承接，保留原文件。 | `render` |
| `knowledge_panel.py` | 资料/Wiki 两页管理，指定内容交给 Agent 阅读和知识库提问。 | `ask_agent`、`render` |
| `model_controls.py` | 类型化数值模型参数编辑器，服务于工作台配置。 | `render` |
| `parsing.py` | 浏览器上传文件的清单、图谱、矩阵、坐标和文件名配对解析。 | `parse_subjects`、`parse_atlas`、`file_index`、`match_folders`、`discover_subjects`、`matrix_values`、`parse_coordinates` |
| `project_panel.py` | 侧栏项目新建、改名、删除和回收站恢复。 | `create`、`manage`、`reset_project_state` |
| `refresh.py` | 刷新当前局部区域，必要时退回整页重跑。 | `refresh` |
| `result_page.py` | 历史独立结果页面；当前由工作台结果区域承接，保留原文件。 | `render` |
| `settings_page.py` | 模型连接、知识库、诊断和 Agent 设计设置；切换栏目时保持视图生命周期。 | `trace_rows`、`render`、`model_connection`、`show_model_test`、`diagnostics`、`architecture` |
| `theme.py` | 界面颜色、字体、布局、聊天气泡和原生侧栏控制所需样式。 | `apply`、`header`、`section`、`context_chips`、`journey` |
| `upload_panel.py` | 当前工作台的 SC/FC、ROI 与分组量表上传入口。 | `patch_workspace`、`render`、`metadata` |
| `workbench.py` | 综合工作台；数据与参数、质检、完整计划、对话、结果和统计入口。 | `configuration`、`inspection`、`history_panel`、`task_card`、`result_panel`、`report_panel`、`submit_message`、`statistics_panel`、`setup_panel`、`render` |

`chat_page.py`、`data_page.py`、`result_page.py` 为历史页面，当前 app.py 不再导入；为满足不删代码的要求全部保留。
