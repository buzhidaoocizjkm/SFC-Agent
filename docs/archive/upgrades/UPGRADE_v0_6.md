# v0.6 覆盖原工程

保留原 `.data`、`.local_keys.json`、`.venv_sfc312`。沿用原账号和项目，不重新bootstrap，不重建虚拟环境。原任务仍保留，新模型必须新建方案和任务，不自动改写旧结果。

1. 三个终端分别Ctrl+C，停止前端、API、Worker。
2. 在原工程目录备份：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
python -m scripts.backup backup --data-dir .data --archive ..\SFC_data_backup.zip --include-secrets
Copy-Item .local_keys.json ..\.local_keys_backup.json
```

第一次从v0.5升级时旧工程没有backup脚本，可先在停止服务后直接复制整个`.data`文件夹作备份，再覆盖新版。

3. 解压新版，进入压缩包内`SFC_Agent_Project`，复制其**内部内容**到原工程，选择替换同名文件。不要把整个目录再套一层。包内不含上述三个本机目录/文件，不会要求你移植虚拟环境。不要使用清空目标目录或镜像删除模式。
4. 原终端安装新增依赖：

```powershell
python -m pip install -r requirements.txt
```

5. 如需FastDMF，先构建本机C++核心：

```powershell
python -m scripts.build_native
```

Windows若提示缺编译器，安装Visual Studio Build Tools的“使用C++的桌面开发”（MSVC x64及Windows SDK），打开**x64 Native Tools Command Prompt**，执行：

```bat
cd /d "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\python.exe -m scripts.build_native
```

该步不需要MATLAB。当前已验证Linux/g++，MSVC命令路径已实现但未在原生Windows实测。可选择Docker或WSL路径；不能把Linux的.so当作Windows.dll使用。未构建时前四模型仍可验收，生物物理提交会明确阻断。

6. 回到原PowerShell：

```powershell
python -m scripts.demo
python -m scripts.multimodel_demo --without-biophysical
python -m evals.run_regression --output evals/local_v06_report.json
```

构建完成后验收全部模型：

```powershell
python -m scripts.multimodel_demo
```

结果保存在`demo_output`；使用临时账号/数据库，不污染原`.data`。合成24节点和0.1秒TR仅用于软件测试，不是研究默认参数。没有构建本机核心时回归会明确报告跳过native用例，不等于已验收FastDMF。

7. 三个PowerShell都先运行相同两行：

```powershell
Set-Location "H:\SFC_agent\SFC_Agent_Project_v0_1\SFC_Agent_Project"
.\.venv_sfc312\Scripts\Activate.ps1
```

随后分别保持一个服务运行：

```powershell
python -m uvicorn api.main:create_app --factory --host 127.0.0.1 --port 8000
```

```powershell
python -m workers.runner --data-dir .data
```

```powershell
python -m streamlit run app.py
```

浏览器访问http://localhost:8501；http://127.0.0.1:8000/health应显示0.6.0。API与Worker须使用同一工程、依赖和本机C++构建。算法/依赖改变会使旧待确认方案失效，请重新生成方案；历史结果仍可读。

## 真实数据入口

- 数据页：subject_ids.txt + ROI网络清单 + SC/FC文件夹，保留原被试名。
- 通信模型：选数据集，展开“补充真实XYZ坐标”，上传表头`roi_id,x,y,z`的CSV/TXT，填写毫米坐标空间和来源，确认顺序；保存为新数据版本后检查并选择新版本。
- 对话页：展开“模型与参数”，选择模型，填写真正缺少的设置，点击“应用并生成待确认方案”；核对数据和预处理影响，再人工确认计算。
- 生物物理：填写真实TR，固定G搜索、步数、随机种子和SSIM规则；不要套用软件测试TR。
- 结果页：按模型查看全脑/网络/节点；生物物理另页显示G/损失。完成时间和run_id直接显示，下载包括trial、BOLD及FC。
- 设置页：保存你的千问/OpenAI兼容连接并测试文本和工具闭环；密钥在本机填写，不发到聊天。真实供应商效果仍需你本机验证。

## Docker（可选）

```powershell
docker compose build
docker compose run --rm api python -m scripts.bootstrap --data-dir /data --key-file /data/local_keys.json
docker compose up -d
```

仅新建容器账号时运行bootstrap。容器使用独立`sfc-data`卷，不会自动导入你Windows原`.data`。可在自己电脑用`docker compose exec api cat /data/local_keys.json`读取本机token并填网页；不要发给他人。迁移原数据前先停服务、备份并核对路径，不混用Windows原生构建和容器方案指纹。当前容器配置未在Docker引擎实测。

## 回归与备份

```powershell
python -m evals.verify_real_pipeline --agent
python -m evals.live_ui_v06
python -m evals.compare evals/v0_5_report.json evals/local_v06_report.json --output evals/local_comparison.json
```

真实单对400节点统计参考0.10103284245044764，四节点统计示例-0.25。前者仅验收提供的单对矩阵，不代表完整队列。

备份须停服务；包含密钥时在本机妥善保存。恢复仅允许新目录：

```powershell
python -m scripts.backup restore --data-dir .data_restored --archive ..\SFC_data_backup.zip
```
