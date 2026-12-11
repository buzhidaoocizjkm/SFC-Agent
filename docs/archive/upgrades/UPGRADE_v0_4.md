# SFC Agent v0.4 覆盖升级与验收

本版将检查、参数预览、方案创建、确认后提交、状态与结果接入对话。原六页继续可用；数值算法口径不变。

## 1. 覆盖原工程

1. 三个原终端各按Ctrl+C，停止API、Worker、前端。
2. 解压ZIP，把SFC_Agent_Project里面的内容复制到原工程：
   H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project
3. 选择替换同名文件，应直接替换原app.py、agent、api等，避免多套一层目录。
4. 保留原.data、.local_keys.json、.venv_sfc312。压缩包不包含这些本机目录或凭证，不删除、不搬动、不重新bootstrap。

启动时自动新增agent_tasks表，不重置原数据库。旧会话可继续问答；选择数据集、提出分析需求即可开始新的对话分析。旧聊天里“已批准”的文字不算新版人工确认。

v0.3已能运行时无需重装依赖。本版无新增第三方包；缺包时再在原环境安装：

~~~powershell
python -m pip install -r requirements.lock.txt
~~~

## 2. 运行本机回归

~~~powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m evals.run_regression
~~~

期望unit_passed=true、unit_failures=0、unit_errors=0、offline_case_pass_rate=1.0。报告evals/latest_report.json按UTF-8保存，避免GBK编码问题。

真实单对的完整对话链路：

~~~powershell
python -m evals.verify_real_pipeline --agent
~~~

期望conversation_workflow_verified=true，全脑约0.10103284245044764，node_reference_max_error=0.0。这是已提供单对矩阵的数值对照，不能代表完整228人或脑区身份已验证。

## 3. 启动三个终端

每个终端先执行：

~~~powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
~~~

终端A：

~~~powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

终端B：

~~~powershell
python -m workers.runner --data-dir .data
~~~

终端C：

~~~powershell
python -m streamlit run app.py
~~~

打开http://localhost:8501，使用原Token。页面v0.4，http://127.0.0.1:8000/health版本0.4.0。若仍是旧版，检查旧进程、目录层级，以及三个终端是否在同一个工程。

## 4. 从聊天完成一次分析

先用examples/folder_demo中的清单、ROI和SC/FC文件夹登记数据集。Agent对话选择它，然后按下表操作。

| 操作 | 应出现的行为 |
| --- | --- |
| 帮我按默认规则做统计耦合分析 | 显示数据概况，提交后台检查，尚未提交分析 |
| 等检查完成或点击刷新并继续 | 显示检查结论、参数含义、影响预览与待确认方案 |
| SC阈值改为0.5会怎样？ | 属于问题，不修改方案 |
| 把SC阈值改为0.5 | 重新预览并生成新方案，旧确认失效 |
| 点击确认此方案并提交 | 幂等创建分析任务，显示完整run_id |
| 再确认同一方案 | 仍是同一个任务，不重复建任务 |
| Worker完成 | 显示完成时间和真实结果，可下载每被试全脑、网络、节点CSV |
| 这次结果是多少？ | 自动读取当前任务，不必输入run_id |
| 刷新网页或重启API再打开原会话 | 聊天和业务进度保留 |

四节点数据阈值0或0.5时正边未被删除，全脑均为-0.25；数值不变不意味着复用假结果，可以核对任务编号、参数和时间。

想重新计算请说“按同样参数再算一次”，再确认新方案。询问进度不会新建分析。聊天“确认执行”不会绕过方案卡片的版本确认。

## 5. 使用通义千问或兼容API

在Agent对话下方填写Base URL、模型名、API Key，保存并测试，沿用你已有的可用配置；服务地址与密钥区域应匹配。不要把密钥发送到聊天。

启用后模型通过AnalysisDecision工具调用生成动作及明确参数修改，服务端继续执行依赖、检查和计算。需要供应商支持兼容tool calling。模型规划失败不会退回规则执行新的写入，Trace可定位错误。

未配置时以上明确指令仍能验收，但界面标为离线工作流，不代表调用真实模型。本次没有你的密钥，未代测真实千问；本机协议模拟器只能验证协议与工具链，不能证明自然表达理解准确率。

## 6. 失败与恢复

| 情况 | 系统行为与处理 |
| --- | --- |
| NaN/Inf、维度或ROI声明错误 | 报告被试、矩阵、位置及建议，阻断；修正上游后重新登记，不自动填零 |
| 检查一直排队 | 确认Worker在运行且三个进程使用同一.data |
| 阈值造成无正边 | 阻断新方案，调整阈值并重新预览 |
| 参数/数据改变 | 旧确认失效，阅读新方案后重新确认 |
| 计算代码/数值依赖改变 | 原方案不能提交，重新生成并确认 |
| 提交超时、结果未知 | 在原会话刷新继续；先按保存的幂等键对账，不另建任务盲目重发 |
| 模型规划失败 | 不执行新写入，检查连接；可刷新已保存任务 |
| API/Worker重启 | 依会话状态、Worker租约和检查点恢复；已完成结果不靠聊天重算 |
| 分析失败 | 报告错误，不擅自降级科学参数；按任务页诊断及显式重试规则处理 |

网页打开会话时定时查看状态，检查/分析结束后接续，确认和刷新不调用模型。关闭网页不停止Worker；重新打开原会话后接续，不会后台无限轮询LLM。

## 7. Trace、评测及边界

Trace包含模型规划、工具参数/返回、任务状态修订和人工确认。界面显示中文、表格、进度；详细日志和JSON仍通过技术记录导出。聊天平均调用数排除自动接续/确认请求，二者另行统计。

交付报告：evals/v0_4_report.json、evals/v0_4_live_smoke.json、evals/v0_4_real_pipeline.json。代码逻辑见ARCHITECTURE.md。

~~~powershell
python -m evals.live_ui_v04
~~~

此命令使用临时本机HTTP服务、独立Worker、Streamlit AppTest和本机协议模拟器，无外部模型费用。用例通过率不等于线上成功率、真实模型语义准确率或生产P95达标。

本版只执行统计模型，其他四模型未接入，没有独立多Agent；RAG/Wiki沿用BM25＋本地哈希特征及审核机制，未新增PDF解析。完整228人、原生Windows文件夹选择、真实云模型与生产负载尚未验收。

## 本次交付验证

110项单元/集成测试及8条离线用例全部通过；本机HTTP、Streamlit AppTest、独立Worker与协议模拟器全链路通过；真实400节点单对矩阵逐节点误差0。以上是限定测试范围的结果，不是线上或真实千问的效果指标。数值计算、矩阵QC、输出QC和Worker四个文件与v0.3逐字节一致。
