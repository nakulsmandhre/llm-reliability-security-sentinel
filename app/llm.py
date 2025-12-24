from __future__ import annotations

from dataclasses import dataclass

import anyio
import google.genai as genai
from google.genai import errors as genai_errors

from app.settings import Settings
from app.utils import async_retry


PRICING_USD_PER_1K_TOKENS: dict[str, dict[str, float]] = {
    # Approximate demo values (not official); used only for challenge visualization.
    "gemini-1.5-flash": {"input": 0.00035, "output": 0.00105},
    "gemini-1.5-flash-001": {"input": 0.00035, "output": 0.00105},
    "gemini-1.5-flash-002": {"input": 0.00035, "output": 0.00105},
    "gemini-1.5-pro": {"input": 0.0035, "output": 0.0105},
    "gemini-1.5-pro-001": {"input": 0.0035, "output": 0.0105},
}


def estimate_tokens(text: str) -> int:
    return max(1, int(len(text or "") / 4))


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    pricing = PRICING_USD_PER_1K_TOKENS.get(model, PRICING_USD_PER_1K_TOKENS["gemini-1.5-flash"])
    return (prompt_tokens / 1000.0) * pricing["input"] + (completion_tokens / 1000.0) * pricing["output"]


@dataclass(frozen=True)
class GeminiResult:
    text: str
    model: str
    location: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float


class GeminiClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._clients: dict[str, genai.Client] = {}
        self._clients[self.settings.GCP_REGION] = genai.Client(
            vertexai=True,
            project=(settings.GCP_PROJECT_ID or None),
            location=(settings.GCP_REGION or None),
        )

    def _client_for(self, location: str) -> genai.Client:
        if location in self._clients:
            return self._clients[location]
        client = genai.Client(vertexai=True, project=(self.settings.GCP_PROJECT_ID or None), location=location)
        self._clients[location] = client
        return client

    async def simulate_error(self, *, tags: dict[str, str] | None = None) -> None:
        """
        Create a deterministic LLM Observability error trace without calling the provider.
        Used to make the `ml_obs.trace.error` monitor demoable.
        """
        try:
            from ddtrace.llmobs import LLMObs  # type: ignore
        except Exception:
            raise RuntimeError("simulated llm error")

        if getattr(LLMObs, "enabled", False):
            with LLMObs.llm(
                model_name=self.settings.VERTEX_MODEL,
                model_provider="google-vertexai",
                name="llm.generate",
                ml_app=self.settings.DD_LLMOBS_ML_APP,
            ) as span:
                try:
                    LLMObs.annotate(  # type: ignore[attr-defined]
                        span=span,
                        input_data={"prompt": "<simulated error>"},
                        output_data={"text": ""},
                        metadata={"provider": "google-vertexai", "model": self.settings.VERTEX_MODEL},
                        metrics={"prompt_tokens": 1, "completion_tokens": 0, "total_tokens": 1, "estimated_cost_usd": 0.0},
                        tags=tags or {},
                    )
                except Exception:
                    pass
                raise RuntimeError("simulated llm error")

        raise RuntimeError("simulated llm error")

    async def generate(
        self,
        *,
        prompt: str,
        max_output_tokens: int,
        tags: dict[str, str] | None = None,
        artificial_delay_s: float = 0.0,
    ) -> GeminiResult:
        candidate_models = [
            self.settings.VERTEX_MODEL,
            # Common publisher model versioned aliases (some projects require explicit versions).
            "gemini-1.5-flash-002",
            "gemini-1.5-flash-001",
            "gemini-1.5-pro-001",
            "gemini-2.0-flash",
            "gemini-2.0-flash-001",
        ]
        candidate_locations = [
            self.settings.GCP_REGION,
            "global",
            "us-east4",
            "us-west1",
            "europe-west4",
        ]

        def _is_not_found(err: Exception) -> bool:
            if not isinstance(err, genai_errors.ClientError):
                return False
            status_code = getattr(err, "status_code", None)
            msg = str(err)
            if status_code == 404:
                return True
            # Some environments don't populate status_code; fall back to message.
            return "NOT_FOUND" in msg or "not found" in msg.lower() or "Publisher Model" in msg

        def _sync_call() -> tuple[str, str]:
            last_exc: Exception | None = None
            for location in candidate_locations:
                client = self._client_for(location)
                for model in candidate_models:
                    try:
                        resp = client.models.generate_content(
                            model=model,
                            contents=prompt,
                            config={"max_output_tokens": int(max_output_tokens)},
                        )
                        if hasattr(resp, "text") and getattr(resp, "text"):
                            return str(getattr(resp, "text")), f"{model}@{location}"
                        return str(resp), f"{model}@{location}"
                    except Exception as e:
                        last_exc = e
                        # Retry with alternate model/location only for explicit "model not found / no access".
                        if _is_not_found(e):
                            continue
                        raise
            assert last_exc is not None
            raise last_exc

        async def _attempt() -> str:
            with anyio.fail_after(self.settings.REQUEST_TIMEOUT_S):
                text, chosen_model = await anyio.to_thread.run_sync(_sync_call)
                # Stash chosen model on the instance for downstream cost estimation.
                self._last_model = chosen_model  # type: ignore[attr-defined]
                return text

        pt = estimate_tokens(prompt)
        text: str
        chosen: str
        model_name: str
        location: str

        # Best-effort LLM Observability span that wraps the actual model call so ml_obs.trace.duration is meaningful.
        try:
            from ddtrace.llmobs import LLMObs  # type: ignore

            if getattr(LLMObs, "enabled", False):
                with LLMObs.llm(
                    model_name=self.settings.VERTEX_MODEL,
                    model_provider="google-vertexai",
                    name="llm.generate",
                    ml_app=self.settings.DD_LLMOBS_ML_APP,
                ) as span:
                    if artificial_delay_s and artificial_delay_s > 0:
                        await anyio.sleep(artificial_delay_s)
                    text = await async_retry(_attempt, attempts=3)
                    chosen = getattr(self, "_last_model", f"{self.settings.VERTEX_MODEL}@{self.settings.GCP_REGION}")
                    model_name, location = (chosen.split("@", 1) + [self.settings.GCP_REGION])[:2]
                    ct = estimate_tokens(text)
                    total = pt + ct
                    cost = estimate_cost_usd(model_name, pt, ct)
                    LLMObs.annotate(
                        span=span,
                        input_data={"prompt": prompt},
                        output_data={"text": text},
                        metadata={
                            "provider": "google-vertexai",
                            "model": model_name,
                            "location": location,
                            "prompt_chars": len(prompt),
                            "response_chars": len(text),
                        },
                        metrics={
                            "prompt_tokens": pt,
                            "completion_tokens": ct,
                            "total_tokens": total,
                            "estimated_cost": cost,
                            "estimated_cost_usd": cost,
                        },
                        tags=tags or {},
                    )
                    return GeminiResult(
                        text=text,
                        model=model_name,
                        location=location,
                        prompt_tokens=pt,
                        completion_tokens=ct,
                        total_tokens=total,
                        estimated_cost_usd=cost,
                    )
        except Exception:
            pass

        if artificial_delay_s and artificial_delay_s > 0:
            await anyio.sleep(artificial_delay_s)
        text = await async_retry(_attempt, attempts=3)
        chosen = getattr(self, "_last_model", f"{self.settings.VERTEX_MODEL}@{self.settings.GCP_REGION}")
        model_name, location = (chosen.split("@", 1) + [self.settings.GCP_REGION])[:2]
        ct = estimate_tokens(text)
        total = pt + ct
        cost = estimate_cost_usd(model_name, pt, ct)

        return GeminiResult(
            text=text,
            model=model_name,
            location=location,
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=total,
            estimated_cost_usd=cost,
        )
