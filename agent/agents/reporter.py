from langchain_core.messages import SystemMessage


class ReporterAgent:
    """Own report prompt/context; no permission to submit or approve."""

    def translate_chunk(self, ctx, text, locator):
        import json, re
        from pathlib import Path
        from langchain_core.messages import HumanMessage
        from model.factory import ChatModelFactory
        from model.diagnostics import final_text, model_failure
        from services.security import DomainError

        prompt = (
            Path(__file__).resolve().parents[2] / "prompts/document_translation.txt"
        ).read_text(encoding="utf-8")
        model = None
        try:
            model = ChatModelFactory().generator(ctx)
            if model is None:
                raise DomainError(
                    "TRANSLATION_MODEL_REQUIRED", "请先在设置中启用模型连接。"
                )
            reply = self.interpret(
                model,
                ctx,
                [
                    HumanMessage(
                        content=json.dumps(
                            {"original_text": text, "original_locator": locator},
                            ensure_ascii=False,
                        )
                    )
                ],
                prompt,
                "document_translation",
            )
            if reply.response_metadata.get("finish_reason") in [
                "length",
                "content_filter",
            ]:
                raise DomainError(
                    "TRANSLATION_INCOMPLETE",
                    "译文未完整返回，请提高最大输出Token后重试。",
                )
            value = final_text(reply)
            if not re.search(r"[\u4e00-\u9fff]", value):
                raise DomainError(
                    "TRANSLATION_NOT_CHINESE", "模型未返回中文译文，请检查模型后重试。"
                )
            return value
        except Exception as exc:
            if isinstance(exc, DomainError):
                raise
            failure = model_failure(exc, "document_translation")
            raise DomainError(failure["code"], failure["message"], 503) from exc
        finally:
            client = getattr(model, "http_client", None)
            if client is not None and hasattr(client, "close"):
                client.close()

    def interpret(self, model, ctx, messages, prompt, phase="result_interpreter"):
        from agent.react_agent import ModelAudit

        span = ctx.db.event(
            ctx, "agent.reporter", "started", {"context": "registered_result_facts"}
        )
        try:
            result = model.invoke(
                [SystemMessage(content=prompt)] + messages,
                {"callbacks": [ModelAudit(ctx, prompt, phase)]},
            )
            ctx.db.event(
                ctx, "agent.reporter", "finished", {"status": "model_returned"}, span
            )
            return result
        except Exception:
            ctx.db.event(
                ctx,
                "agent.reporter",
                "failed",
                {"status": "report_not_completed"},
                span,
            )
            raise

    def explain_statistics(self, ctx, report, query):
        import json, re, math
        from pathlib import Path
        from langchain_core.messages import HumanMessage
        from model.factory import ChatModelFactory
        from model.diagnostics import final_text, model_failure, IncompleteModelAnswer
        from services.security import DomainError

        if not ctx.object("project", ctx.project_id).get("allow_external_llm"):
            return None, "offline"
        model = None
        try:
            model = ChatModelFactory().generator(ctx)
            if model is None:
                return None, "offline"
            prompt = (
                Path(__file__).resolve().parents[2] / "prompts/statistics_report.txt"
            ).read_text(encoding="utf-8")
            evidence = {
                k: report[k]
                for k in ["protocol", "completed_tests", "total_tests", "warnings"]
            }
            evidence["rows"] = [
                {k: v for k, v in r.items() if k != "used_subject_ids"}
                for r in report["rows"][:8]
            ]
            reply = self.interpret(
                model,
                ctx,
                [
                    HumanMessage(
                        content=json.dumps(
                            {"question": query, "statistics_report": evidence},
                            ensure_ascii=False,
                        )
                    )
                ],
                prompt,
                "statistics_interpreter",
            )
            text = final_text(reply)
            if not re.search(
                r"样本|相关|差异|均值|标准差|显著|校正|检验|描述|耦合|统计|p值|q值|Spearman|Pearson",
                text,
                re.I,
            ):
                raise IncompleteModelAnswer("statistics_answer_without_interpretation")
            if re.search("确诊|证明因果|患有|更健康|有抑郁症", text):
                raise IncompleteModelAnswer("unsupported_inference")

            def numbers(value):
                if isinstance(value, dict):
                    return [n for v in value.values() for n in numbers(v)]
                if isinstance(value, list):
                    return [n for v in value for n in numbers(v)]
                return (
                    [value]
                    if isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                    else []
                )

            known = numbers(evidence)
            for match in re.finditer(r"[-+]?\d*\.\d+(?:[eE][-+]?\d+)?", text):
                n = float(match.group())
                digits = len(match.group().split(".")[1].split("e")[0].split("E")[0])
                tolerance = 0.51 * 10 ** (-digits)
                if "e" in match.group().lower():
                    tolerance = max(abs(n) * 0.01, 1e-12)
                if not any(abs(n - k) <= tolerance for k in known):
                    raise IncompleteModelAnswer("ungrounded_statistics")
            return text, "configured_model"
        except Exception as exc:
            if isinstance(exc, DomainError) and exc.status in [401, 403]:
                raise
            ctx.db.event(
                ctx,
                "statistics.explanation",
                "degraded",
                model_failure(exc, "statistics_interpreter"),
            )
            return "模型解读暂未完成；上方数值为统计工具实际输出。", "degraded"
        finally:
            client = getattr(model, "http_client", None)
            if client is not None and hasattr(client, "close"):
                client.close()
