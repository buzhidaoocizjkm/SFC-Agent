# prompts

四角色使用七份模板；不是七个独立 Agent。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `document_translation.txt` | 英文原文到中文的分段翻译规则与来源保留。 | — |
| `qc.txt` | QC 的来源约束与结构化质检建议。 | — |
| `result_analysis.txt` | 结果解释约束：使用已存储真实数值、覆盖全部记录、不凭空推断。 | — |
| `reviewer.txt` | Reviewer 的独立核对及避免越权要求。 | — |
| `sfc_agent.txt` | Reporter 基础约束和方法问答风格。 | — |
| `statistics_report.txt` | 统计报告的数值和推断边界。 | — |
| `task_planner.txt` | Planner 的任务理解、完整计划、前提条件和重规划约束。 | — |

组合关系：Planner→task_planner；QC→qc；Reviewer→reviewer；Reporter→基础/结果/统计/翻译四份模板。四个角色按任务按需执行，模型连接共用当前项目配置。
