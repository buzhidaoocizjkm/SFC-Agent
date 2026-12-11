# computation

科学计算层；这里的 Python/C++ 调用产生实际数值，LLM 不替代计算。

路径相对于工程根目录。此轮只补充文档，不修改已有可执行代码或参数。

| 文件或子目录 | 用途 | 主要入口 |
|---|---|---|
| `__init__.py` | Python 包标记；保留包导入语义。 | — |
| `aggregation.py` | 共享预处理及节点→网络/全脑聚合、有效节点数和覆盖率汇总。 | `aggregate_nodes`、`prepare` |
| `biophysical.py` | 固定种子 FastDMF 生物物理仿真和 G 参数搜索，输出拟合损失及仿真产物。 | `ssim`、`normalise`、`next_g`、`simulate_trial`、`calculate` |
| `communication.py` | 34 类通信特征、PCA 与回归的通信 SFC；明确要求真实且匹配的 XYZ。 | `matching_index`、`path_predictors`、`mfpt`、`navigation`、`predictors`、`calculate` |
| `fastdmf_native.py` | ctypes 加载本平台 FastDMF 动态库，核对构建指纹并调用仿真接口。 | `status`、`simulate` |
| `graph_harmonic.py` | 组合拉普拉斯低频图谐波回归，按参数输出指标，默认低频 √R²。 | `calculate` |
| `multilayer.py` | SC/FC 两层正连接邻域重叠；处理孤立节点与无效覆盖。 | `calculate` |
| `native_trial.py` | 固定的仿真子进程入口，隔离原生代码的内存与失败影响。 | `main` |
| `registry.py` | 声明模型能力和前提条件，校验模型参数/坐标并统一分派数值计算。 | `bundle_version`、`capabilities`、`validate_coordinates`、`validate_plan_models`、`calculate` |
| `statistical.py` | 统计 SFC；预处理后按节点计算 SC 与 FC 连接轮廓的相关，默认有符号 Spearman。 | `preprocess`、`calculate` |
