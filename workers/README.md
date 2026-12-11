# workers

独立后台进程及完成后的自动接续。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `multimodel_runner.py` | 按记录×模型执行并保存阶段产物；部分失败不伪装为全部成功。 | `write_csv`、`run` |
| `runner.py` | 后台 Worker 主循环；领取任务、租约、检查、计算、失败重试和结果发布。 | `Worker` |
| `translation_runner.py` | 按租约分批翻译，保存进度并让计算任务获得执行机会。 | `run` |
| `workflow_continuation.py` | Worker 完成后恢复持久化领域计划，不依赖浏览器保持打开。 | `resume` |
