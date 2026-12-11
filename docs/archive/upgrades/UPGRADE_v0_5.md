# v0.5 覆盖与验收

## 覆盖

1. 在原三个终端按Ctrl+C，停止API、Worker、前端。
2. 解压ZIP，把SFC_Agent_Project文件夹里面的内容复制到原工程并替换同名文件，避免多套一层目录：
   H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project
3. 保留.data、.local_keys.json、.venv_sfc312。压缩包不含本机数据库、凭证或环境；不重新bootstrap，不重建环境。
4. 本版无新增运行依赖；如原环境缺包，再安装requirements.lock.txt。

## 回归与启动

~~~powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m evals.run_regression
~~~

应看到unit_passed=true、unit_failures=0、unit_errors=0、offline_case_pass_rate=1.0。报告按UTF-8写入evals/latest_report.json。

每个终端都先执行上面的Set-Location和激活命令，再分别运行：

~~~powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

~~~powershell
python -m workers.runner --data-dir .data
~~~

~~~powershell
python -m streamlit run app.py
~~~

打开http://localhost:8501，输入原Token。侧栏v0.5，http://127.0.0.1:8000/health返回0.5.0。看到旧界面先检查旧进程与覆盖的目录层级。

## 按截图场景验收

1. 进入对话，选择已完成的旧任务。
2. 在设置页核对模型配置，点击“测试回复与工具”。密钥不发到聊天。
3. 返回对话，输入“对于我们现在的结果进行一个简要的分析”。
4. 应有实际数值、被试差异/网络特点和解释限制；不能只回答“需要读取数据”，也不应反复罗列整份参数。
5. 新回复下方应注明模型名称；模型失败时显示本地事实来源及错误代码，不把兜底称为模型成功。
6. 再问“哪个网络差异最大”“Limbic为什么低”，应读取当前任务解释，不能新建分析任务或修改参数。
7. 结果页可打包下载四张CSV；点击“让Agent分析”应自动带入任务，无需手动输入run_id。

如果只测试普通回复通过而工具未通过，仍可解读已有结果；通过对话生成新方案需要兼容工具调用。标准设置不会额外指定思考参数。仅在所选DashScope混合模型支持时选择“关闭思考”；纯思考模型或其他服务保留标准设置。

## 其他验收

~~~powershell
python -m evals.verify_real_pipeline --agent
python -m evals.live_ui_v05
~~~

真实单对矩阵应得到全脑约0.10103284245044764、逐节点与原函数对照误差0；四节点示例仍为-0.25。界面验收使用临时本机HTTP、独立Worker、Streamlit AppTest及明确标记的协议模拟器，不调用真实云模型。

报告为evals/v0_5_report.json、v0_5_live_smoke.json、v0_5_real_pipeline.json。截图中的数值另用于只读回归夹具，不代表第二名被试的原始矩阵已提供或重新计算。

完整架构、修改理由及提示词全文见DESIGN_v0_5.md。旧版说明和评测文件仅作历史记录；本版以v0.5文档为准。

## 失败代码

| 代码 | 处理 |
| --- | --- |
| MODEL_AUTH_FAILED | 检查密钥和区域 |
| MODEL_NOT_FOUND | 检查Base URL和模型名 |
| MODEL_REQUEST_REJECTED | 核对工具支持、思考模式及输出参数 |
| MODEL_TIMEOUT | 检查网络或调整超时 |
| MODEL_EMPTY_ANSWER | 检查输出上限、思考模式和服务支持 |
| MODEL_INCOMPLETE_ANSWER | 返回内容未形成有依据的解读，已使用本地分析 |

Token统计包括连接测试、规划和回答，是用量而非质量。模型返回、最终回答可用、计算任务完成是不同指标，设置页分开呈现。不能用工程测试通过率代替真实模型语义准确率。

## 本版交付验证

126项单元/集成测试和8条离线用例通过；四页面HTTP/AppTest/独立Worker验收通过。已有结果每轮一次普通模型调用，确认/刷新不调用模型；真实400节点单对与原函数逐节点误差0。协议测试使用本机模拟器，不是实际千问语义评测。数值计算、矩阵QC、输出QC和Worker四个文件与v0.4逐字节一致。
