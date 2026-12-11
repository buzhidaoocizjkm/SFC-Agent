%% BN246 脑区通信模型完整脚本
clear; clc; close all;

%% 添加自定义函数路径
addpath(genpath('fcn'));

%% 加载 Schaefer400 坐标
filename = 'C:\Users\Suat\Desktop\newSFC\BN_Atlas_246_1mm.nii/Schaefer2018_400Parcels_7Networks_order.txt';
T = readtable(filename, 'FileType', 'text');

% 第3-5列为 X Y Z
coords = [T.Var3, T.Var4, T.Var5];   % 400x3

% 欧氏距离矩阵
d = squareform(pdist(coords));

n_regions = size(coords,1);  % 400




%% 设置文件路径
SC_dir = 'H:\EZ\all_7TNetwork\SC_Q3';   % BN246 SC 数据
FC_dir = 'H:\EZ\all_7TNetwork\FC_Q3';   % BN246 FC 数据
files_SC = dir(fullfile(SC_dir,'*.txt'));
files_FC = dir(fullfile(FC_dir,'*.txt'));
out_dir = 'H:\EZ\all_7TNetwork\FC_Q3\通信SFC_Q2';


n_subjects = length(files_SC);
% n_regions = 246;        % BN246
n_features = 34;        % 默认 local_scfc 模型特征数

N_PCS = 3;                    % 固定保留3个主成分
MIN_FEATURE_COVERAGE = 0.80; % 特征至少有80%的有效值
MIN_COMPLETE_PAIRS = 20;     % 每个脑区至少保留20个有效脑区对

% 初始化结果矩阵
rsq_all_R = zeros(n_regions,n_subjects);
subject_IDs = strings(n_subjects,1);

%% 设置 gamma 与 Markov 时间
gammavals = [0.25,0.5,1,2];
tvals = [1,2.5,5,10];

%% 主循环：遍历每个被试
for s = 1:n_subjects
    fprintf('Processing subject %d/%d...\n',s,n_subjects);
    
    %% 加载 SC 和 FC
    sc = load(fullfile(files_SC(s).folder, files_SC(s).name));
    sc = double(sc);
    
    fc = load(fullfile(files_FC(s).folder, files_FC(s).name));
    fc = double(fc);

    % 保存配对信息
    %pairing_info(s,1) = string(files_SC(s).name);
    %pairing_info(s,2) = string(files_FC(s).name);

    % 打印配对结果
    fprintf('SC file: %s   <-->   FC file: %s\n', files_SC(s).name, files_FC(s).name);

    %% SC/FC 预处理
    sc(1:n_regions+1:end) = 0;          % 对角线置0
    fc(1:n_regions+1:end) = 0;          % 对角线置0
    fc(fc<0) = 0;                        % 负功能连接置0
    sc = (sc + sc')/2;                   % 对称化
    % sc(sc<0.001) = 0;                     % 阈值 0.001

    a = sc;
    abin = +(sc>0);
    n = n_regions;

    %% predictor matrices
    % weighted
    Gwei = communicability_wei(a);
    Coswei = 1 - squareform(pdist(a,'cosine'));
    mfptwei = zscore(mean_first_passage_time(a));
    MIwei = matching_ind_und(a);
    
    PLwei = zeros(n,n,length(gammavals));
    SIwei = PLwei;
    PTwei = PLwei;
    
    for igamma = 1:length(gammavals)
        L = a.^(-gammavals(igamma));
        PLwei(:,:,igamma) = distance_wei_floyd(L);
        L(isinf(L)) = 0;
        SIwei(:,:,igamma) = search_information(L,[],false);
        PTwei(:,:,igamma) = path_transitivity(L,[]);
    end
    
    % flow graph
    FGwei = zeros(n,n,length(tvals));
    for itime = 1:length(tvals)
        FGwei(:,:,itime) = fcn_flow_graph(a,ones(n,1),tvals(itime));
    end
    
    % binary predictors
    PLbin = distance_bin(abin);
    Gbin = expm(abin);
    Cosbin = 1 - squareform(pdist(abin,'cosine'));
    SIbin = search_information(abin,'inv',false);
    PTbin = path_transitivity(abin,'inv');
    mfptbin = zscore(mean_first_passage_time(abin));
    MIbin = matching_ind_und(abin);
    
    FGbin = zeros(n,n,length(tvals));
    for itime = 1:length(tvals)
        FGbin(:,:,itime) = fcn_flow_graph(abin,ones(n,1),tvals(itime));
    end
    
    % navigation predictors
    nav_struct = navigate(a,d);
    failed = nav_struct.failed_paths;
    nav_struct.num_hops(failed==1) = inf;
    nav_struct.pl_MS(failed==1) = inf;
    
    Navnumhops = nav_struct.num_hops;
    NavplMS = nav_struct.pl_MS;
    
    %% aggregate predictors %“30+ 指标”里，断边/Inf/零方差列是 NaN 的根源；简化到 3 指标等于规避了这些风险。
    mats = cat(3,d,PLbin,PLwei,Gwei,Gbin,Coswei,Cosbin,SIbin,SIwei,PTbin,PTwei,MIwei,MIbin,Navnumhops,NavplMS,mfptwei,mfptbin,FGbin,FGwei);
    %mats = cat(3,d,Coswei,FGwei);%只用三个特征
    %mats = cat(3,d,PLwei,Gwei);
    %mats = cat(3,d,Coswei,FGwei,PLwei,Gwei,SIwei,PTwei,MIwei,Cosbin,FGbin,PLbin,Gbin,SIbin,PTbin,MIbin,mfptwei,mfptbin);
    %% 多元线性回归 + PCA
    rsq_vector = zeros(n,1);
    
    % for i = 1:n
    %     y = fc(:,i);
    %     x = mats(:,i,:);
    %     y(i) = [];
    %     x(i,:,:) = [];
    %     x = squeeze(x);
    % 
    %     valid_idx = all(isfinite(x),2) & isfinite(y);
    %     x = x(valid_idx,:);
    %     y = y(valid_idx);
    % 
    %     z-score
    %     x = (x - mean(x,1))./std(x,[],1);
    %     y = (y - mean(y))/std(y);
    % 
    %     if size(x,1)<3
    %         rsq_vector(i) = NaN;
    %         continue;
    %     end
    % 
    %     [~,score,~,~,~] = pca(x);
    %     if size(score,2)<3
    %         rsq_vector(i) = NaN;
    %         continue;
    %     end
    %     x_pca = score(:,1:3);
    %     x_pca = score(:,1:3);
    % 
    %     mdl = fitlm(x_pca,y);
    %     y_pred = predict(mdl,x_pca);
    %     rsq_vector(i) = corr(y_pred,y);
    %     rsq_vector(i) = corr(y_pred,y)^2;%用r方
    %     rsq_vector(i) = sqrt(corr(y_pred,y)^2); 
    % 
    %     rho = corr(y_pred, y, 'Type','Spearman');  % 斯皮尔曼 ρ
    %     rsq_vector(i) = rho;%负值不置零，直接用    
    % 
    %     rho = corr(y_pred, y, 'Type','Spearman');
    %     rsq_vector(i) = max(rho, 0);                % 负值置 0，不平方
    % 
    % 
    % end
    for i = 1:n

    y = fc(:,i);
    x = mats(:,i,:);

    % 删除当前脑区自身
    y(i) = [];
    x(i,:,:) = [];
    x = squeeze(x);

    n_original_features = size(x,2);

    %% 第一步：先删除FC为NaN或Inf的脑区对
    valid_y = isfinite(y);
    x = x(valid_y,:);
    y = y(valid_y);

    if length(y) < MIN_COMPLETE_PAIRS
        rsq_vector(i) = NaN;
        fprintf('ROI %d: 有效FC脑区对不足，设为NaN。\n', i);
        continue;
    end

    %% 第二步：删除大部分为NaN/Inf的通信特征
    feature_coverage = mean(isfinite(x),1);
    valid_feature = feature_coverage >= MIN_FEATURE_COVERAGE;

    x = x(:,valid_feature);

    if size(x,2) < N_PCS
        rsq_vector(i) = NaN;
        fprintf('ROI %d: 有效通信特征少于%d个，设为NaN。\n', ...
                i, N_PCS);
        continue;
    end

    %% 第三步：删除剩余包含NaN或Inf的脑区对
    valid_row = all(isfinite(x),2);
    x = x(valid_row,:);
    y = y(valid_row);

    if size(x,1) < MIN_COMPLETE_PAIRS
        rsq_vector(i) = NaN;
        fprintf('ROI %d: 完整脑区对只有%d个，设为NaN。\n', ...
                i, size(x,1));
        continue;
    end

    %% 第四步：删除零方差通信特征
    x_sd = std(x,0,1);
    variable_feature = isfinite(x_sd) & x_sd > 1e-12;

    x = x(:,variable_feature);
    x_sd = x_sd(variable_feature);

    if size(x,2) < N_PCS
        rsq_vector(i) = NaN;
        fprintf('ROI %d: 去除零方差特征后少于%d个特征，设为NaN。\n', ...
                i, N_PCS);
        continue;
    end

    %% 检查FC是否为常数
    y_sd = std(y);

    if ~isfinite(y_sd) || y_sd <= 1e-12
        rsq_vector(i) = NaN;
        fprintf('ROI %d: FC向量没有方差，设为NaN。\n', i);
        continue;
    end

    %% Z标准化
    x = (x - mean(x,1)) ./ x_sd;
    y = (y - mean(y)) ./ y_sd;

    %% PCA
    % 只请求前三个输出，不计算TSQUARED
    [~,score,latent] = pca(x, ...
        'Algorithm','svd', ...
        'Economy',true);

    % 检查PCA的有效秩
    rank_tolerance = max(size(x)) * eps(max(latent));
    effective_rank = sum(latent > rank_tolerance);

    if effective_rank < N_PCS || size(score,2) < N_PCS
        rsq_vector(i) = NaN;
        fprintf('ROI %d: PCA有效秩只有%d，设为NaN。\n', ...
                i, effective_rank);
        continue;
    end

    %% 使用前三个主成分进行回归
    x_pca = score(:,1:N_PCS);

    mdl = fitlm(x_pca,y);

    % 直接提取普通R方
    rsq_vector(i) = mdl.Rsquared.Ordinary;

    fprintf(['ROI %d: 使用%d/%d个通信特征，' ...
             '%d个脑区对，R2=%.4f。\n'], ...
             i, size(x,2), n_original_features, ...
             size(x,1), rsq_vector(i));

end
    
    rsq_all_R(:,s) = rsq_vector;
    %% === 修复：保存正确的被试 ID（去掉 .txt） ===
    [~, clean_name] = fileparts(files_SC(s).name);
    subject_IDs(s) = clean_name;
    % ==== 新增：保存单被试结果 ====
    % === 单被试结果直接保存到 out_dir ===
    if ~exist(out_dir,'dir'), mkdir(out_dir); end
    
    outfile = fullfile(out_dir, ['rsq_' clean_name '.csv']);
    writematrix(rsq_vector, outfile);

end


%% 保存 CSV
%rsq_all_with_IDs = [subject_IDs, num2cell(rsq_all_R')'];
%writematrix(rsq_all_with_IDs, 'newBN246_results_with_subjects.csv');

%% 保存 CSV（在循环外）%总的数据
% rsq_all_with_IDs = [cellstr(subject_IDs), num2cell(rsq_all_R')];
% writecell(rsq_all_with_IDs, 'AllSubjectsPca.csv');

%跨被试按脑区进行平均
%% ====== 基于 BN7network 标签导出 “每个脑区在全部被试上的均值” ======
% 前提变量：
% - data：上面从 BN7network.txt 读入的 cell（data{1}=ROI_ID, data{2}=ROI_Name, data{6}=Yeo7 标签）
% - n_regions：246
% - rsq_all_R：大小 n_regions × n_subjects 的矩阵（每 ROI × 每被试的耦合指标，例：R^2）
% - n_subjects：被试数量（例如 25）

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
% out_csv = 'SubjectMeanCouplingLocal2.csv';
% writetable(T, out_csv);
% disp(['每个脑区的跨被试均值已保存： ', out_csv]);
% 
% 
% % %{%% ====== 基于 BN7network 标签导出 ROI 级耦合（按 1→7 排序；0=Subcortical 放最后）
% % % %======%用于比较网络前后的配对t检验
% % ids_all    = data{1};        % 第1列：ROI ID（可能含 0=Unknown，那一行会被下面的 keep 过滤掉）
% % roi_names  = data{2};        % 第2列：ROI 名称
% % labels_all = data{6};        % 第6列：Yeo7 标签（0..7；0 视为 Subcortical）
% % 
% % % 只保留 1..n_regions 的 ROI，保证与 rsq_all_R 行对齐
% % keep = ids_all >= 1 & ids_all <= n_regions;
% % roi_ids   = ids_all(keep);
% % roi_names = roi_names(keep);
% % labels    = labels_all(keep);
% % 
% % [roi_ids, sortIdx] = sort(roi_ids);
% % roi_names = roi_names(sortIdx);
% % labels    = labels(sortIdx);
% % % 确保标签为整数（防小数/浮点误差）
% % labels = round(labels);
% % 
% % % 按 ROI_ID 升序与 rsq_all_R 对齐
% % [roi_ids, sortIdx] = sort(roi_ids);
% % roi_names = roi_names(sortIdx);
% % labels    = labels(sortIdx);
% % 
% % % 标签 -> 英文网络名（加入 0 = Subcortical）
% % netEN = containers.Map('KeyType','double','ValueType','char');
% % netEN(0) = 'Subcortical';
% % netEN(1) = 'Visual';
% % netEN(2) = 'Somatomotor';
% % netEN(3) = 'Dorsal Attention';
% % netEN(4) = 'Ventral Attention / Salience';
% % netEN(5) = 'Limbic';
% % netEN(6) = 'Frontoparietal / Control';
% % netEN(7) = 'Default Mode';
% % 
% % % 计算每个脑区跨被试的统计量（忽略 NaN）
% % meanR   = mean(rsq_all_R, 2, 'omitnan');         % 平均耦合（当前是平均 R²）
% % medianR = median(rsq_all_R, 2, 'omitnan');       % 中位数
% % sdR     = std(rsq_all_R, 0, 2, 'omitnan');       % 标准差
% % nValid  = sum(isfinite(rsq_all_R), 2);           % 有效被试数
% % 
% % % 预分配长表（每被试×每 ROI 一行）
% % n_rows = n_subjects * n_regions;
% % SubjectID  = cell(n_rows,1);
% % ROI_ID     = zeros(n_rows,1);
% % ROI_Name   = cell(n_rows,1);
% % YeoLabel   = zeros(n_rows,1);
% % Network_EN = cell(n_rows,1);
% % Coupling   = nan(n_rows,1);
% % 
% % k = 1;
% % for s = 1:n_subjects
% %     vals = rsq_all_R(:,s);          % 该被试的 246 ROI 耦合（此处为 R²）
% %     sid  = char(subject_IDs(s));
% %     for i = 1:n_regions
% %         lab = labels(i);
% %         % 非 0..7 的异常标签也并入 0（Subcortical）
% %         if ~isKey(netEN, lab)
% %             lab = 0;
% %         end
% %         SubjectID{k}  = sid;
% %         ROI_ID(k)     = roi_ids(i);
% %         ROI_Name{k}   = roi_names{i};
% %         YeoLabel(k)   = lab;
% %         Network_EN{k} = netEN(lab);
% %         Coupling(k)   = vals(i);
% %         k = k + 1;
% %     end
% % end
% % 
% % % 自定义排序键：1..7 在前、0（Subcortical）放最后
% % label_for_sort = YeoLabel;
% % label_for_sort(YeoLabel==0) = 8;  % 让 0 排到 7 之后
% % [~, ord] = sortrows([label_for_sort, ROI_ID],[1 2]);
% % 
% % SubjectID  = SubjectID(ord);
% % ROI_ID     = ROI_ID(ord);
% % ROI_Name   = ROI_Name(ord);
% % YeoLabel   = YeoLabel(ord);        % CSV 中仍保留真实标签（0 表示 Subcortical）
% % Network_EN = Network_EN(ord);
% % Coupling   = Coupling(ord);
% 
% % 写出 CSV
% % out_csv = '7FC2BN246_ROI_byNetwork_coupling_sorted.csv';
% % header  = {'SubjectID','ROI_ID','ROI_Name','YeoLabel','Network_EN','Coupling'};
% % out_cell = [header; [SubjectID, num2cell(ROI_ID), ROI_Name, num2cell(YeoLabel), Network_EN, num2cell(Coupling)]];
% % writecell(out_cell, out_csv);
% % 
% % %disp(['按标签排序(1→7; 0=Subcortical 最后) 的 ROI 耦合结果已保存： ', out_csv]);%}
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
% writecell(out_cell, 'NetworkMeanCouplingLocal2.csv');
% 
% disp('文件已生成');

