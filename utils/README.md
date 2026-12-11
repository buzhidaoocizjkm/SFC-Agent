# utils

文本解码和提示词加载等公共辅助。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `prompt_loader.py` | 从固定目录加载和组合角色/报告提示词。 | `load_system_prompts`、`load_report_prompts`、`load_planner_prompts`、`load_rag_prompts` |
| `text_io.py` | 统一文件解码，避免乱码或静默替换字符。 | `decode_text` |
