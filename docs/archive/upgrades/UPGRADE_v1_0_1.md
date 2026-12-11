# v1.0.1 模型连接修复与百炼免费额度配置

本版修正连接错误的归类、表单保存与测试的关系，并新增明确的思考流式配置。不改数值算法、矩阵数据和已完成结果。

## 为什么出现之前的两种提示

- 旧版将所有 HTTP 400 显示为“检查工具调用、思考模式和输出长度”，并没有识别具体被拒参数。
- 旧版将所有 HTTP 404 显示为“模型名或Base URL不正确”，遗漏模型地域不可用、权限、业务空间或部署名称等原因。
- “测试回复与工具”测试的是已保存配置，表单中尚未保存的修改不会提交。因此可能看到自己没有刚刚填写的模型名。
- 模型名来自项目已保存设置或 API 进程环境变量；界面显示名称不代表服务端已确认可以调用该模型。

## 本版改动

1. 页面显示当前模型、Base URL、配置来源，新增“保存并测试”；另一个按钮明确为“测试已保存连接”。
2. 测试逐阶段显示普通文本、工具请求、工具结果回读；第一步失败时后续两步标为未执行，不误报工具失败。
3. 记录实际测试的配置快照；测试中修改设置不会把旧测试算到新配置上。
4. 根据服务错误原因区分思考/流式、工具选择、输出长度、上下文、免费额度、业务空间等；显示 HTTP、允许公开的服务错误码、参数名和 Request ID。原始错误正文及密钥不保存。
5. 配置增加“DashScope：思考＋流式”，实际通过流式协议收集完整回复和工具调用；原有标准/关闭思考设置继续保留。不会自动切换模型或增加真实调用。
6. 完整 /chat/completions、/responses 不是 Base URL；填写时给出明确提示，避免客户端再次追加路径。

## 百炼免费额度如何填写

免费额度使用百炼通用 API Key，属于普通模型 API，不需要 Coding Plan 或 Token Plan 的专属地址/密钥。

| 项目 | 建议填写 |
|---|---|
| 服务 | OpenAI兼容API / 千问 |
| Base URL | https://dashscope.aliyuncs.com/compatible-mode/v1 （北京旧域名仍可用）；或控制台提供的北京业务空间专属兼容地址 |
| 模型名称 | 百炼免费额度列表中有剩余额度的准确模型 Code，必须保留真实快照后缀 |
| API Key | 对应北京地域的通用百炼 Key；修改地址时需重新填写，界面不会跨地址自动复用密钥 |
| 兼容设置 | 混合模型可先选“DashScope混合模型：关闭思考”完成文本/工具测试；纯思考模型选“思考＋流式” |
| 超时与输出 | 可先用60秒、4096 Token验证；这不是所有模型的固定要求，仍以服务错误及模型限制为准 |

`qwen-plus`、`qwen-max`、`qwen3.7-max`、各快照是不同模型，不要因名称相似而替换。额度也不互通。免费额度不能仅凭模型名称或本地接口判断，需要在控制台核对实际余量。

官方在 2026-11-19 停止向新用户发放 qwen3.7-max 免费额度；已有老用户额度仍可用到过期或耗尽。因此，账户有其他模型免费额度不代表 qwen3.7-max 有额度。这项规则不能单独解释400/404；服务返回 AllocationQuota.FreeTierOnly 时本版会明确显示免费额度拦截，并保留用完即停保护。

先选择确实有剩余额度的模型，点击“保存并测试”。三个阶段通过后，回到工作台重新发送结果解读。普通回复通过、工具未通过时，可生成已有结果的文字解读，但规划和工具工作流仍可能受限。之前已经生成的模板回复不会自动改写。

## 覆盖升级

停止 API、Worker、Streamlit，备份 .data 和 .local_keys.json。将压缩包内 SFC_Agent_Project 的内容覆盖原工程，保留 .data、.local_keys.json、.venv_sfc312、native/build，安装 requirements.txt，然后重启三个服务。侧栏和 /health 应显示1.0.1。

启动命令与 v1.0 相同：

```powershell
python -m pip install -r requirements.txt
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

另开终端分别执行：

```powershell
python -m workers.runner --data-dir .data
```

```powershell
python -m streamlit run app.py
```

未完成方案如提示环境变化，重新生成并确认；已完成结果保留。

## 验证范围

新增接入测试使用真实 OpenAI/LangChain SDK 配合脚本化 HTTP/SSE 响应，验证三阶段闭环、思考流式协议、具体错误归类、免费额度、密钥不泄露与表单保存测试顺序。没有读取或调用用户的真实 Key，不能据此宣称用户账户连接已修好。

报告：evals/v1_0_1_report.json。真实账户的模型权限、额度和调用结果仍需在本机点击测试确认。

官方参考（核对日期：2026-12-10）：

- [新人免费额度](https://help.aliyun.com/zh/model-studio/new-free-quota)
- [OpenAI兼容Chat接口](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions)
- [百炼错误码](https://help.aliyun.com/zh/model-studio/error-code)
- [思考模式](https://www.alibabacloud.com/help/en/model-studio/deep-thinking)
