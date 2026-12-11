# 统计功能验收示例

12名合成被试、20个节点、2个网络。人工构造组差异，不能作为科研或医学证据。

在主界面依次上传 subject_ids.txt、atlas.csv、SC和FC文件夹；FC选择Pearson r，确认ROI顺序。只选统计模型，生成方案并确认计算。随后在附加数据上传participants.csv，可对话输入：

- 统计模型全脑做描述性统计。
- 统计模型两个网络做两组独立样本t检验，BH校正。
- 统计模型全脑与BIS做Spearman相关分析，置换999次。

也可直接运行 `python -m scripts.statistics_demo`，结果保存到demo_output/statistics；使用临时数据库，不接触原项目数据，也不调用外部模型。
