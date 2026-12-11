# v0.9 覆盖升级与运行

这是覆盖原工程的完整包，不需要清空数据或重新创建账号。

## 1. 覆盖代码

1. 在 API、Worker、Streamlit 三个终端分别按 Ctrl+C，全部停止。
2. 备份原工程的 `.data` 和 `.local_keys.json`。
3. 解压新版 ZIP，把其中 `SFC_Agent_Project` 目录的**内容**复制到原工程，覆盖同名文件，避免多套一层目录。
4. 保留原 `.data`、`.local_keys.json`、`.venv_sfc312` 和 `native/build`。ZIP 不携带这些本机文件。
5. 本版未修改 computation 数值算法或原生 C++ 源码，已有 Windows FastDMF DLL 可继续保留。

原目录若仍是之前的位置，执行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

目录不同时将 Set-Location 改为自己的工程路径。不要重新 bootstrap 后再期待看到旧数据。

## 2. 启动三个服务

三个终端均进入同一原工程、激活同一环境。各执行一条：

```powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
python -m workers.runner --data-dir .data
```

```powershell
python -m streamlit run app.py
```

打开 http://localhost:8501，按 Ctrl+F5 刷新。侧栏与 http://127.0.0.1:8000/health 都应显示 **0.9.0**。只刷新浏览器、不重启 API 和 Worker，不能加载完整修复。

## 3. 按问题逐项验收

| 操作 | 应看到的结果 |
|---|---|
| 上传多人的 SC/FC，暂不上传被试清单 | 按同名文件自动匹配，配对表显示全部被试 |
| 清单只有一人，但选择了多人的矩阵 | 显示清单外名单；必须更新清单、清空清单自动配对，或明确排除其余文件 |
| 点击上传并检查 | 自动切换新数据，无需手动新对话；检查表数量与导入配对数相同 |
| 旧数据实际上只登记了一人 | 重新上传完整文件夹；新版无法恢复旧版未传给服务端的文件 |
| 通信模型保存官方坐标或自定义 XYZ | 自动关联新数据版本，可生成新方案，不再引用旧版缺坐标的数据 |
| 同一完整 ROI 清单再次上传新队列 | 沿用此前已确认的 XYZ；身份、名称或顺序不匹配时不复用 |
| 同一对话更改上方模型或参数后生成方案 | 方案同步当前设置；后台拒绝确认与当前设置不一致的旧方案 |
| 完成计算 | 默认展开全部被试全脑表，可查看子网络、节点并下载完整结果 |
| 上传英文文字 PDF | 原文先入库，翻译单独显示等待模型、排队或进度 |
| 旧英文 PDF 已入库 | 点击“生成 / 继续中文译文”，无需重新上传 |
| 模型限流、响应不完整或截断 | 原文仍保持已入库；翻译显示具体原因，可续跑而不重翻已保存段落 |
| 翻译完成 | 中文来源可本地检索，提供中英对照下载和中文 Wiki 草稿 |
| 设置 → Agent设计 | 显示 4 个角色、7 份模板，列明用途和运行时组合 |

翻译需要模型连接已启用，且 Worker 持续运行。大文档分批执行，可点击“刷新文档状态”。`--once` 只执行一个任务或批次，日常应使用上面的常驻 Worker 命令。翻译调用计入你配置的模型服务用量。

PDF 备用解析器已列在 requirements.txt 中。解析失败时查看文档行下方的具体诊断；扫描件需要先 OCR。原文成功而翻译未完成时，不必删除原文或数据库。

## 4. 可选本机回归

```powershell
python -m evals.run_regression --output evals/local_v09_report.json
python -m evals.live_ui_v09
python -m evals.verify_real_pipeline_v09 --agent
```

这些命令使用临时数据库，不修改你的 `.data`，也不调用真实模型 Key。浏览器脚本为可选开发检查，需要可运行 Chromium/Chrome，不是日常依赖。
