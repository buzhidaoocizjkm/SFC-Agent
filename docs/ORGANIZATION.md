# 本次目录整理说明

## 原则

以本次上传压缩包为唯一依据。没有将上一轮工作副本覆盖进来，没有修补或替换功能代码，没有删除旧页面或演示代码。

## 实际改动

| 项目 | 处理 |
|---|---|
| 原始文件 | 42,364 个文件，1,443,004,287 字节 |
| 可再生成字节码缓存 | 删除 16,419 个 .pyc，共 248,073,150 字节（约 236.58 MiB） |
| 归档文档 | 32 个根目录历史设计、升级、发布清单和原 README |
| 其余原文件 | 全部保留原相对路径和原内容 |
| 业务代码 | Python、C++、MATLAB 均未改动 |
| 运行数据与密钥 | 全部保留，未执行清库、历史任务清理或物理删除 |
| 两套 Windows 环境 | 都保留，仅删除有现存源码对应的 .pyc |
| 原生构建与第三方依赖 | 保留上传工程原始文件，不重新编译 DLL |
| README 与总说明 | 新增，自有目录逐层说明；已有 README 原文保留 |

没有删除源文件缺失的字节码；没有把 .dist-info、DLL、索引、检查点或用户结果当缓存。空的 Python 缓存目录不进入整理包。

## 路径归档规则

| 原根目录条目 | 归档位置 |
|---|---|
| DESIGN_v*.md | docs/archive/design/ |
| UPGRADE_v*.md | docs/archive/upgrades/ |
| RELEASE_MANIFEST_v*.json | docs/archive/releases/ |
| PACKAGE_MANIFEST.json | docs/archive/releases/PACKAGE_MANIFEST_before_organization.json |
| ARCHITECTURE.md、DEVELOPMENT_UPDATE.md | docs/archive/general/ |
| README.md | docs/archive/general/README_before_organization.md；根目录新增当前导航 |

运行时代码、提示词、配置、CI、examples 和 evals 保留路径。后两者仍被部分测试和基线比较引用。本次没有为了外观看起来简短而移动包目录或重写导入。

## 为什么有些看起来旧的文件还在

三个旧 UI 页面依用户“不改变代码”的要求保留并标注。services/previous_builtin_sources.json 用于内置来源迁移，不能视为旧报告删除。native/build 是当前平台库和指纹，不能当编译缓存删除。licenses 是许可文件，不应删去。

项目和文档删除目前为软删除；本次不修改其恢复语义。上传中两套环境是否可进一步合并，需要依据你本机当前解释器和实际依赖另作检查，本轮不猜测删除。

## README 覆盖边界

自有目录及数据/依赖入口都有说明。`.venv*/Lib/site-packages`、FastDMF/Eigen 的第三方内部目录、`.data` 中按项目或对象生成的深层目录保持原内容。这样可避免在成千上万的安装文件/矩阵产物间加入重复文档。所有自有代码和参考源码的具体职责见 CODE_INDEX。

## 如何应用

1. 停止原 API、Worker 和 Streamlit。
2. 备份原工程，尤其是 .data、.local_keys.json 和 native/build。
3. 为真正完成文档归档，建议先把原工程文件夹整体改名备份，再将整理包中的 SFC_Agent_Project 放回原路径。单纯覆盖会留下已归档的旧文件和缓存副本。
4. 保持原路径和原解释器，使用原命令启动。不要运行初始化覆盖账号。
5. 先确认项目列表、历史结果、知识库和模型配置，再继续工作。

本次没有做 Windows 运行环境搬家。原虚拟环境可能含绝对路径，因此恢复到原路径比另选新位置更稳妥。项目功能没有要求你为此次整理重装环境。
