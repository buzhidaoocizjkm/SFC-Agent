# validators

输入与输出的确定性质检。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `matrix_qc.py` | SC/FC 只读预检查；尺寸、ROI、非有限值、对称性、连通性和结构化诊断。 | `timestamp`、`write_json`、`EventLog`、`issue`、`positions`、`components`、`inspect_matrix`、`load_matrix`、`sha256_file`、`run_preflight`、`main` |
| `output_qc.py` | 验证数值结果结构、有效节点、聚合和指标范围。 | `validate_statistical_output` |
