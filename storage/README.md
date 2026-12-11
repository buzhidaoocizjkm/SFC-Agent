# storage

持久化对象、账号、任务和审计的 SQLite 访问层。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `database.py` | SQLite 数据结构、对象存取、账号令牌、事件、任务和成本记录。 | `uid`、`canonical`、`digest`、`Database` |
