% === 优化 G 使模拟FC与经验FC的结构相似性最大 ===
clear; clc;

%% === Step 1: 加载数据 ===
SC = readmatrix('E:/SchaDTI2/00026_ProbabilisticMatrix_OPD_400.txt');         % 结构连接矩阵（90x90）
FC_emp = load('E:\ADmazui\Full2/GretnaSFCMatrixR\rsub_026.txt');  % 经验FC矩阵（90x90）

% 确保对称
SC = (SC + SC') / 2;
SC(SC<0.001) = 0;
FC_emp = (FC_emp + FC_emp') / 2;
SC_weighted = SC;


% 确保 SC 和 FC_emp 维度一致，并且没有 NaN 或 Inf
assert(all(size(SC) == size(FC_emp)), 'SC 和 FC_emp 维度不一致');
assert(all(isfinite(SC(:))) && all(isfinite(FC_emp(:))), 'SC 或 FC_emp 包含无效值');


% 归一化经验FC到 [0, 1]，供 SSIM 使用
FC_emp_norm = (FC_emp - min(FC_emp(:))) / (max(FC_emp(:)) - min(FC_emp(:)));

%% === Step 2: 定义优化目标函数（使用 SSIM） ===
objectiveFcn = @(x) evaluate_G_with_SSIM(x.G, SC_weighted, FC_emp_norm);

%% === Step 3: 贝叶斯优化 G 参数 ===
results = bayesopt(objectiveFcn, ...
    optimizableVariable('G', [0.1, 5]), ...
    'MaxObjectiveEvaluations', 20, ...
    'IsObjectiveDeterministic', false, ...
    'AcquisitionFunctionName', 'expected-improvement', ...
    'UseParallel', true);


% === Step 4: 提取最优 G 并保存详细信息 ===
bestG = results.XAtMinObjective.G;  % 获取最优的 G 参数
fprintf('\n✅ 最优 G = %.4f\n', bestG);  % 输出最优 G 参数

% 创建一个结构体来保存详细信息
optimizationResults.bestG = bestG;  % 最优 G
optimizationResults.bestLoss = results.MinObjective;  % 最小损失
optimizationResults.objectiveTrace = results.ObjectiveTrace;  % 所有目标函数值
optimizationResults.XTrace = results.XTrace;  % 所有采样的 G 值
optimizationResults.ObjectiveMinimumTrace = results.ObjectiveMinimumTrace;  % 每次迭代的最小损失变化
optimizationResults.Iterations = length(results.ObjectiveMinimumTrace);  % 总迭代次数

% 保存详细信息到 .mat 文件
filename = sprintf('%soptimization_results_run%02d.mat', outputFolder, i);
save('F2optimization_results003.mat', 'optimizationResults');
disp('优化过程详细信息已保存到 optimization_results.mat');

%% === Step 4: 提取最优 G 并保存 ===
% bestG = results.XAtMinObjective.G;
% fprintf('\n✅ 最优 G = %.4f\n', bestG);
% save('best_G_result.mat', 'bestG');

figure;
plot(results.ObjectiveMinimumTrace, 'LineWidth', 2);
xlabel('Iteration');
ylabel('Best Loss So Far (1 - SSIM)');
title('G优化过程中的最小损失变化');
grid on;

figure;
scatter(results.XTrace.G, results.ObjectiveTrace, 100, 'filled');
xlabel('G');
ylabel('Loss (1 - SSIM)');
title('贝叶斯优化采样点');
grid on;
