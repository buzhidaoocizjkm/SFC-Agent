%% ===================== 用户可配置参数 =====================
clear all; clc;
%% 加载 BN246 坐标
% % === 打开 BN246 文件 ===
% filename = 'C:/Users/Suat/Desktop/BN7network.txt';  % 请替换为你的文件路径
% fid = fopen(filename, 'r');
% if fid == -1
%     error('无法打开文件，请检查路径是否正确');
% end
% 
% % === 读取数据 ===
% % 文件每行格式：编号(int) 脑区名(string) x(float) y(float) z(float) 1-7(float)标签7大网络
% data = textscan(fid, '%d %s %f %f %f %f', 'HeaderLines',1);
% 
% % === 关闭文件 ===
% fclose(fid);


%% 设置文件路径
SC_dir = 'H:\EZ\all_7TNetwork\SC_Q3';   % BN246 SC 数据
FC_dir = 'H:\EZ\all_7TNetwork\FC_Q3';   % BN246 FC 数据
files_SC = dir(fullfile(SC_dir,'*.txt'));
files_FC = dir(fullfile(FC_dir,'*.txt'));
out_dir = 'H:\EZ\all_7TNetwork\图谐波SFC_Q3';


n_subjects = length(files_SC);
% n_regions = 246;        % BN246
n_regions = 400;        % BN246
 
% 初始化结果矩阵
rsq_all_R = zeros(n_regions,n_subjects);
subject_IDs = strings(n_subjects,1);

% 预分配 rsq 和 rsq1 数组
rsq = zeros(n_regions, 1);  % 预分配大小为 N 的 rsq 数组
rsq1 = zeros(n_regions, 1); % 预分配大小为 N 的 rsq1 数组
% Loop through each subject to load SC and FC
for s = 1:n_subjects
    fprintf('Processing subject %d/%d...\n',s,n_subjects);

    % Load SC data for the s-th subject
    SC_path = fullfile(SC_dir, files_SC(s).name);   % Get full file path
    SC = readmatrix(SC_path);                      % Read SC matrix (246x246)
    SC = (SC + SC.') / 2;  
    % SC(SC<0.001) = 0; 
    % Ensure symmetry
    SC(1:size(SC,1)+1:end) = 0;                     % Remove diagonal (self-connections)

    % Store the SC matrix for this subject
    %SC_all{s} = SC;

    % Load FC data for the s-th subject
    FC_path = fullfile(FC_dir, files_FC(s).name);   % Get full file path
    FC = readmatrix(FC_path);                      % Read FC matrix (246x246)
    FC = (FC + FC.') / 2;
    %FC(FC<0) = 0;

    % Ensure symmetry
    FC(1:size(FC,1)+1:end) = 0;                     % Remove diagonal (self-connections)

    % Store the FC matrix for this subject
    %FC_all{s} = FC;

    % 打印配对结果
    fprintf('SC file: %s   <-->   FC file: %s\n', files_SC(s).name, files_FC(s).name);

    W = SC;
    fc = FC;
    N = size(W, 1);
    % 计算结构拉普拉斯矩阵（L = D - W）
    A = W; A = -A;

    for i = 1:N
        A(i, i) = -sum(A(i, :));  % 调整对角线
    end
    B = A / max(eig(A));   % 结构拉普拉斯矩阵
    [BEC, BE] = eig(B);    % 特征向量（BEC）和特征值（BE）
    [a, b] = sort(diag(BE));  % 排序特征值和特征向量
    BE_sort = diag(a);
    BEC_sort = BEC(:, b);    % 排序后的特征矩阵（BEC_sort：特征向量）

    %% ===================== 预测模型：回归分析（结构-功能预测） =====================
    rsq_low = zeros(N, 1); % 节点级别的 R² 向量
    rsq_high = zeros(N, 1); % 节点级别的 R² 向量（用于高频模态）

    for jj = 1:N    
        y = fc(:, jj);   % 选择第 jj 个节点的功能连接值作为因变量
    
        % 使用结构拉普拉斯矩阵的第2-14个特征模态作为自变量
        % 标准化这些特征模态
        x1 = zscore(BEC_sort(:, 2:14));  % 标准化第2到第14阶特征模态
        %% ===================== 选择高频模态 =====================
        KH = 123;  % 你可以根据需要调整高频模态的起始位置
        % 从KH到N选择特征模态
        x2 = zscore(BEC_sort(:, KH:end));  % 选择高频模态（从第 KH 到第 N）

        % 执行多元线性回归（OLS），不包括自连接
        lm_low = fitlm(x1, y, 'Exclude', jj);
        % 执行多元线性回归（OLS），不包括自连接
        lm_high = fitlm(x2, y, 'Exclude', jj);


        % 记录 R²（拟合优度）
        rsq_low(jj) = lm_low.Rsquared.Ordinary; % 记录 R²
        rsq_high(jj) = lm_high.Rsquared.Ordinary; % 记录 R²
        % 检查 rsq_high 是否为零或接近零
        if rsq_high(jj) ~= 0
            rsq(jj) = rsq_low(jj) / rsq_high(jj);  % 计算 S-F 耦合
        else
            rsq(jj) = 0;  % 如果 rsq_high 为零，赋默认值 0
        end
        
        % 检查 rsq 是否为 NaN 或无穷大
        if isnan(rsq(jj)) || isinf(rsq(jj))
            rsq(jj) = 0;  % 如果结果无效，则处理为 0
        end
      

    
        % 计算 S–F coupling
        %rsq(jj) = rsq_low(jj) / rsq_high(jj);  % 计算每个节点的 S–F coupling
        %rsq1(jj) = sqrt(rsq(jj));
        rsq1(jj) = sqrt(rsq_low(jj));%只用低频
    end

    rsq_all_R(:,s) = rsq1;
    
    %% === 修复：保存正确的被试 ID（去掉 .txt） ===
    [~, clean_name] = fileparts(files_SC(s).name);
    subject_IDs(s) = clean_name;
    % ==== 新增：保存单被试结果 ====
    % === 单被试结果直接保存到 out_dir ===
    if ~exist(out_dir,'dir'), mkdir(out_dir); end
    
    outfile = fullfile(out_dir, ['rsq_' clean_name '.csv']);
    writematrix(rsq1, outfile);

end


% %% 保存 CSV（在循环外）%总的数据
% rsq_all_with_IDs = [cellstr(subject_IDs), num2cell(rsq_all_R')];
% writecell(rsq_all_with_IDs, 'OTuAllSubjectsfull1.csv');
% 
% ids_all    = data{1};        % ROI ID（可能含 0=Unknown）
% roi_names0 = data{2};        % ROI 名称（cellstr）
% labels_all = data{6};        % Yeo7 标签（0..7；0 视为 Subcortical）
% 
% % 只保留 1..n_regions 的 ROI，并按 ROI_ID 升序，与 rsq_all_R 行对齐
% keep = ids_all >= 1 & ids_all <= n_regions;
% roi_ids   = ids_all(keep);
% roi_names = roi_names0(keep);
% labels    = labels_all(keep);
% 
% [roi_ids, sortIdx] = sort(roi_ids);
% roi_names = roi_names(sortIdx);
% labels    = labels(sortIdx);
% labels    = round(labels);   % 防浮点误差
% 
% % 校验维度：此时 rsq_all_R 的行顺序应对应 ROI_ID 升序
% if size(rsq_all_R,1) ~= numel(roi_ids)
%     error('rsq_all_R 的行数与 ROI 数不一致，请检查对齐。');
% end
% 
% % 标签 -> 英文网络名（含 0 = Subcortical）
% netEN = containers.Map('KeyType','double','ValueType','char');
% netEN(0) = 'Subcortical';
% netEN(1) = 'Visual';
% netEN(2) = 'Somatomotor';
% netEN(3) = 'Dorsal Attention';
% netEN(4) = 'Ventral Attention / Salience';
% netEN(5) = 'Limbic';
% netEN(6) = 'Frontoparietal / Control';
% netEN(7) = 'Default Mode';
% 
% % ===== 跨被试汇总：对每个 ROI 在所有被试上的统计量（忽略 NaN）=====
% MeanCoupling   = mean(rsq_all_R, 2, 'omitnan');     % 每个 ROI 的平均耦合（跨被试）
% MedianCoupling = median(rsq_all_R, 2, 'omitnan');   % 中位数
% SDCoupling     = std(rsq_all_R, 0, 2, 'omitnan');   % 标准差
% Nvalid         = sum(isfinite(rsq_all_R), 2);       % 有效被试数（非 NaN）
% 
% % 网络英文名列
% Network_EN = cell(numel(labels),1);
% for i = 1:numel(labels)
%     lab = labels(i);
%     if ~isKey(netEN, lab), lab = 0; end
%     Network_EN{i} = netEN(lab);
% end
% 
% % 排序：网络 1→7 在前，0（Subcortical）最后；同网络内按 ROI_ID 升序
% label_for_sort = labels;
% label_for_sort(labels==0) = 8;  % 让 0 排在最后
% [~, ord] = sortrows([label_for_sort, roi_ids],[1 2]);
% 
% roi_ids        = roi_ids(ord);
% roi_names      = roi_names(ord);
% labels         = labels(ord);
% Network_EN     = Network_EN(ord);
% MeanCoupling   = MeanCoupling(ord);
% MedianCoupling = MedianCoupling(ord);
% SDCoupling     = SDCoupling(ord);
% Nvalid         = Nvalid(ord);
% 
% % 组装并导出表格（每行 = 1 个 ROI；“均值”是跨被试平均）
% T = table(roi_ids, roi_names, labels, Network_EN, Nvalid, ...
%           MeanCoupling, MedianCoupling, SDCoupling, ...
%           'VariableNames', {'ROI_ID','ROI_Name','YeoLabel','Network_EN','N', ...
%                             'MeanCoupling','MedianCoupling','SDCoupling'});
% 
% out_csv = 'OTuSubjectMeanCouplingfull1.csv';
% writetable(T, out_csv);
% disp(['每个脑区的跨被试均值已保存： ', out_csv]);
% 
% %% ====== 按脑区汇总：对同一脑区的所有被试耦合值取平均并另存 ======
% % 从已经读入的 BN7network.txt（变量 data）取 ROI 信息与标签
% ids_all    = data{1};        % ROI编号（可能含 0=Unknown）
% roi_names0 = data{2};        % ROI名称（cellstr）
% labels_all = data{6};        % Yeo7 标签（0..7；0 视为 Subcortical）
% 
% % 只保留 1..n_regions 的 ROI，并按 ROI_ID 升序，让顺序与 rsq_all_R 对齐
% keep = ids_all >= 1 & ids_all <= n_regions;
% roi_ids   = ids_all(keep);
% roi_names = roi_names0(keep);
% labels    = labels_all(keep);
% 
% [roi_ids, sortIdx] = sort(roi_ids);
% roi_names = roi_names(sortIdx);
% labels    = labels(sortIdx);
% labels    = round(labels);   % 防浮点误差
% 
% % 标签 -> 英文网络名（含 0=Subcortical）
% netEN = containers.Map('KeyType','double','ValueType','char');
% netEN(0) = 'Subcortical';
% netEN(1) = 'Visual';
% netEN(2) = 'Somatomotor';
% netEN(3) = 'Dorsal Attention';
% netEN(4) = 'Ventral Attention / Salience';
% netEN(5) = 'Limbic';
% netEN(6) = 'Frontoparietal / Control';
% netEN(7) = 'Default Mode';
% 
% % 计算每个脑区跨被试的统计量（忽略 NaN）
% meanR   = mean(rsq_all_R, 2, 'omitnan');         % 平均耦合（当前是平均 R²）
% medianR = median(rsq_all_R, 2, 'omitnan');       % 中位数
% sdR     = std(rsq_all_R, 0, 2, 'omitnan');       % 标准差
% nValid  = sum(isfinite(rsq_all_R), 2);           % 有效被试数
% 
% % 组装表格
% Network_EN = cell(n_regions,1);
% for i = 1:n_regions
%     lab = labels(i);
%     if ~isKey(netEN, lab), lab = 0; end  % 异常标签并入 0
%     Network_EN{i} = netEN(lab);
% end
% 
% T = [ {'ROI_ID','ROI_Name','YeoLabel','Network_EN','N','MeanCoupling','MedianCoupling','SDCoupling'} ; ...
%       [ num2cell(roi_ids), roi_names, num2cell(labels), Network_EN, ...
%         num2cell(nValid), num2cell(meanR), num2cell(medianR), num2cell(sdR) ] ];
% 
% % 按标签 1→7 排序，0（Subcortical）放最后，然后按 ROI_ID
% label_for_sort = labels;
% label_for_sort(labels==0) = 8;  % 让 0 排到最后
% [~, ord] = sortrows([label_for_sort, roi_ids],[1 2]);
% 
% T_sorted = [ T(1,:) ; T(1+ord,:) ];
% % 
% % % 写出 CSV
% % out_csv2 = 'MFC2BN246_ROI_meanCoupling_byROI.csv';
% % writecell(T_sorted, out_csv2);
% % disp(['按脑区平均后的耦合表已保存： ', out_csv2]);
% 
% %% 按被试和网络计算每个网络的均值
% % 新增：根据 YeoLabel 分组，计算每个网络的所有脑区的均值
% 
% % 预分配：保存每个被试的每个网络的均值
% network_mean = nan(n_subjects, 8);   % 8 个网络，每个被试一个均值（包括标签为 0 的 Subcortical 网络）
% 
% % 计算每个网络的平均耦合值
% for s = 1:n_subjects
%     fprintf('Processing subject %d/%d...\n', s, n_subjects);
% 
%     % 获取当前被试的 rsq_all_R（每个脑区的 R²）
%     vals = rsq_all_R(:, s);           % 当前被试的所有脑区的 R² 值
% 
%     % 遍历每个网络（按标签分组）
%     for net = 0:7   % 网络标签包括 0（Subcortical）
%         % 找到当前网络的所有脑区
%         network_idx = find(labels == net);  % 找到属于当前网络的所有脑区索引
% 
%         % 如果该网络有脑区
%         if ~isempty(network_idx)
%             % 计算该网络中所有脑区的平均耦合值
%             network_mean(s, net+1) = mean(vals(network_idx), 'omitnan');  % 计算该网络的平均值，忽略 NaN
%         end
%     end
% end
% 
% %% 保存按网络计算的均值 CSV 文件
% % 把每个被试的 SubjectID 和网络均值合并成一个单元格数组
% network_mean_with_IDs = [cellstr(subject_IDs), num2cell(network_mean)];
% 
% % 更新 CSV 写入部分，确保列数一致
% header = {'SubjectID', 'Subcortical', 'Visual', 'Somatomotor', 'Dorsal Attention', 'Ventral Attention / Salience', 'Limbic', 'Frontoparietal / Control', 'Default Mode'};
% out_cell = [header; network_mean_with_IDs];
% 
% % 保存 CSV 文件
% writecell(out_cell, 'OTuNetworkMeanCoupling.csv');
% 
% disp('文件已生成');