# rag

原文可追溯的知识检索和可选学习型向量服务。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `chunking.py` | 按段落、句子和窗口分割文本，保留原文字符位置，并扩展中英领域检索词。 | `clean`、`chunks`、`expand_query` |
| `local_index.py` | 持久化本地哈希特征向量及索引版本，按内容复用已有片段。 | `identifier`、`get`、`build` |
| `semantic.py` | 可选真实 Embedding 服务、批处理、增量索引及结果融合；需显式配置和授权。 | `EmbeddingSettings`、`get_settings`、`save`、`embed`、`fuse`、`build` |
| `vector_store.py` | 本项目来源与 Wiki 的版本管理、BM25/本地特征检索；过滤删除和失效证据。 | `tokens`、`vector`、`VectorStoreService` |
