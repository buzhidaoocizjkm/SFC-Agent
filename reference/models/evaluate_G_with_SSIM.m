function loss = evaluate_G_with_SSIM(G, SC, FC_emp_norm)
    %fprintf('▶ 评估 G = %.4f\n', G);
    try
        % === 随机初始条件（加入随机种子或随机扰动）===
        %rng('shuffle');  % 每次随机种子不同 → 随机初始条件

        % === 设置模拟参数 ===
        params = DefaultParams('C', SC, 'G', G, 'TR', 3);
        nb_steps = 820000;  % 可根据TR调整时间长度
        BOLD = DMF(params, nb_steps);
        
        if any(isnan(BOLD(:))) || all(BOLD(:)==0)
            error('BOLD输出无效');
        end

        % === BOLD带通滤波 (0.01-0.1 Hz) ===
        %[B, A] = butter(2, [0.01, 0.1]*2*params.TR);
        %BOLD = filter(B, A, BOLD')';
        %trans = 5;
        %BOLD = BOLD(:, 1+trans:end-trans);
         % === 滤波与裁剪 ===
        nyquist = 1 / (2 * params.TR);
        Wn = [0.01, 0.1] / nyquist;
        [B, A] = butter(2, Wn);
        BOLD = filter(B, A, BOLD')';
        BOLD = BOLD(:, 6:end-5);  % 剪掉头尾

        disp(['BOLD信号维度：', num2str(size(BOLD, 2)), '个脑区']);

        % === 构建功能连接矩阵 ===
        FC_sim = corr(BOLD');
        FC_sim = (FC_sim + FC_sim') / 2;  % 确保对称

         % 归一化 FC_sim
        range_val = max(FC_sim(:)) - min(FC_sim(:));
        if range_val == 0
            error('FC_sim 是常数矩阵');
        end
        FC_sim_norm = (FC_sim - min(FC_sim(:))) / range_val;

        % === 计算结构相似性 SSIM ===
        ssim_val = ssim(FC_sim_norm, FC_emp_norm);
        loss = 1 - ssim_val;  % 最小化 (1 - SSIM)

    catch
        warning('G=%.4f 处计算失败，返回高loss', G);
        loss = 10;
    end
end
