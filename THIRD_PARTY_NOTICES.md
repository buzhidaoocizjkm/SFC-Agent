# 来源与第三方说明

本包针对用户已有研究代码做适配，并未将第三方工作重新宣称为原创。公开发布前应保留来源、代码中的作者与许可证，并核对研究数据和用户源码的公开授权。

- 原FastDMF：Pedro Mediano，Copyright 2021，BSD-3-Clause。原DMF.hpp未修改；许可证native/vendor/fastdmf/LICENSE。C ABI桥接是本项目新增。
- Eigen：原FastDMF随附头文件保留原版权。默认MPL-2.0说明及全文native/vendor/fastdmf/Eigen/COPYING.MPL2；个别文件以其头部许可证为准。
- bctpy 0.6.1：GPLv3+及其附带说明见licenses/bctpy_LICENSE.txt；最短路径与回溯由该依赖提供。不能把包含该依赖的公开项目随意标为不受其许可约束的闭源代码。
- 用户提供的通信/图谐波/多层/MATLAB FastDMF优化脚本：reference/models保留原文件；本次移植差异见DESIGN_v0_6.md。没有替这些用户源码虚构统一MIT许可证。
- FastAPI、LangGraph、LangChain、Streamlit、NumPy、SciPy、pypdf等依赖由requirements锁定，适用各自包的许可证。
- examples/real_pair含用户先前提供的单对400节点矩阵，供其本机复现；对外开源或写求职演示时，优先改用examples/five_model_demo合成数据，不应把研究数据随代码自动公开。


## CBIG official Schaefer centroids

v0.8 bundles the original 400-parcel / 7-network FSLMNI152 1mm and 2mm RAS centroid CSVs from ThomasYeoLab/CBIG release v0.33.1-Schaefer2018_add_centroids. Copyright (c) 2016 Computational Brain Imaging Group (CBIG), MIT license; license text is in licenses/CBIG_LICENSE.md. Source URLs, release and SHA-256 are in assets/atlases/schaefer400/manifest.json. The original CSVs are unmodified. Their inclusion is not an endorsement of this application by the atlas authors.


## PDF parser fallback (v0.8.1)

pypdfium2 5.13.0 is installed through pip for isolated PDF text extraction. Project: https://github.com/pypdfium2-team/pypdfium2 . pypdfium2 is Apache-2.0 / BSD-3-Clause; its wheels contain PDFium and applicable dependency notices. This application archive does not redistribute the PDFium binary; retain the notices shipped by the pip package when redistributing that package.
