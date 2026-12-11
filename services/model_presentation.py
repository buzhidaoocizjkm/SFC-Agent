"""Model-specific human labels; no mixed-metric summaries."""

from schemas.model_parameters import ModelParameters

MODEL_LABELS = {
    "statistical": "统计模型 · Spearman",
    "communication": "通信模型 · PCA回归",
    "graph_harmonic": "图谐波模型",
    "multilayer": "多层脑网络模型",
    "biophysical": "生物物理 · FastDMF",
}
METRIC_HELP = {
    "statistical": "有符号Spearman ρ，范围−1～1",
    "communication": "默认34类通信特征的PCA样本内回归R²，范围0～1",
    "graph_harmonic": "低频图谐波回归，默认√R²，范围0～1",
    "multilayer": "SC/FC两层邻域重叠，范围0～1",
    "biophysical": "SSIM拟合损失及最优G，不计算三级SFC",
}
LABELS = {
    "sc_threshold": ("SC阈值", "低于阈值的边置零，可能产生孤立节点。"),
    "sc_normalization": (
        "SC归一化",
        "none原尺度；max除以最大边权。生物物理模型的尺度会影响G。",
    ),
    "n_pcs": ("PCA成分数", "更多成分增加拟合自由度；这是样本内拟合。"),
    "min_feature_coverage": ("特征最低完整比例", "缺失过多的通信特征会被排除。"),
    "min_complete_pairs": ("最少完整连接数", "每节点低于门槛则记缺失。"),
    "gammas": ("路径gamma", "决定边权转换为路径长度的尺度。"),
    "markov_times": ("Markov时间", "流图的扩散时间尺度。"),
    "low_mode_end": ("低频截止KL", "使用第2～KL个特征模态，须保留回归自由度。"),
    "metric": ("输出指标", "low_sqrt_r2为原脚本√R²；low_r2为R²。"),
    "fc_threshold": ("FC二值阈值", "仅大于此值的非负FC边进入邻域。"),
    "isolated_node_policy": ("孤立节点", "缺失，不填零。"),
    "tr": ("真实TR（秒）", "必须来自采集信息；不能从FC矩阵推测。"),
    "nb_steps": ("仿真步数", "每步1毫秒，决定总时长和计算成本。"),
    "batch_size": ("计算批大小", "须整除步数。"),
    "seed": ("随机种子", "同平台同构建可重复。"),
    "g_min": ("G下界", "限定全局耦合搜索范围。"),
    "g_max": ("G上界", "限定全局耦合搜索范围。"),
    "evaluations": ("G候选次数", "次数乘重复数是仿真次数上限。"),
    "replicates": ("每G重复次数", "用独立种子估计平均损失。"),
    "search": ("搜索方法", "bayesian_ei为Python GP期望改进；grid为网格。"),
    "filter_low": ("滤波下界Hz", "应用于仿真BOLD。"),
    "filter_high": ("滤波上界Hz", "必须低于Nyquist频率。"),
    "discard_frames": ("两端裁剪帧数", "去除滤波边界与过渡段，非秒数。"),
    "ssim_window": ("SSIM窗口", "奇数且不大于节点数。"),
    "ssim_sigma": ("SSIM高斯sigma", "确定窗口权重。"),
    "trial_timeout_seconds": (
        "单次仿真超时秒",
        "到时终止子进程并记录失败，其他候选可继续。",
    ),
}


def model_parameter_rows(models, settings):
    values = ModelParameters.model_validate(settings).model_dump()
    rows = []
    for model in models:
        if model == "statistical":
            continue
        for key, v in values[model].items():
            name, help_ = LABELS[key]
            rows.append(
                {
                    "模型": MODEL_LABELS[model],
                    "参数": name,
                    "选择": "待填写" if v is None else str(v),
                    "影响": help_,
                }
            )
    return rows
