"""Small references/column catalog for routing, never raw participant scores."""


def statistics_context(ctx, run_id, metadata_id):
    context = {"models": [], "networks": [], "metadata_columns": []}
    if run_id:
        from services.analysis import get_run

        job = get_run(ctx, run_id)
        if job.get("plan_id"):
            plan = ctx.object("plan", job["plan_id"])
            dataset = ctx.object("dataset", plan["dataset_id"])
            context.update(
                models=plan.get("models", ["statistical"]),
                networks=list(
                    dict.fromkeys(
                        n["network_id"] for n in dataset["atlas"] if n.get("network_id")
                    )
                ),
            )
    if metadata_id:
        context["metadata_columns"] = ctx.object("participant_metadata", metadata_id)[
            "columns"
        ]
    return context
