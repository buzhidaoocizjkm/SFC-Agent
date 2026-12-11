# v0.8 覆盖原工程

采用你一直使用的“覆盖原工程”。原目录：

```text
H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project
```

## 覆盖步骤

1. 三个终端分别Ctrl+C，停止API、Worker和前端。
2. 停止服务后备份`.data`与`.local_keys.json`。不要删除原工程。
3. 解压新版ZIP，将内部`SFC_Agent_Project`目录的**内容**复制到原工程，覆盖同名代码。包括新的`.streamlit`、assets、ui等目录，避免套成两层工程。
4. **保留原`.data`、`.local_keys.json`、`.venv_sfc312`、`native/build`**。新版ZIP不包含它们，不重新bootstrap、不新建虚拟环境。
5. 本版数值适配器与C++源码未变，你已编译的Windows FastDMF DLL继续保留。新官方坐标作为数据版本记录，不需要重新编译。

在原工程PowerShell运行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m scripts.demo
python -m scripts.statistics_demo
python -m evals.run_regression --output evals/local_v08_report.json
```

四节点demo全脑值应为-0.25。统计demo输出在demo_output/statistics，使用临时账号/数据库，不污染原.data，不调用真实大模型。

## 启动

三个PowerShell都先执行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
```

随后三个终端分别执行一条：

```powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
python -m workers.runner --data-dir .data
```

```powershell
python -m streamlit run app.py
```

打开 http://localhost:8501 。http://127.0.0.1:8000/health 应显示0.8.0。仍见旧页面时，确认三个服务停止并从原目录重新启动，浏览器Ctrl+F5。Token在侧栏本机连接中；原供应商配置保留在原数据目录。

## 验收新功能

- 工作台：仅有数据与模型、Agent对话两个主要区域；参数和量表在折叠项中，知识库不再出现在数据附件区。旧结果可从历史分析进入。
- 通信坐标：选择通信模型。若数据中保留了完整Schaefer400编号/名称，则在通信模型坐标中选匹配的1mm或2mm来源并关联。生成新数据版本后重新检查、建方案并确认。**原order.txt的RGB不能当XYZ**；改正后不要期待与旧错误脚本数值相同。
- 文档：设置→知识库，选择一份文字PDF/TXT/MD，应自动显示入库成功、索引片段和Wiki草稿。展开检索试用验证刚上传的内容；审核Wiki后发布。
- 去重：再次选择相同文件，来源和Wiki数量不应重复增加。语义服务未启用时显示本地检索；启用并授权后上传会自动构建，失败或部分完成有状态说明，可补全重试。
- Agent：主界面问“解释本次结果”“统计模型全脑做描述性统计”“查询SFC计算依据”。所有统计数值来自工具，方法知识来自检索；真实千问需在设置中测试文本及tool calling后验收。

可选自动验收：

```powershell
python -m evals.live_ui_v08
python -m evals.verify_real_pipeline --agent
python -m evals.compare evals/v0_7_report.json evals/local_v08_report.json --output evals/local_v08_comparison.json
```

live_ui_v08使用本地协议模拟器，不调用你的真实Key。真实浏览器脚本evals/browser_ui_v08.py额外需要Playwright和可运行的本机Chromium/Chrome，通过--browser-path指定；它不是日常运行依赖，不需要为了使用项目安装。

五模型计算可继续执行`python -m scripts.multimodel_demo`；没有native构建时使用--without-biophysical。真实通信需正确坐标，FastDMF仍需真实TR；截图与合成样例不是完整队列的科学验收。
