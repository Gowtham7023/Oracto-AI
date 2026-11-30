import { useState, useEffect } from "react";
import {
  Sparkles,
  Play,
  RotateCcw,
  CheckSquare,
  Square,
  Plus,
  Trash2,
  ChevronDown,
  ChevronUp,
  Award,
  Clock,
  AlertCircle,
  FileText,
} from "lucide-react";
import api, { getApiErrorMessage } from "../services/api";
import type {
  DatasetItem,
  EvaluationRunHistoryItem,
  EvaluationRunResponse,
  ModelEvaluationSummary,
  ModelTarget,
} from "../types/api";
import { LoadingState } from "../components/LoadingState";

const DEFAULT_TARGET_MODELS: ModelTarget[] = [
  { provider: "ollama", model_id: "llama3.2:3b" },
  { provider: "groq", model_id: "qwen/qwen3.8-27b" },
  { provider: "gemini", model_id: "gemini-3.8-flash" },
  { provider: "openai", model_id: "gpt-4o-mini" },
  { provider: "claude", model_id: "claude-sonnet-4-6" },
  { provider: "cloudflare", model_id: "@cf/zai-org/glm-4.7-flash" },
];

export function Evaluation() {
  const [selectedModels, setSelectedModels] = useState<ModelTarget[]>(DEFAULT_TARGET_MODELS);
  const [datasetItems, setDatasetItems] = useState<DatasetItem[]>([]);
  const [evaluationRun, setEvaluationRun] = useState<EvaluationRunResponse | null>(null);
  const [historyRuns, setHistoryRuns] = useState<EvaluationRunHistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [error, setError] = useState("");
  const [showDatasetManager, setShowDatasetManager] = useState(false);
  const [selectedItemIndex, setSelectedItemIndex] = useState<number>(0);

  // New dataset item form state
  const [newPrompt, setNewPrompt] = useState("");
  const [newReference, setNewReference] = useState("");
  const [newCategory, setNewCategory] = useState("General");
  const [addingItem, setAddingItem] = useState(false);

  // Load initial dataset & latest evaluation run
  const loadInitialData = async () => {
    setInitialLoading(true);
    setError("");
    try {
      const [dsRes, latestRes, histRes] = await Promise.all([
        api.get<DatasetItem[]>("/evaluation/datasets"),
        api.get<EvaluationRunResponse | null>("/evaluation/latest"),
        api.get<EvaluationRunHistoryItem[]>("/evaluation/runs?limit=10"),
      ]);
      setDatasetItems(dsRes.data);
      if (latestRes.data) {
        setEvaluationRun(latestRes.data);
      }
      setHistoryRuns(histRes.data);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Failed to load evaluation data"));
    } finally {
      setInitialLoading(false);
    }
  };

  useEffect(() => {
    void loadInitialData();
  }, []);

  const toggleModel = (target: ModelTarget) => {
    const isSelected = selectedModels.some(
      (m) => m.provider === target.provider && m.model_id === target.model_id
    );
    if (isSelected) {
      if (selectedModels.length === 1) return; // Keep at least one
      setSelectedModels(
        selectedModels.filter(
          (m) => !(m.provider === target.provider && m.model_id === target.model_id)
        )
      );
    } else {
      setSelectedModels([...selectedModels, target]);
    }
  };

  const selectAllModels = () => setSelectedModels(DEFAULT_TARGET_MODELS);
  const clearSelection = () => setSelectedModels([DEFAULT_TARGET_MODELS[1]]); // keep at least groq

  const runBenchmark = async () => {
    if (selectedModels.length === 0) {
      setError("Please select at least one model to benchmark.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const payload = {
        models: selectedModels,
        dataset_name: "Default Benchmark",
        custom_items_only: false,
      };
      const response = await api.post<EvaluationRunResponse>("/evaluation/run", payload);
      setEvaluationRun(response.data);

      // Refresh history
      const histRes = await api.get<EvaluationRunHistoryItem[]>("/evaluation/runs?limit=10");
      setHistoryRuns(histRes.data);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Benchmark run failed. Please try again."));
    } finally {
      setLoading(false);
    }
  };

  const handleAddDatasetItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPrompt.trim() || !newReference.trim()) return;

    setAddingItem(true);
    try {
      const res = await api.post<DatasetItem>("/evaluation/datasets/items", {
        prompt: newPrompt.trim(),
        reference_answer: newReference.trim(),
        category: newCategory.trim() || "General",
        dataset_id: "custom",
      });
      setDatasetItems((prev) => [...prev, res.data]);
      setNewPrompt("");
      setNewReference("");
      setNewCategory("General");
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Failed to add dataset item."));
    } finally {
      setAddingItem(false);
    }
  };

  const handleDeleteDatasetItem = async (itemId: number) => {
    try {
      await api.delete(`/evaluation/datasets/items/${itemId}`);
      setDatasetItems((prev) => prev.filter((it) => it.id !== itemId));
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Failed to delete dataset item."));
    }
  };

  const loadPastRun = async (runId: string) => {
    setLoading(true);
    try {
      const res = await api.get<EvaluationRunResponse>(`/evaluation/runs/${runId}`);
      setEvaluationRun(res.data);
    } catch (err: unknown) {
      setError(getApiErrorMessage(err, "Failed to load past run."));
    } finally {
      setLoading(false);
    }
  };

  if (initialLoading) {
    return <LoadingState message="Loading NLP Evaluation Dashboard..." />;
  }

  // Filter distinct prompts for the drill-down view
  const distinctPrompts = evaluationRun
    ? Array.from(new Set(evaluationRun.item_results.map((i) => i.prompt)))
    : [];

  return (
    <div className="space-y-6">
      {/* Top Banner & Header */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                <Sparkles className="h-5 w-5" />
              </span>
              <h1 className="text-xl font-bold text-slate-900">NLP Evaluation Dashboard</h1>
            </div>
            <p className="mt-1 text-sm text-slate-500">
              Comparative multi-model benchmarking across all 6 configured providers with standardized
              reference metrics (0–1 scale) and multi-dimensional LLM judge evaluation.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => setShowDatasetManager((prev) => !prev)}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100"
            >
              <FileText className="h-4 w-4 text-slate-500" />
              Manage Benchmark Dataset ({datasetItems.length})
              {showDatasetManager ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>

            <button
              type="button"
              onClick={runBenchmark}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
            >
              {loading ? (
                <>
                  <RotateCcw className="h-4 w-4 animate-spin" />
                  Running Benchmark...
                </>
              ) : (
                <>
                  <Play className="h-4 w-4 fill-white" />
                  Run Benchmark Suite
                </>
              )}
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3.5 text-xs text-red-700 flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 text-red-500" />
            {error}
          </div>
        )}

        {/* Model Selection Checkboxes */}
        <div className="mt-6 border-t border-slate-100 pt-5">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
              Target Models to Benchmark ({selectedModels.length}/6 selected)
            </span>
            <div className="flex items-center gap-3 text-xs">
              <button
                type="button"
                onClick={selectAllModels}
                className="text-indigo-600 hover:text-indigo-700 font-medium"
              >
                Select All
              </button>
              <span className="text-slate-300">|</span>
              <button
                type="button"
                onClick={clearSelection}
                className="text-slate-500 hover:text-slate-700 font-medium"
              >
                Reset
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {DEFAULT_TARGET_MODELS.map((target) => {
              const isChecked = selectedModels.some(
                (m) => m.provider === target.provider && m.model_id === target.model_id
              );
              return (
                <button
                  type="button"
                  key={`${target.provider}-${target.model_id}`}
                  onClick={() => toggleModel(target)}
                  className={`flex items-start gap-2.5 rounded-xl border p-3 text-left transition ${
                    isChecked
                      ? "border-indigo-300 bg-indigo-50/50 shadow-2xs"
                      : "border-slate-200 bg-slate-50 hover:bg-slate-100"
                  }`}
                >
                  <div className="mt-0.5 text-indigo-600">
                    {isChecked ? <CheckSquare className="h-4 w-4" /> : <Square className="h-4 w-4 text-slate-400" />}
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold capitalize text-slate-900">{target.provider}</p>
                    <p className="text-[11px] text-slate-500 truncate" title={target.model_id}>
                      {target.model_id}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Dataset Manager Collapsible Drawer */}
      {showDatasetManager && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-700">
              Benchmark Dataset Items ({datasetItems.length})
            </h3>
            <span className="text-xs text-slate-500">
              10 built-in reference pairs + user custom benchmark items
            </span>
          </div>

          {/* Add custom item form */}
          <form onSubmit={handleAddDatasetItem} className="mb-6 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4">
            <p className="text-xs font-semibold text-indigo-900 mb-2">Add Custom Benchmark Item</p>
            <div className="grid gap-3 md:grid-cols-2">
              <div>
                <label className="text-[11px] font-medium text-slate-600 block mb-1">Prompt</label>
                <input
                  type="text"
                  value={newPrompt}
                  onChange={(e) => setNewPrompt(e.target.value)}
                  placeholder="e.g. What is the process of photosynthesis?"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-indigo-500"
                  required
                />
              </div>
              <div>
                <label className="text-[11px] font-medium text-slate-600 block mb-1">
                  Reference Answer (Ground Truth)
                </label>
                <input
                  type="text"
                  value={newReference}
                  onChange={(e) => setNewReference(e.target.value)}
                  placeholder="e.g. Photosynthesis converts carbon dioxide and water into glucose..."
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-indigo-500"
                  required
                />
              </div>
            </div>
            <div className="mt-3 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <label className="text-[11px] font-medium text-slate-600">Category:</label>
                <input
                  type="text"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  className="rounded-md border border-slate-200 bg-white px-2 py-1 text-xs text-slate-800 w-32"
                />
              </div>
              <button
                type="submit"
                disabled={addingItem || !newPrompt.trim() || !newReference.trim()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Item
              </button>
            </div>
          </form>

          {/* Dataset item list */}
          <div className="max-h-64 overflow-y-auto divide-y divide-slate-100 rounded-xl border border-slate-200">
            {datasetItems.map((item) => (
              <div key={item.id} className="p-3 text-xs flex items-center justify-between gap-4 hover:bg-slate-50">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-slate-800">#{item.id}</span>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                      {item.category}
                    </span>
                    <p className="font-medium text-slate-900 truncate">{item.prompt}</p>
                  </div>
                  <p className="mt-1 text-slate-500 truncate">
                    <span className="text-slate-400">Reference:</span> {item.reference_answer}
                  </p>
                </div>
                {item.is_custom && (
                  <button
                    type="button"
                    onClick={() => handleDeleteDatasetItem(item.id)}
                    className="text-slate-400 hover:text-red-600 p-1 rounded"
                    title="Delete custom item"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Comparison Matrix Table */}
      {evaluationRun && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <Award className="h-5 w-5 text-indigo-600" />
                <h2 className="text-base font-bold text-slate-900">Model Comparison Matrix</h2>
              </div>
              <p className="text-xs text-slate-500">
                Benchmark run {evaluationRun.run_id} ({evaluationRun.total_items} items tested across {evaluationRun.summary_matrix.length} models)
              </p>
            </div>
            <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
              <Clock className="h-3.5 w-3.5" />
              Duration: {(evaluationRun.execution_time_ms / 1000).toFixed(2)}s
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                <tr>
                  <th className="py-3 px-3">Rank</th>
                  <th className="py-3 px-3">Model</th>
                  <th className="py-3 px-3 text-center">Overall</th>
                  <th className="py-3 px-2 text-center text-indigo-700 bg-indigo-50/50">BLEU</th>
                  <th className="py-3 px-2 text-center text-indigo-700 bg-indigo-50/50">ROUGE-1</th>
                  <th className="py-3 px-2 text-center text-indigo-700 bg-indigo-50/50">ROUGE-L</th>
                  <th className="py-3 px-2 text-center text-indigo-700 bg-indigo-50/50">METEOR</th>
                  <th className="py-3 px-2 text-center text-indigo-700 bg-indigo-50/50">BERTScore</th>
                  <th className="py-3 px-2 text-center text-emerald-700 bg-emerald-50/50">Factuality</th>
                  <th className="py-3 px-2 text-center text-emerald-700 bg-emerald-50/50">Relevance</th>
                  <th className="py-3 px-2 text-center text-emerald-700 bg-emerald-50/50">Coherence</th>
                  <th className="py-3 px-2 text-center text-emerald-700 bg-emerald-50/50">Fluency</th>
                  <th className="py-3 px-2 text-center text-emerald-700 bg-emerald-50/50">Completeness</th>
                  <th className="py-3 px-3 text-right">Avg Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-medium">
                {evaluationRun.summary_matrix.map((row: ModelEvaluationSummary) => (
                  <tr key={`${row.provider}-${row.model}`} className="hover:bg-slate-50/80 transition">
                    <td className="py-3 px-3">
                      <span
                        className={`inline-flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
                          row.rank === 1
                            ? "bg-amber-100 text-amber-800 border border-amber-300"
                            : row.rank === 2
                            ? "bg-slate-200 text-slate-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        #{row.rank}
                      </span>
                    </td>
                    <td className="py-3 px-3">
                      <div className="font-semibold text-slate-900 capitalize">{row.provider}</div>
                      <div className="text-[11px] text-slate-500 font-normal">{row.model}</div>
                    </td>
                    <td className="py-3 px-3 text-center">
                      <span className="inline-block rounded-md bg-indigo-100 px-2 py-1 font-bold text-indigo-900">
                        {row.overall_score.toFixed(3)}
                      </span>
                    </td>
                    {/* Reference metrics */}
                    <td className="py-3 px-2 text-center bg-indigo-50/20">{row.avg_bleu != null ? row.avg_bleu.toFixed(3) : "—"}</td>
                    <td className="py-3 px-2 text-center bg-indigo-50/20">{row.avg_rouge_1 != null ? row.avg_rouge_1.toFixed(3) : "—"}</td>
                    <td className="py-3 px-2 text-center bg-indigo-50/20">{row.avg_rouge_l != null ? row.avg_rouge_l.toFixed(3) : "—"}</td>
                    <td className="py-3 px-2 text-center bg-indigo-50/20">{row.avg_meteor != null ? row.avg_meteor.toFixed(3) : "—"}</td>
                    <td className="py-3 px-2 text-center bg-indigo-50/20 font-semibold text-indigo-700">
                      {row.avg_bert_score != null ? row.avg_bert_score.toFixed(3) : "—"}
                    </td>
                    {/* Judge dimensions */}
                    <td className="py-3 px-2 text-center bg-emerald-50/20">{row.avg_factuality.toFixed(2)}</td>
                    <td className="py-3 px-2 text-center bg-emerald-50/20">{row.avg_relevance.toFixed(2)}</td>
                    <td className="py-3 px-2 text-center bg-emerald-50/20">{row.avg_coherence.toFixed(2)}</td>
                    <td className="py-3 px-2 text-center bg-emerald-50/20">{row.avg_fluency.toFixed(2)}</td>
                    <td className="py-3 px-2 text-center bg-emerald-50/20">{row.avg_completeness.toFixed(2)}</td>
                    <td className="py-3 px-3 text-right text-slate-600 font-mono">
                      {row.avg_latency_ms.toFixed(0)} ms
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between text-[11px] text-slate-500 border-t border-slate-100 pt-3">
            <div className="flex items-center gap-3">
              <span className="flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-indigo-500"></span>
                Blue columns: Automatic reference-based metrics (0–1 scale)
              </span>
              <span className="flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-emerald-500"></span>
                Green columns: Judge-based qualitative dimensions (0–1 scale)
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Individual Prompt Drilldown View */}
      {evaluationRun && distinctPrompts.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <h3 className="text-base font-bold text-slate-900">Individual Benchmark Inspection</h3>
              <p className="text-xs text-slate-500">
                Drill down into prompt outputs and granular metric comparisons per model
              </p>
            </div>
            <select
              value={selectedItemIndex}
              onChange={(e) => setSelectedItemIndex(Number(e.target.value))}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-800 outline-none focus:border-indigo-500 max-w-sm truncate"
            >
              {distinctPrompts.map((p, idx) => (
                <option key={idx} value={idx}>
                  Item #{idx + 1}: {p.slice(0, 50)}...
                </option>
              ))}
            </select>
          </div>

          {(() => {
            const currentPrompt = distinctPrompts[selectedItemIndex];
            const itemsForPrompt = evaluationRun.item_results.filter(
              (i) => i.prompt === currentPrompt
            );
            const refAnswer = itemsForPrompt[0]?.reference_answer;

            return (
              <div className="space-y-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="mb-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Prompt</span>
                    <p className="text-sm font-semibold text-slate-900">{currentPrompt}</p>
                  </div>
                  {refAnswer && (
                    <div className="mt-2 border-t border-slate-200 pt-2">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">
                        Ground Truth Reference Answer
                      </span>
                      <p className="text-xs text-slate-700 mt-0.5">{refAnswer}</p>
                    </div>
                  )}
                </div>

                <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                  {itemsForPrompt.map((res) => (
                    <div
                      key={`${res.provider}-${res.model}`}
                      className="rounded-xl border border-slate-200 bg-white p-4 flex flex-col justify-between shadow-2xs"
                    >
                      <div>
                        <div className="flex items-center justify-between mb-2">
                          <div>
                            <span className="text-xs font-bold capitalize text-slate-900">{res.provider}</span>
                            <span className="text-[10px] text-slate-500 block">{res.model}</span>
                          </div>
                          <span className="text-[10px] font-mono text-slate-500">{res.latency_ms} ms</span>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5 text-xs text-slate-700 max-h-36 overflow-y-auto whitespace-pre-wrap border border-slate-100">
                          {res.output || <span className="italic text-slate-400">No output</span>}
                        </div>
                      </div>

                      <div className="mt-3 pt-3 border-t border-slate-100">
                        <div className="grid grid-cols-3 gap-1 text-center text-[10px]">
                          <div className="rounded bg-indigo-50 p-1">
                            <span className="text-slate-500 block">BLEU</span>
                            <span className="font-bold text-indigo-700">
                              {res.reference_metrics?.bleu?.toFixed(2) ?? "—"}
                            </span>
                          </div>
                          <div className="rounded bg-indigo-50 p-1">
                            <span className="text-slate-500 block">BERTScore</span>
                            <span className="font-bold text-indigo-700">
                              {res.reference_metrics?.bert_score?.toFixed(2) ?? "—"}
                            </span>
                          </div>
                          <div className="rounded bg-emerald-50 p-1">
                            <span className="text-slate-500 block">Judge</span>
                            <span className="font-bold text-emerald-700">
                              {(res.judge_metrics.overall * 100).toFixed(0)}%
                            </span>
                          </div>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })()}
        </div>
      )}

      {/* Historical Benchmark Runs */}
      {historyRuns.length > 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="text-sm font-bold uppercase tracking-wider text-slate-700 mb-3">
            Evaluation Run History
          </h3>
          <div className="divide-y divide-slate-100 text-xs">
            {historyRuns.map((run) => (
              <div key={run.run_id} className="py-2.5 flex items-center justify-between gap-4">
                <div>
                  <span className="font-mono font-medium text-slate-900">{run.run_id}</span>
                  <span className="text-slate-400 ml-2">{run.created_at}</span>
                  <span className="text-slate-500 ml-2">({run.models_evaluated.length} models)</span>
                </div>
                <div className="flex items-center gap-3">
                  {run.top_model && (
                    <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                      Top: {run.top_model} ({run.top_score?.toFixed(3)})
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => loadPastRun(run.run_id)}
                    className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
                  >
                    View Run
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
