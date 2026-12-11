# v0.7 覆盖原工程并验收

## 保留原目录

沿用你当前的路径：`H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project`。

1. 三个终端分别Ctrl+C，停止API、Worker和前端。
2. 停止后先备份原`.data`与`.local_keys.json`。不要删原工程或虚拟环境。
3. 解压新版ZIP，把里面`SFC_Agent_Project`目录的**内容**复制到原工程，覆盖同名代码；不要套成两层工程目录。
4. **保留原`.data`、`.local_keys.json`、`.venv_sfc312`、`native/build`**。新版ZIP不包含它们。原账号、模型配置、任务与聊天仍在原数据目录，不重新bootstrap、不新建环境。
5. 本版未改五模型适配器或C++源码。你已成功编译的Windows DLL继续使用；不要用Linux二进制替换。只有构建检查失败或首次安装才需重新编译。

在PowerShell运行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m scripts.demo
python -m scripts.statistics_demo
python -m evals.run_regression --output evals/local_v07_report.json
```

四节点demo应完成且全脑值-0.25；statistics_demo应产生描述统计、组间t与置换相关三份真实统计报告，保存在`demo_output/statistics`。两个demo使用临时账号/数据库，不污染原`.data`，不调用外部模型。

可继续验收你已构建的五模型核心：

```powershell
python -m scripts.multimodel_demo
```

没有native构建时只验收前四模型：`python -m scripts.multimodel_demo --without-biophysical`；回归跳过native用例时会明确记录，跳过不代表验证成功。

## 启动三个服务

每个新PowerShell先执行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
```

然后三个终端分别执行一条，并保持运行：

```powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
python -m workers.runner --data-dir .data
```

```powershell
python -m streamlit run app.py
```

浏览器 http://localhost:8501 。http://127.0.0.1:8000/health 应显示0.7.0。仍见旧导航时先确认API和前端已停止重启，浏览器Ctrl+F5。

## 网页验收

1. 页面只有“工作台、设置”；工作台上方上传/模型配置、下方Agent对话。旧结果自动关联；历史任务折叠，不再手填run_id。
2. 可先用`examples/statistics_cohort`：上传subject_ids.txt、atlas.csv、SC/FC两个文件夹；FC选择Pearson r、确认顺序、选择统计模型。
3. 对话“按上方设置生成方案”；检查卡片后点击“确认并计算”。Worker完成后显示完成时间、run_id与结果下载。
4. 上方附加数据上传participants.csv，然后输入“统计模型全脑做描述性统计”“统计模型两个网络做两组Welch t检验，BH校正”“统计模型全脑与BIS做Spearman相关分析，置换999次”。应返回实际n、统计量、p/q；可下载CSV与完整报告。
5. 输入“解释刚才的统计结果”，应复用原报告；输入“导出本次结果”，应出现下载按钮；无需新增耦合任务。
6. 设置中使用原千问配置，点击“测试回复与工具”；只有测试成功、回答标记为“模型回答”才能确认真实供应商接入。未配置时工具统计仍可用，但显示本地说明。密钥不发到对话中。
7. 主界面附加SFC论文后问方法依据；应能追溯原文页码。设置→知识与Wiki可审核草稿。当前未上传论文时只有项目内置方法说明，不能假定已有全网文献。

可选自动联通验收：

```powershell
python -m evals.live_ui_v07
python -m evals.verify_real_pipeline --agent
python -m evals.compare evals/v0_6_report.json evals/local_v07_report.json --output evals/local_v07_comparison.json
```

live_ui_v07使用本地协议模拟服务测试SDK调用和界面，不使用你的真实Key、不代表千问回答质量。真实数据单对参考0.10103284245044764；完整队列仍需另验收。Docker配置沿用v0.6，当前未在Docker引擎实测；不要为了本次覆盖升级迁移Windows已有数据。
