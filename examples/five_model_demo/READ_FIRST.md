# 五模型合成验收数据

24节点、1条记录，所有矩阵与坐标均为固定随机数生成，不是被试或真实图谱。
上传subject_ids.txt、roi_networks.csv、SC和FC文件夹；FC选Pearson r。补充xyz_synthetic_only.csv，空间填synthetic_test_only，来源填固定随机测试。
选择五模型：图谐波KL=5；生物物理TR=0.1秒、步数20000、候选2、重复1、grid、SSIM窗口3。其他默认。
这些短时参数只用于软件联通，不适用于真实研究；真实数据必须使用实际TR和真实XYZ，不能套用示例。
统计/通信/图谐波/多层分别输出三级指标；FastDMF输出最优G、损失、trial轨迹、BOLD和FC。
