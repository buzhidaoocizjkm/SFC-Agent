# docs

项目总览、文件职责索引、整理说明和验证结果。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `archive/` | 从根目录归档的历史文档，源码和业务数据没有移到这里。 | — |
| `ORGANIZATION.md` | 已有说明或历史记录；具体语义以正文和对应版本为准。 | — |
| `PROJECT_GUIDE.md` | 已有说明或历史记录；具体语义以正文和对应版本为准。 | — |

## 本次说明与验收文件

| 文件 | 作用 |
|---|---|
| PROJECT_GUIDE.md | 项目功能、各层职责、Agent 协作、五模型、知识和统计实现 |
| CODE_INDEX.md | 自有及参考代码逐文件、类/函数定位 |
| ORGANIZATION.md | 缓存清理、文档归档、保留边界及应用方法 |
| ORGANIZATION_AUDIT.json | 所有原文件的保留/移位/缓存删除清单与 SHA-256 |
| VALIDATION.json | 本轮验证计数和未验证边界 |
| REGRESSION_RESULT.json | 256 项自动回归及小规模离线评估完整结果 |
| UI_FLOW_RESULT.json | HTTP、独立 Worker 和 Streamlit AppTest 的合成流程结果 |

验证不使用上传的密钥或用户数据库执行分析，不等同于实际 Windows/真实千问验收。
