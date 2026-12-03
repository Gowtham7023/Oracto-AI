"""Persistent Offline Knowledge Base & Hybrid Retrieval Service.

Provides fast, low-memory (<10 MB RAM) local retrieval across the 30 canonical
ORACTO prompt/reference-answer records and 330+ validated variations without
requiring external APIs or internet access.
"""
from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
import json
import logging
import os
from pathlib import Path
import re
import threading
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from app.data.offline_variations import OFFLINE_PROMPT_VARIATIONS
from app.models.knowledge_models import (
    OfflineKnowledgeRecord,
    OfflineKnowledgeVariation,
)

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_KNOWLEDGE_JSON_PATH = _DATA_DIR / "oracto_offline_knowledge.json"
_TFIDF_INDEX_PATH = _DATA_DIR / "offline_tfidf_index.joblib"

_CONTRACTIONS: dict[str, str] = {
    "what's": "what is",
    "whats": "what is",
    "who's": "who is",
    "how's": "how is",
    "it's": "it is",
    "don't": "do not",
    "doesn't": "does not",
    "can't": "cannot",
    "won't": "will not",
    "i'm": "i am",
}

_NUMBER_WORDS: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
}

_STOPWORDS: set[str] = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "for", "with", "by", "from", "and", "or",
    "do", "does", "did", "can", "could", "would", "should", "will", "what",
    "which", "who", "how", "why", "when", "where", "me", "my", "you", "your",
    "we", "our", "it", "its", "this", "that", "these", "those", "into",
    "explain", "describe", "tell", "give", "define", "write", "create",
    "make", "show", "plan", "design", "propose", "suggest", "compare",
}

# Mutually-exclusive / discriminating concept groups for false-match rejection.
# If a query contains a term from one of these sets that does NOT appear in the
# candidate record's canonical prompt/variations, the match is rejected.
_DISCRIMINATING_GROUPS: tuple[set[str], ...] = (
    {"even", "odd", "prime", "palindrome", "factorial", "fibonacci"},
    {"python", "java", "javascript", "typescript", "rust", "golang", "cpp", "csharp", "ruby", "php"},
    {"sql", "nosql", "mongodb", "graphql"},
    {"overfitting", "underfitting"},
    {"primary", "foreign", "composite"},
    {"ram", "cpu", "gpu", "rom"},
    {"git", "docker", "kubernetes", "svn"},
    {"kilometers", "km", "miles", "meters", "kilograms", "pounds", "celsius", "fahrenheit"},
    {"404", "403", "401", "400", "500", "502", "503", "200", "301"},
)

# Minimum hybrid similarity score required to accept a non-exact match
MIN_RETRIEVAL_CONFIDENCE = 0.68


@dataclass(frozen=True)
class KnowledgeMatch:
    record_id: str
    complexity: str
    original_prompt: str
    reference_answer: str
    source_pdf: str
    source_page: int
    confidence: float
    match_type: str  # "exact" | "exact_variation" | "hybrid"
    matched_example: str


def normalize_prompt(text: str) -> str:
    """Normalize case, contractions, punctuation, and whitespace."""
    cleaned = (text or "").strip().lower()
    if not cleaned:
        return ""
    for k, v in _CONTRACTIONS.items():
        cleaned = re.sub(rf"\b{re.escape(k)}\b", v, cleaned)
    cleaned = re.sub(r"[^\w\s%]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_tokens(text: str) -> list[str]:
    norm = normalize_prompt(text)
    return norm.split() if norm else []


def _extract_numbers(text: str) -> set[str]:
    norm = normalize_prompt(text)
    nums = set(re.findall(r"\b\d+(?:\.\d+)?%?\b", norm))
    for word, digit in _NUMBER_WORDS.items():
        if re.search(rf"\b{word}\b", norm):
            nums.add(digit)
    return nums


def _content_tokens(text: str) -> set[str]:
    return {t for t in _extract_tokens(text) if t not in _STOPWORDS and len(t) > 1}


class OfflineKnowledgeService:
    """Persistent, thread-safe offline knowledge base and hybrid retriever."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._records_by_id: dict[str, dict[str, Any]] = {}
        self._exact_map: dict[str, tuple[str, str, str]] = {}  # norm -> (record_id, match_type, orig_text)
        self._corpus_texts: list[str] = []
        self._corpus_record_ids: list[str] = []
        self._corpus_raw_texts: list[str] = []
        self._record_discriminators: dict[str, set[str]] = {}
        self._record_numbers: dict[str, set[str]] = {}
        self._vectorizer: TfidfVectorizer | None = None
        self._tfidf_matrix = None
        self._embed_attempted = False
        self._embed_model = None
        self._embed_tokenizer = None

    def load_canonical_json(self) -> list[dict[str, Any]]:
        """Read and validate the 30 canonical records from JSON."""
        with _KNOWLEDGE_JSON_PATH.open("r", encoding="utf-8") as f:
            records = json.load(f)

        counts = {"simple": 0, "moderate": 0, "complex": 0}
        for rec in records:
            comp = rec["complexity"]
            if comp in counts:
                counts[comp] += 1
        if len(records) != 30 or any(v != 10 for v in counts.values()):
            raise ValueError(
                f"Expected 10 records per tier (30 total), got counts={counts}"
            )
        return records

    def ensure_seeded(self, db: Session) -> dict[str, int]:
        """Idempotently ingest canonical records and validated variations into SQLite."""
        records = self.load_canonical_json()
        existing_records = {
            r.id: r for r in db.query(OfflineKnowledgeRecord).all()
        }

        inserted_records = 0
        for rec in records:
            if rec["id"] not in existing_records:
                db.add(
                    OfflineKnowledgeRecord(
                        id=rec["id"],
                        complexity=rec["complexity"],
                        prompt=rec["prompt"],
                        reference_answer=rec["reference_answer"],
                        source_pdf=rec["source_pdf"],
                        source_page=rec["source_page"],
                    )
                )
                inserted_records += 1

        if inserted_records:
            db.commit()

        existing_vars = {
            (v.record_id, v.normalized_prompt)
            for v in db.query(OfflineKnowledgeVariation).all()
        }
        inserted_vars = 0
        for rec in records:
            rid = rec["id"]
            for var in OFFLINE_PROMPT_VARIATIONS.get(rid, []):
                norm_var = normalize_prompt(var)
                if norm_var and (rid, norm_var) not in existing_vars:
                    db.add(
                        OfflineKnowledgeVariation(
                            record_id=rid,
                            variation_prompt=var,
                            normalized_prompt=norm_var,
                        )
                    )
                    existing_vars.add((rid, norm_var))
                    inserted_vars += 1

        if inserted_vars:
            db.commit()

        return {
            "records_total": len(records),
            "records_inserted": inserted_records,
            "variations_total": len(existing_vars),
            "variations_inserted": inserted_vars,
        }

    def _ensure_index_loaded(self, db: Session | None = None) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self._build_or_load_index(db)
            self._loaded = True

    def _build_or_load_index(self, db: Session | None = None) -> None:
        records: list[dict[str, Any]] = []
        variations_by_id: dict[str, list[str]] = {}

        if db is not None:
            db_recs = db.query(OfflineKnowledgeRecord).all()
            if len(db_recs) == 30:
                for r in db_recs:
                    records.append(
                        {
                            "id": r.id,
                            "complexity": r.complexity,
                            "prompt": r.prompt,
                            "reference_answer": r.reference_answer,
                            "source_pdf": r.source_pdf,
                            "source_page": r.source_page,
                        }
                    )
                    variations_by_id[r.id] = [v.variation_prompt for v in r.variations]

        if not records:
            records = self.load_canonical_json()
            variations_by_id = {
                r["id"]: OFFLINE_PROMPT_VARIATIONS.get(r["id"], [])
                for r in records
            }

        self._records_by_id = {r["id"]: r for r in records}
        self._exact_map = {}
        self._corpus_texts = []
        self._corpus_record_ids = []
        self._corpus_raw_texts = []
        self._record_discriminators = {}
        self._record_numbers = {}

        for rec in records:
            rid = rec["id"]
            orig_prompt = rec["prompt"]
            norm_orig = normalize_prompt(orig_prompt)
            self._exact_map[norm_orig] = (rid, "exact", orig_prompt)

            all_texts = [orig_prompt, *variations_by_id.get(rid, [])]
            disc_tokens: set[str] = set()
            num_tokens: set[str] = set()

            for txt in all_texts:
                norm_txt = normalize_prompt(txt)
                if not norm_txt:
                    continue
                if norm_txt not in self._exact_map:
                    self._exact_map[norm_txt] = (rid, "exact_variation", txt)
                self._corpus_texts.append(norm_txt)
                self._corpus_record_ids.append(rid)
                self._corpus_raw_texts.append(txt)

                tok_set = set(_extract_tokens(txt))
                for group in _DISCRIMINATING_GROUPS:
                    disc_tokens.update(tok_set & group)
                num_tokens.update(_extract_numbers(txt))

            self._record_discriminators[rid] = disc_tokens
            self._record_numbers[rid] = num_tokens

        # Load persisted TF-IDF index if up-to-date, otherwise build & persist
        loaded_from_disk = False
        if _TFIDF_INDEX_PATH.exists():
            try:
                bundle = joblib.load(_TFIDF_INDEX_PATH)
                if bundle.get("corpus_count") == len(self._corpus_texts):
                    self._vectorizer = bundle["vectorizer"]
                    self._tfidf_matrix = bundle["matrix"]
                    loaded_from_disk = True
            except Exception as exc:
                logger.warning("Failed to load cached TF-IDF index (%s); rebuilding.", exc)

        if not loaded_from_disk:
            self._vectorizer = TfidfVectorizer(
                ngram_range=(1, 2),
                sublinear_tf=True,
                lowercase=True,
            )
            self._tfidf_matrix = self._vectorizer.fit_transform(self._corpus_texts)
            try:
                _TFIDF_INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
                joblib.dump(
                    {
                        "corpus_count": len(self._corpus_texts),
                        "vectorizer": self._vectorizer,
                        "matrix": self._tfidf_matrix,
                    },
                    _TFIDF_INDEX_PATH,
                )
            except Exception as exc:
                logger.warning("Could not persist TF-IDF index: %s", exc)

    def _passes_guardrails(self, query: str, record_id: str) -> bool:
        """Reject false matches with conflicting numbers or discriminating concepts."""
        query_nums = _extract_numbers(query)
        rec_nums = self._record_numbers.get(record_id, set())

        # If the query specifies numbers/HTTP codes, they must match the record's numbers
        if query_nums:
            if not rec_nums or not query_nums.issubset(rec_nums):
                return False

        # Check mutually-exclusive concept groups (e.g. even vs odd, python vs java, 404 vs 403)
        query_tokens = set(_extract_tokens(query))
        rec_disc = self._record_discriminators.get(record_id, set())
        for group in _DISCRIMINATING_GROUPS:
            q_in_group = query_tokens & group
            r_in_group = rec_disc & group
            if q_in_group:
                # If the record has terms in this group, query terms must not conflict
                if r_in_group and not q_in_group.issubset(r_in_group):
                    return False
                # If the record has NO terms in this group (e.g. query asks about "Java"
                # or "foreign key" when candidate is about something else), reject
                if not r_in_group and q_in_group:
                    return False

        # Require meaningful content-word overlap for non-exact matches
        q_content = _content_tokens(query)
        rec_prompt_content = _content_tokens(self._records_by_id[record_id]["prompt"])
        if q_content and rec_prompt_content:
            overlap = len(q_content & rec_prompt_content)
            # Allow 1 overlapping content word if query is short, otherwise require >= 1
            if overlap == 0:
                return False

        return True

    def _optional_semantic_similarity(self, query: str, candidate: str) -> float | None:
        """Lazy-load cached MiniLM model ONLY if explicitly enabled and cached locally."""
        if os.getenv("ENABLE_OFFLINE_EMBEDDINGS", "false").lower() != "true":
            return None
        if not self._embed_attempted:
            self._embed_attempted = True
            try:
                from transformers import AutoModel, AutoTokenizer

                model_name = "sentence-transformers/all-MiniLM-L6-v2"
                self._embed_tokenizer = AutoTokenizer.from_pretrained(
                    model_name, local_files_only=True
                )
                self._embed_model = AutoModel.from_pretrained(
                    model_name, local_files_only=True
                )
                self._embed_model.eval()
            except Exception:
                self._embed_model = None
                self._embed_tokenizer = None

        if self._embed_model is None or self._embed_tokenizer is None:
            return None

        try:
            import torch
            import torch.nn.functional as F

            inputs = self._embed_tokenizer(
                [query, candidate],
                padding=True,
                truncation=True,
                return_tensors="pt",
            )
            with torch.no_grad():
                outputs = self._embed_model(**inputs)
                emb = outputs.last_hidden_state.mean(dim=1)
                emb = F.normalize(emb, p=2, dim=1)
                sim = float((emb[0] * emb[1]).sum().item())
            return max(0.0, min(1.0, sim))
        except Exception:
            return None

    def search(
        self,
        query: str,
        db: Session | None = None,
        min_confidence: float = MIN_RETRIEVAL_CONFIDENCE,
    ) -> KnowledgeMatch | None:
        """Search the offline knowledge base using hybrid retrieval and guardrails."""
        norm_query = normalize_prompt(query)
        if not norm_query:
            return None

        self._ensure_index_loaded(db)

        # Stage 1: Exact normalized match (original or validated variation)
        if norm_query in self._exact_map:
            rid, match_type, matched_txt = self._exact_map[norm_query]
            rec = self._records_by_id[rid]
            return KnowledgeMatch(
                record_id=rid,
                complexity=rec["complexity"],
                original_prompt=rec["prompt"],
                reference_answer=rec["reference_answer"],
                source_pdf=rec["source_pdf"],
                source_page=rec["source_page"],
                confidence=1.0 if match_type == "exact" else 0.98,
                match_type=match_type,
                matched_example=matched_txt,
            )

        # Stage 2 & 3: TF-IDF cosine similarity + Fuzzy matching
        if self._vectorizer is None or self._tfidf_matrix is None:
            return None

        q_vec = self._vectorizer.transform([norm_query])
        tfidf_scores = cosine_similarity(q_vec, self._tfidf_matrix).flatten()

        # Evaluate top candidates by TF-IDF, plus fuzzy scan over canonical prompts
        top_indices = tfidf_scores.argsort()[::-1][:15]
        best_score = 0.0
        best_rid: str | None = None
        best_raw: str = ""

        q_tokens = set(_extract_tokens(norm_query))

        for idx in top_indices:
            rid = self._corpus_record_ids[idx]
            cand_norm = self._corpus_texts[idx]
            cand_raw = self._corpus_raw_texts[idx]

            if not self._passes_guardrails(query, rid):
                continue

            tfidf_sim = float(tfidf_scores[idx])
            seq_ratio = SequenceMatcher(None, norm_query, cand_norm).ratio()
            c_tokens = set(_extract_tokens(cand_norm))
            jaccard = (
                len(q_tokens & c_tokens) / len(q_tokens | c_tokens)
                if (q_tokens and c_tokens)
                else 0.0
            )
            fuzzy_sim = 0.6 * seq_ratio + 0.4 * jaccard

            combined = 0.55 * tfidf_sim + 0.45 * fuzzy_sim

            # Optional local semantic embedding boost if enabled & cached
            sem_sim = self._optional_semantic_similarity(norm_query, cand_norm)
            if sem_sim is not None:
                combined = 0.45 * tfidf_sim + 0.30 * fuzzy_sim + 0.25 * sem_sim

            if combined > best_score:
                best_score = combined
                best_rid = rid
                best_raw = cand_raw

        if best_rid is None or best_score < min_confidence:
            return None

        rec = self._records_by_id[best_rid]
        return KnowledgeMatch(
            record_id=best_rid,
            complexity=rec["complexity"],
            original_prompt=rec["prompt"],
            reference_answer=rec["reference_answer"],
            source_pdf=rec["source_pdf"],
            source_page=rec["source_page"],
            confidence=round(min(0.97, best_score), 4),
            match_type="hybrid",
            matched_example=best_raw,
        )

    def list_all_records(self, db: Session | None = None) -> list[dict[str, Any]]:
        """Return all 30 canonical offline knowledge records."""
        self._ensure_index_loaded(db)
        return list(self._records_by_id.values())


offline_knowledge_service = OfflineKnowledgeService()
