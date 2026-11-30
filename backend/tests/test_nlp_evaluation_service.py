"""Tests for NLP Evaluation Service (Reference-Based Metrics and Judge Dimensions)."""
import pytest
from app.services.nlp_evaluation_service import (
    compute_bleu,
    compute_rouge_1,
    compute_rouge_2,
    compute_rouge_l,
    compute_meteor,
    compute_bert_score,
    compute_all_reference_metrics,
    evaluate_single,
    evaluate_with_judge,
)


def test_bleu_identical_strings():
    text = "The capital of France is Paris."
    score = compute_bleu(text, text)
    assert score == 1.0


def test_bleu_empty_strings():
    assert compute_bleu("", "Paris") == 0.0
    assert compute_bleu("Paris", "") == 0.0


def test_bleu_partial_overlap():
    hyp = "Paris is the capital of France"
    ref = "The capital of France is Paris"
    score = compute_bleu(hyp, ref)
    assert 0.0 < score <= 1.0


def test_rouge_metrics():
    hyp = "The quick brown fox jumps over the lazy dog."
    ref = "A quick brown fox jumped over the lazy dog."

    r1 = compute_rouge_1(hyp, ref)
    r2 = compute_rouge_2(hyp, ref)
    rl = compute_rouge_l(hyp, ref)

    assert 0.0 < r1 <= 1.0
    assert 0.0 < r2 <= 1.0
    assert 0.0 < rl <= 1.0
    assert compute_rouge_1(hyp, hyp) == 1.0
    assert compute_rouge_2(hyp, hyp) == 1.0
    assert compute_rouge_l(hyp, hyp) == 1.0


def test_meteor_metric():
    hyp = "The quick brown fox jumps"
    ref = "The quick brown fox jumps"
    assert compute_meteor(hyp, ref) == 1.0

    score = compute_meteor("The speedy brown fox leaps", "The quick brown fox jumps")
    assert 0.0 < score <= 1.0
    assert compute_meteor("", ref) == 0.0


def test_bert_score():
    hyp = "The capital of France is Paris."
    ref = "The capital of France is Paris."
    assert compute_bert_score(hyp, ref) == 1.0

    score = compute_bert_score("Paris is the French capital.", "The capital of France is Paris.")
    assert 0.0 < score <= 1.0


def test_compute_all_reference_metrics():
    hyp = "Water is composed of hydrogen and oxygen."
    ref = "Water consists of hydrogen and oxygen atoms."
    res = compute_all_reference_metrics(hyp, ref)

    assert 0.0 <= res.bleu <= 1.0
    assert 0.0 <= res.rouge_1 <= 1.0
    assert 0.0 <= res.rouge_2 <= 1.0
    assert 0.0 <= res.rouge_l <= 1.0
    assert 0.0 <= res.meteor <= 1.0
    assert 0.0 <= res.bert_score <= 1.0


def test_judge_dimensions():
    prompt = "What is the capital of France?"
    response = "The capital of France is Paris, famous for its Eiffel Tower and cultural landmarks."
    judge = evaluate_with_judge(prompt, response)

    assert 0.0 <= judge.factuality <= 1.0
    assert 0.0 <= judge.relevance <= 1.0
    assert 0.0 <= judge.coherence <= 1.0
    assert 0.0 <= judge.fluency <= 1.0
    assert 0.0 <= judge.completeness <= 1.0
    assert 0.0 <= judge.overall <= 1.0
    assert judge.judge_model
    assert judge.reasoning


def test_evaluate_single_with_reference():
    prompt = "What is water?"
    response = "Water is H2O."
    reference = "Water is a chemical compound with formula H2O."

    eval_detail = evaluate_single(prompt, response, reference=reference)
    assert eval_detail.has_reference is True
    assert eval_detail.reference_metrics is not None
    assert eval_detail.reference_metrics.bleu is not None
    assert eval_detail.reference_metrics.bert_score is not None
    assert eval_detail.judge_metrics.overall > 0.0


def test_evaluate_single_without_reference():
    prompt = "Write a short poem about the moon."
    response = "The moon glows bright in the night sky."

    eval_detail = evaluate_single(prompt, response, reference=None)
    assert eval_detail.has_reference is False
    assert eval_detail.reference_metrics is None
    assert eval_detail.judge_metrics is not None
    assert eval_detail.judge_metrics.overall > 0.0
