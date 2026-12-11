# model

语言模型连接与服务错误诊断。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `diagnostics.py` | 提取可展示的服务错误与最终正文，区分参数、模型名、额度和截断问题，不泄露凭据或隐藏推理。 | `EmptyModelAnswer`、`IncompleteModelAnswer`、`provider_details`、`model_failure`、`final_text` |
| `factory.py` | 创建真实 ChatOpenAI/OpenAI 兼容或 Ollama 模型客户端，处理超时、思考模式和流式兼容配置。 | `create_http_client`、`ChatModelFactory` |
