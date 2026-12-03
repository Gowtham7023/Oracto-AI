"""
Oracto Local Scorer Model Perplexity Service.

Computes genuine causal language model perplexity using a separate local
evaluation model (Hugging Face Transformers + PyTorch, default: distilgpt2).

Important Architecture:
- This local model is strictly an evaluation/scoring model.
- It does NOT replace or interfere with the LLM router or provider generation.
- It provides independent, standardized perplexity evaluation across all providers
  (Ollama, Gemini, Claude).
- Measured evaluation time is tracked separately and NEVER added to provider inference time.

Limitations:
- Clearly labeled as Scorer Model Perplexity, not native provider log-probabilities.
- DistilGPT-2 uses its own BPE vocabulary (50,257 tokens). Scores reflect predictability
  under this specific causal language model and must not be conflated with scores
  from different models or tokenizers.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
import math
import os
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class PerplexityResult:
    score: float | None
    status: str  # "evaluated", "not_available", "skipped", "insufficient_tokens", "error"
    model: str
    evaluation_time_ms: float | None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "status": self.status,
            "model": self.model,
            "evaluation_time_ms": self.evaluation_time_ms,
            "error": self.error,
        }


class PerplexityService:
    DEFAULT_MODEL = "distilgpt2"
    DEFAULT_STRIDE = 512

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        self.model_name = model_name
        self._tokenizer = None
        self._model = None
        self._device = None
        self._device_name: str = "cpu"
        self._load_lock = threading.Lock()
        self._load_failed = False
        self._load_error: str | None = None

    @property
    def device_type(self) -> str:
        return self._device_name

    def is_loaded(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    def load_model(self) -> bool:
        """
        Loads the tokenizer and causal language model into memory.
        Thread-safe; executes load only once unless previously failed.
        """
        if self.is_loaded():
            return True

        if os.getenv("ENABLE_LOCAL_PERPLEXITY", "true").strip().lower() == "false":
            self._load_failed = True
            self._load_error = "Local perplexity scorer disabled via ENABLE_LOCAL_PERPLEXITY=false."
            return False

        if self._load_failed:
            return False

        with self._load_lock:
            if self.is_loaded():
                return True

            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer

                device_str = "cuda" if torch.cuda.is_available() else "cpu"
                self._device = torch.device(device_str)
                self._device_name = "gpu" if device_str == "cuda" else "cpu"

                logger.info(
                    "Loading perplexity scoring model '%s' on %s...",
                    self.model_name,
                    self._device_name.upper(),
                )

                t0 = time.perf_counter()
                tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                model = AutoModelForCausalLM.from_pretrained(self.model_name)
                model.to(self._device)
                model.eval()

                self._tokenizer = tokenizer
                self._model = model
                load_time = round((time.perf_counter() - t0) * 1000, 2)
                logger.info(
                    "Perplexity scoring model '%s' loaded successfully in %s ms (%s)",
                    self.model_name,
                    load_time,
                    self._device_name.upper(),
                )
                return True

            except Exception as exc:
                self._load_failed = True
                self._load_error = str(exc)
                logger.error(
                    "Failed to load perplexity scoring model '%s': %s",
                    self.model_name,
                    exc,
                )
                return False

    def compute_perplexity(
        self,
        text: str | None,
        max_length: int | None = None,
        stride: int | None = None,
    ) -> PerplexityResult:
        """
        Compute genuine perplexity for the given text using the local causal LM.

        Formula:
            PPL = exp( 1/N * sum( NLL_i ) )
        where N is the number of predicted tokens and NLL_i is the negative
        log-likelihood under the causal language model.

        Handles long text exceeding model context window using a strided sliding
        window with token masking (loss computed only on non-overlapping target tokens).
        """
        start_time = time.perf_counter()

        # 1. Validate input text
        if text is None or not isinstance(text, str) or not text.strip():
            eval_time = round((time.perf_counter() - start_time) * 1000, 2)
            return PerplexityResult(
                score=None,
                status="skipped",
                model=self.model_name,
                evaluation_time_ms=eval_time,
            )

        # 2. Ensure model is loaded
        if not self.load_model():
            eval_time = round((time.perf_counter() - start_time) * 1000, 2)
            return PerplexityResult(
                score=None,
                status="not_available",
                model=self.model_name,
                evaluation_time_ms=eval_time,
                error=self._load_error or "Model failed to load",
            )

        try:
            import torch

            # 3. Tokenize text
            encodings = self._tokenizer(text, return_tensors="pt")
            input_ids = encodings.input_ids.to(self._device)
            seq_len = input_ids.size(1)

            # Need at least 2 tokens to compute next-token prediction loss
            if seq_len < 2:
                eval_time = round((time.perf_counter() - start_time) * 1000, 2)
                return PerplexityResult(
                    score=None,
                    status="insufficient_tokens",
                    model=self.model_name,
                    evaluation_time_ms=eval_time,
                )

            model_max_len = getattr(
                self._model.config,
                "max_position_embeddings",
                1024,
            )
            max_len = min(max_length or model_max_len, model_max_len)
            stride_val = min(stride or self.DEFAULT_STRIDE, max_len)

            # 4. Compute Loss
            if seq_len <= max_len:
                # Direct evaluation within context length
                with torch.no_grad():
                    outputs = self._model(input_ids, labels=input_ids)
                    loss = outputs.loss.item()
                    ppl = math.exp(loss)
            else:
                # Strided sliding-window for long text
                nlls: list[torch.Tensor] = []
                prev_end_loc = 0
                for begin_loc in range(0, seq_len, stride_val):
                    end_loc = min(begin_loc + max_len, seq_len)
                    trg_len = end_loc - prev_end_loc

                    window_input = input_ids[:, begin_loc:end_loc]
                    target_ids = window_input.clone()
                    # Mask tokens already predicted in previous window
                    target_ids[:, :-trg_len] = -100

                    with torch.no_grad():
                        outputs = self._model(window_input, labels=target_ids)
                        neg_log_likelihood = outputs.loss * trg_len

                    nlls.append(neg_log_likelihood)
                    prev_end_loc = end_loc
                    if end_loc == seq_len:
                        break

                total_predicted_tokens = seq_len - 1
                avg_nll = (torch.stack(nlls).sum() / total_predicted_tokens).item()
                ppl = math.exp(avg_nll)

            # 5. Numerical validity check
            if math.isnan(ppl) or math.isinf(ppl):
                eval_time = round((time.perf_counter() - start_time) * 1000, 2)
                return PerplexityResult(
                    score=None,
                    status="numerical_error",
                    model=self.model_name,
                    evaluation_time_ms=eval_time,
                    error="Perplexity computation resulted in NaN or Infinity",
                )

            eval_time = round((time.perf_counter() - start_time) * 1000, 2)
            rounded_score = round(ppl, 4)

            return PerplexityResult(
                score=rounded_score,
                status="evaluated",
                model=self.model_name,
                evaluation_time_ms=eval_time,
            )

        except Exception as exc:
            eval_time = round((time.perf_counter() - start_time) * 1000, 2)
            logger.exception("Error evaluating perplexity on text: %s", exc)
            return PerplexityResult(
                score=None,
                status="error",
                model=self.model_name,
                evaluation_time_ms=eval_time,
                error=str(exc),
            )


# Singleton instance for the application
perplexity_service = PerplexityService()


def compute_perplexity(text: str | None) -> PerplexityResult:
    """Convenience module function for computing perplexity."""
    return perplexity_service.compute_perplexity(text)
