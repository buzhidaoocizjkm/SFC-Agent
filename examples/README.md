# v0.3样例说明

- user_cohort/subject_ids.txt：用户上传的完整228人清单，内容原样保留；这里不包含其余227人的矩阵。
- real_pair：用户真实单对400节点矩阵。单对验收清单只含sub-a005，不是完整队列。先读READ_FIRST.md；新版SC均值对称化后全脑约0.10103284245。
- folder_demo：合成四节点，仅用于工程自检。SC原本对称，所以对称化不改变结果；全脑仍为-0.25，不能当成真实被试结果。
- 原CSV演示文件保留用于兼容。user_cohort_subject_ids_228.txt是旧版的清单副本，现请使用user_cohort/subject_ids.txt。

你上传自己的subject_ids.txt时，系统保留每行编号或文件名，不自动生成演示被试、不改前缀和大小写、不把文件名加两次扩展名。
