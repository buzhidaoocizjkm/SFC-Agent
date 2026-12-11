def seed_knowledge(ctx, store):
    sources = [
        (
            "统计SFC与项目默认",
            "本项目统计模型按原statistical.py进行SC=(SC+SC.T)/2均值对称化、去对角线、负FC置零。原脚本未归一化，SC阈值执行行已被注释。采用有符号Spearman，不能清除负SFC。节点原生值按网络归属和全脑有效节点取算术均值，忽略已解释的NaN，并输出有效数和覆盖率。新版适配器statistical-0.2.0，旧任务不会自动重算。",
            "project-confirmed-policy:2026-12-08",
        ),
        (
            "图谐波实际输出",
            "上传的MyTuxieboCodeNew.m在第124行使用sqrt(rsq_low)，第137行保存rsq1。因此主输出是低频√R²，不是R²，也不是低频/高频比值。Python适配器已实现原脚本低频拟合；默认第2到14模态，切割简并特征空间时阻断，不能声称已逐位匹配MATLAB。",
            "uploaded:MyTuxieboCodeNew.m:124,137",
        ),
        (
            "矩阵NaN和Inf排查",
            "原始SC或FC出现NaN/Inf时报告数量和具体位置并阻断计算。整行NaN可能与ROI时序缺失或无方差有关，但只有矩阵不能确诊上游成因；应回查时序方差、有效帧数和ROI覆盖。禁止自动填零。",
            "reviewed-qc-policy:0.4",
        ),
        (
            "通信模型实现",
            "通信模型整合34个特征，经标准化、PCA前三个主成分和OLS回归，保存样本内Ordinary R²。真实毫米XYZ必须与矩阵顺序一致；可在通信模型坐标中关联已逐个核对名称的官方Schaefer400 MNI/RAS 1mm或2mm质心，也可上传自定义XYZ。order.txt第3至5列是RGB颜色，不能计算脑区空间距离。原脚本曾将这三列作为坐标，修正来源后需新建方案重算，不自动覆盖旧结果。",
            "uploaded:CommunicationModel.m:124,250-271",
        ),
    ]
    sources.extend(
        [
            (
                "多层脑网络模型",
                "以正SC和阈值后的非负FC构建两层二值邻域，节点值为共同邻居数除以两层度数乘积的平方根。孤立节点缺失，三级取有效节点均值。",
                "implementation:computation/multilayer.py:1.0.0",
            ),
            (
                "FastDMF生物物理拟合",
                "Python调用用户原FastDMF C++核心，固定生理参数，真实TR必填。Python GP期望改进搜索G；Gaussian population valid-window SSIM损失，并非MATLAB bayesopt逐位复刻。经验Fisher z先tanh回r，再与仿真FC统一去对角线、去负值及独立minmax。输出G/loss/trial/BOLD/FC，不输出三级SFC。",
                "implementation:computation/biophysical.py:1.0.0",
            ),
        ]
    )
    for title, text, locator in sources:
        store.add_source(ctx, title, text, locator)


def upgrade_builtin_knowledge(db):
    """Update only known byte-identical historical built-ins; retain old versions and stale Wiki.

    Runs as a recorded deployment migration, never impersonates a human reviewer.
    User-created or edited sources and their IDs are preserved.
    """
    import json
    from pathlib import Path
    from storage.database import digest
    from services.security import Context

    old = json.loads(
        Path(__file__)
        .with_name("previous_builtin_sources.json")
        .read_text(encoding="utf-8")
    )
    known = {digest(row): row[0] for row in old}
    current = {}

    class Collector:
        def add_source(self, ctx, title, text, locator):
            current[title] = dict(
                title=title,
                text=text,
                locator=locator,
                hash=digest([title, text, locator]),
            )

    seed_knowledge(None, Collector())
    with db.connect() as c:
        pids = [r[0] for r in c.execute("SELECT id FROM objects WHERE kind='project'")]
    for pid in pids:
        ctx = Context(db, "system:knowledge-migration", pid)
        for source in db.list("source", pid):
            if source["hash"] not in known:
                continue
            new = current.get(known[source["hash"]])
            if not new or new["hash"] == source["hash"]:
                continue
            db.put(
                "source_version", pid, source, digest([source["id"], source["hash"]])
            )
            value = dict(source, **new)
            db.put("source", pid, value, source["id"])
            db.put("source_version", pid, value, digest([source["id"], new["hash"]]))
            for wiki in db.list("wiki", pid):
                if source["id"] in wiki["evidence"]:
                    wiki["status"] = "stale"
                    db.put("wiki", pid, wiki, wiki["id"])
            db.event(
                ctx,
                "knowledge.migration",
                "finished",
                {
                    "source_id": source["id"],
                    "old_hash": source["hash"],
                    "new_hash": new["hash"],
                },
            )

        prior_titles = {r[0] for r in old}
        present = {r["title"] for r in db.list("source", pid)}
        for title, value in current.items():
            if title in prior_titles or title in present:
                continue
            value = db.put("source", pid, value, digest(["builtin-v06", pid, title]))
            db.put("source_version", pid, value, digest([value["id"], value["hash"]]))
