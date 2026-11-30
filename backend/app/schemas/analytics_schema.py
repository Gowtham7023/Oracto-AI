from pydantic import BaseModel


class StatsResponse(BaseModel):
    total_requests: int

    total_actual_cost: float
    total_estimated_cost: float
    total_baseline_cost: float

    money_saved: float
    savings_percentage: float

    average_latency_ms: float

    average_quality_score: float | None
    escalation_rate: float

    simple_requests: int
    moderate_requests: int
    complex_requests: int

    ollama_requests: int
    gemini_requests: int
    claude_requests: int
    cloudflare_requests: int = 0  # Requests answered by Cloudflare GLM

    # Transparency: how many records have NULL actual_cost (unverified pricing)
    unknown_cost_requests: int = 0
    has_unknown_costs: bool = False

    average_bleu_score: float | None = None
    average_perplexity_score: float | None = None
    average_hallucination_rate: float | None = None
    average_rouge_score: float | None = None