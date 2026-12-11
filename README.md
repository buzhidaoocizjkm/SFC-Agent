# SFC 科研 Agent：项目导航

基于你本次上传的完整 v1.1.0 工程整理。功能代码、启动路径和现有运行数据保持原样；这次只做缓存清理、历史文档归档和目录说明。

## 从这里开始

| 要了解什么 | 阅读入口 |
|---|---|
| 整个项目做了什么、每部分如何实现 | [项目功能与实现说明](docs/PROJECT_GUIDE.md) |
| 每个 Python/C++/MATLAB 文件的职责与类/函数定位 | [自有代码逐文件索引](docs/CODE_INDEX.md) |
| 本次移了什么、清了什么 | [整理说明](docs/ORGANIZATION.md) |
| 原文件是否保持完整 | [完整性清单](docs/ORGANIZATION_AUDIT.json) |
| 本轮实际验证了什么 | [验证结果](docs/VALIDATION.json) |
| 整理前的完整 README | [原 README](docs/archive/general/README_before_organization.md) |
| 历次设计与升级 | [历史文档](docs/archive/README.md) |

## 目录职责

| 目录/文件 | 内容 |
|---|---|
| app.py、ui/ | 工作台、对话、设置、知识库和项目管理界面 |
| api/ | 认证和 HTTP 接口 |
| agent/ | 四角色、Plan-and-Execute、工具网关和对话编排 |
| model/、prompts/ | 模型连接、错误诊断和七份模板 |
| computation/、native/ | 五类数值模型和 FastDMF 原生核心 |
| workers/ | 后台检查、计算、翻译与计划接续 |
| services/ | 上传、方案、统计、知识、项目、报告和工作台服务 |
| rag/ | 分段、版本化来源、检索和可选 Embedding |
| storage/、schemas/、validators/、utils/ | 数据库、格式、质检和公共辅助 |
| assets/ | 官方图谱与坐标资源 |
| scripts/ | 备份、诊断、编译及演示命令 |
| tests/、evals/ | 自动回归、端到端验收和历史报告 |
| examples/、reference/、demo_output/ | 原有样例、参考算法和演示产物 |
| docs/ | 当前说明和历史归档 |
| .data/ | 原有账号、数据、知识、任务、对话和产物 |
| .venv/、.venv_sfc312/ | 原有 Windows 环境；继续使用原解释器 |
| .streamlit/、.idea/、.github/、deploy/ | 界面、IDE、CI 与部署配置 |
| licenses/、THIRD_PARTY_NOTICES.md | 第三方许可与声明 |

各自有子目录均有 README；已有说明不覆盖，补充说明使用 README_PROJECT.md。运行数据和第三方安装树只在边界说明，不向其自动生成/依赖深层目录插入文档。

## 原启动方式

继续在原项目路径、原 Python 环境下启动三个服务：

```powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
python -m workers.runner --data-dir .data
python -m streamlit run app.py
```

若你原来指定了其他地址或数据根目录，请保持原配置。此次无需重新初始化项目或重新安装依赖。完整包保留上传中的运行数据、Token 与私有配置；不要用公开分享工程的方式分发它。

## 根目录其他文件

| 文件 | 职责 |
|---|---|
| requirements.txt | 直接运行依赖及固定版本 |
| requirements.lock.txt | CI/容器使用的依赖清单；两份都保留 |
| openapi.json | 已导出的接口结构；实际服务由 api/main.py 生成 |
| BUILD_INFO.json | 上传工程的版本、能力和既有验收边界，本次不改软件版本 |
| DEMO_PROVENANCE.json | 演示与参考来源记录 |
| compose.yaml、deploy/Dockerfile | 容器化部署；本机启动仍可沿用原命令 |
| .gitignore、.dockerignore | 版本管理与镜像构建的忽略规则 |
| .local_keys.json | 原有本机登录 Token，不在文档中展示内容 |

历史发布清单已归档；本次目录整理使用 docs/ORGANIZATION_AUDIT.json 核对原文件去向与内容。
