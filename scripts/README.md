# scripts

人工执行的初始化、诊断、演示、编译和备份工具。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `backup.py` | 离线、带校验的运行数据备份/恢复，可选择包含私有配置。 | `backup`、`restore`、`main` |
| `bootstrap.py` | 创建本机用户和登录 Token 文件，拒绝覆盖已有令牌。 | — |
| `build_native.py` | 使用目标平台 C++ 编译器生成 FastDMF 动态库及构建指纹。 | `library_path`、`main` |
| `check_pdf.py` | 本机 PDF 诊断命令，与后端使用相同提取器。 | `main` |
| `demo.py` | 隔离的合成数据端到端演示：API、质检、确认、计算与 CSV。 | `run_demo` |
| `multimodel_demo.py` | 隔离的五模型合成验收与产物整理。 | `run` |
| `pdf_extract.py` | 固定 PDF 解析子进程，支持双解析器、页数/文本限制及清晰错误。 | `ParseIssue`、`check_count`、`append_text`、`extract`、`main` |
| `statistics_demo.py` | 隔离的合成队列、计算、对话及统计分析演示。 | `run` |

常用命令：

```powershell
python -m scripts.backup backup --data-dir .data --archive backups/before_change.zip --include-secrets
python -m scripts.build_native
python -m scripts.check_pdf --help
```

备份时先停止 API、Worker、Streamlit；密钥文件 `.local_keys.json` 位于工程根目录，需另行保管。
