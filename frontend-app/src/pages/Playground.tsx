import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowDown,
  ChevronDown,
  Gauge,
  History,
  LoaderCircle,
  MessageSquarePlus,
  Sliders,
  Trash2,
  Wand2,
  Clock,
  BarChart2,
  Activity,
  AlertTriangle,
  TrendingUp,
  Sparkles,
  Scale,
  CheckCircle2,
  Info,
  ShieldCheck,
} from "lucide-react";
import api, { getApiErrorMessage } from "../services/api";
import { conversationService } from "../services/conversationService";
import type {
  CompletionRequest,
  CompletionResponse,
  ConversationMessage,
  ConversationSummary,
} from "../types/api";

export function Playground() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [prompt, setPrompt] = useState("");
  const [generationMode, setGenerationMode] = useState<"automatic" | "manual">("manual");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [temperature, setTemperature] = useState(0.2);
  const [maxTokens, setMaxTokens] = useState(2048);
  const [enableEvaluation, setEnableEvaluation] = useState(false);
  const [referenceAnswer, setReferenceAnswer] = useState("");
  const [result, setResult] = useState<CompletionResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Continuous conversation state
  const [conversationId, setConversationId] = useState<string | null>(
    () => searchParams.get("c")
  );
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  const loadConversationsList = useCallback(async () => {
    try {
      const list = await conversationService.list();
      setConversations(list);
    } catch {
      // Non-blocking: history dropdown stays empty if fetch fails
    }
  }, []);

  const openConversation = useCallback(
    async (id: string) => {
      setLoadingHistory(true);
      setError("");
      try {
        const detail = await conversationService.get(id);
        setConversationId(detail.id);
        setMessages(detail.messages);
        setResult(null);
        setSearchParams({ c: detail.id }, { replace: true });
      } catch (err) {
        setError(getApiErrorMessage(err, "Unable to load conversation."));
        setConversationId(null);
        setMessages([]);
        setSearchParams({}, { replace: true });
      } finally {
        setLoadingHistory(false);
      }
    },
    [setSearchParams]
  );

  useEffect(() => {
    void loadConversationsList();
    const initialId = searchParams.get("c");
    if (initialId) {
      void openConversation(initialId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const startNewChat = () => {
    if (loading) return;
    setConversationId(null);
    setMessages([]);
    setResult(null);
    setError("");
    setPrompt("");
    setSearchParams({}, { replace: true });
  };

  const handleDeleteConversation = async () => {
    if (!conversationId || loading) return;
    try {
      await conversationService.remove(conversationId);
      startNewChat();
      await loadConversationsList();
    } catch (err) {
      setError(getApiErrorMessage(err, "Unable to delete conversation."));
    }
  };

  const runPrompt = async () => {
    if (loading) return;
    const trimmed = prompt.trim();
    if (!trimmed) {
      setError("Please enter a prompt.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const payload: CompletionRequest = {
        prompt: trimmed,
        ...(conversationId ? { conversation_id: conversationId } : {}),
        generation_mode: generationMode,
        ...(generationMode === "manual"
          ? { temperature, max_tokens: maxTokens }
          : {}),
        enable_evaluation: enableEvaluation,
        reference_answer: referenceAnswer.trim() || undefined,
      };

      const response = await api.post<CompletionResponse>("/completions", payload);
      const data = response.data;
      setResult(data);

      const activeId = data.conversation_id ?? conversationId;
      if (activeId) {
        setConversationId(activeId);
        setSearchParams({ c: activeId }, { replace: true });
      }

      const nowIso = new Date().toISOString();
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now(),
          role: "user",
          content: trimmed,
          created_at: nowIso,
        },
        {
          id: Date.now() + 1,
          role: "assistant",
          content: data.output || "The provider returned an empty response.",
          request_id: data.request_id,
          provider: data.provider,
          model: data.model,
          complexity: data.complexity,
          created_at: nowIso,
        },
      ]);

      setPrompt("");
      void loadConversationsList();
    } catch (err: unknown) {
      setError(
        getApiErrorMessage(err, "Unable to process the prompt."),
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        {/* Conversation Controls Bar */}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-slate-400" />
            <select
              id="conversation-history-select"
              aria-label="Conversation history"
              value={conversationId ?? ""}
              disabled={loading || loadingHistory}
              onChange={(e) => {
                const val = e.target.value;
                if (val) {
                  void openConversation(val);
                } else {
                  startNewChat();
                }
              }}
              className="max-w-xs rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 outline-none transition focus:border-indigo-500"
            >
              <option value="">Current / New Conversation</option>
              {conversations.map((conv) => (
                <option key={conv.id} value={conv.id}>
                  {conv.title} ({conv.message_count} msgs)
                </option>
              ))}
            </select>
            {conversationId && (
              <button
                type="button"
                onClick={() => void handleDeleteConversation()}
                disabled={loading}
                title="Delete conversation"
                className="inline-flex items-center rounded-lg border border-slate-200 bg-white p-1.5 text-slate-400 transition hover:border-red-200 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <button
            type="button"
            id="new-chat-btn"
            onClick={startNewChat}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 shadow-2xs transition hover:bg-slate-50 disabled:opacity-50"
          >
            <MessageSquarePlus className="h-3.5 w-3.5 text-indigo-600" />
            New Chat
          </button>
        </div>

        <div className="grid gap-6 xl:grid-cols-[1.2fr_0.8fr]">
          <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
            <label htmlFor="playground-prompt" className="text-sm font-medium text-slate-700">
              Your prompt
            </label>
            <textarea
              id="playground-prompt"
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void runPrompt();
                }
              }}
              className="mt-3 min-h-52 w-full rounded-xl border border-slate-200 bg-white p-4 text-base text-slate-900 outline-none transition focus:border-indigo-500"
              placeholder="Describe the task or ask a follow-up question... (Enter to send, Shift+Enter for new line)"
            />

            {/* Generation Settings Status Card */}
            <div className="mt-4 rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex items-center justify-between">
                <div>
                  <span className="text-sm font-semibold text-slate-900">Token Budget & Generation</span>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {generationMode === "manual"
                      ? `Full responses enabled (Cap: ${maxTokens} tokens)`
                      : "Automatic complexity-based settings (Simple capped at 128 tokens)"}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setGenerationMode("manual")}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                      generationMode === "manual"
                        ? "bg-indigo-600 text-white shadow-2xs"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    Full (2048)
                  </button>
                  <button
                    type="button"
                    onClick={() => setGenerationMode("automatic")}
                    className={`rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                      generationMode === "automatic"
                        ? "bg-indigo-600 text-white shadow-2xs"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    Auto
                  </button>
                </div>
              </div>
            </div>

            {/* Collapsible Advanced Settings */}
            <div className="mt-3">
              <button
                type="button"
                id="advanced-settings-toggle"
                onClick={() => setShowAdvanced((prev) => !prev)}
                className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100/80"
              >
                <span className="flex items-center gap-2">
                  <Sliders className="h-3.5 w-3.5 text-slate-500" />
                  Advanced Settings
                </span>
                <ChevronDown
                  className={`h-4 w-4 text-slate-400 transition-transform duration-200 ${
                    showAdvanced ? "rotate-180" : ""
                  }`}
                />
              </button>

              {showAdvanced && (
                <div
                  id="advanced-settings-panel"
                  className="mt-3 space-y-4 rounded-xl border border-slate-200 bg-white p-4"
                >
                  <div>
                    <label className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Generation Mode
                    </label>
                    <div className="mt-2 grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        id="btn-mode-automatic"
                        onClick={() => setGenerationMode("automatic")}
                        className={`rounded-lg py-2 text-xs font-medium transition ${
                          generationMode === "automatic"
                            ? "bg-indigo-600 text-white shadow-sm"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        Automatic
                      </button>
                      <button
                        type="button"
                        id="btn-mode-manual"
                        onClick={() => setGenerationMode("manual")}
                        className={`rounded-lg py-2 text-xs font-medium transition ${
                          generationMode === "manual"
                            ? "bg-indigo-600 text-white shadow-sm"
                            : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                        }`}
                      >
                        Manual
                      </button>
                    </div>
                  </div>

                  {generationMode === "automatic" ? (
                    <div className="rounded-lg border border-indigo-100 bg-indigo-50/60 p-3 text-xs text-indigo-900">
                      <p className="font-medium">Automatic Settings Active</p>
                      <p className="mt-1 text-slate-600">
                        Oracto automatically optimizes generation settings based on request complexity.
                      </p>
                    </div>
                  ) : (
                    <div className="grid gap-4 pt-1 md:grid-cols-2">
                      <label className="block rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                        <div className="mb-2 flex items-center justify-between">
                          <span className="font-medium">Temperature</span>
                          <span className="font-semibold text-slate-900">{temperature.toFixed(2)}</span>
                        </div>
                        <input
                          id="input-temperature"
                          type="range"
                          min="0"
                          max="1"
                          step="0.05"
                          value={temperature}
                          onChange={(event) => setTemperature(Number(event.target.value))}
                          className="w-full cursor-pointer accent-indigo-600"
                        />
                      </label>

                      <label className="block rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                        <div className="mb-2 flex items-center justify-between">
                          <span className="font-medium">Max tokens</span>
                          <span className="font-semibold text-slate-900">{maxTokens}</span>
                        </div>
                        <input
                          id="input-max-tokens"
                          type="number"
                          min="128"
                          max="16384"
                          step="128"
                          value={maxTokens}
                          onChange={(event) => setMaxTokens(Number(event.target.value) || 0)}
                          className="w-full rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-indigo-500"
                        />
                      </label>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* NLP Evaluation Settings Card */}
              <div className="mt-3 rounded-xl border border-slate-200 bg-white p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-indigo-600" />
                    <div>
                      <span className="text-sm font-semibold text-slate-900">NLP Evaluation</span>
                      <p className="text-xs text-slate-500">
                        Evaluate generated response against metrics & LLM judge
                      </p>
                    </div>
                  </div>
                  <label className="relative inline-flex items-center cursor-pointer">
                    <input
                      type="checkbox"
                      id="toggle-nlp-evaluation"
                      checked={enableEvaluation}
                      onChange={(e) => setEnableEvaluation(e.target.checked)}
                      className="sr-only peer"
                    />
                    <div className="w-9 h-5 bg-slate-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-slate-300 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-indigo-600"></div>
                  </label>
                </div>

                {enableEvaluation && (
                  <div className="mt-3 border-t border-slate-100 pt-3">
                    <label htmlFor="reference-answer-input" className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                      Reference Answer (Ground Truth) <span className="text-slate-400 font-normal lowercase">(optional)</span>
                    </label>
                    <textarea
                      id="reference-answer-input"
                      value={referenceAnswer}
                      onChange={(e) => setReferenceAnswer(e.target.value)}
                      rows={3}
                      placeholder="Enter known ground-truth answer for BLEU, ROUGE-1/2/L, METEOR & BERTScore. If omitted, judge-based evaluation will run instead."
                      className="w-full rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-900 outline-none transition focus:border-indigo-500 focus:bg-white"
                    />
                    <p className="mt-1 text-[11px] text-slate-500 flex items-center gap-1">
                      <Info className="h-3 w-3 text-indigo-500" />
                      Provides reference-based overlap metrics if provided, or judge-based evaluation if omitted.
                    </p>
                  </div>
                )}
              </div>

            <button
              id="run-with-oracto-btn"
              onClick={runPrompt}
              disabled={loading}
              className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? (
                <>
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                  Processing...
                </>
              ) : (
                <>
                  <Wand2 className="h-4 w-4" />
                  Run with Oracto
                </>
              )}
            </button>

            {error && (
              <div className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                <p>{error}</p>
                {(error.toLowerCase().includes("configure your api keys") ||
                  error.toLowerCase().includes("no eligible llm provider") ||
                  error.toLowerCase().includes("not configured")) && (
                  <p className="mt-2">
                    Configure your API keys to use this provider:{" "}
                    <Link
                      to="/api-keys"
                      className="font-semibold text-indigo-700 underline hover:text-indigo-800"
                    >
                      Go to API Keys →
                    </Link>
                  </p>
                )}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-semibold text-slate-900">Response</h3>
              <div className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-slate-500">
                <Gauge className="h-3.5 w-3.5" />
                Live
              </div>
            </div>

            <div className="mt-4 min-h-[300px] max-h-[520px] overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm leading-7 text-slate-700">
              {loadingHistory ? (
                <div className="flex h-full min-h-[260px] items-center justify-center gap-2 text-slate-400">
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                  Loading conversation...
                </div>
              ) : messages.length > 0 || loading ? (
                <div className="space-y-4">
                  {messages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`rounded-xl border p-3.5 ${
                        msg.role === "user"
                          ? "border-indigo-200 bg-indigo-50/70 text-slate-900"
                          : "border-slate-200 bg-white text-slate-800"
                      }`}
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-wider">
                        <span
                          className={
                            msg.role === "user" ? "text-indigo-700" : "text-slate-600"
                          }
                        >
                          {msg.role === "user" ? "You" : "ORACTO"}
                        </span>
                        {msg.role === "assistant" && msg.provider && (
                          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-medium lowercase text-slate-600">
                            {msg.provider} / {msg.model}
                            {msg.complexity ? ` · ${msg.complexity}` : ""}
                          </span>
                        )}
                      </div>
                      <div className="whitespace-pre-wrap">{msg.content}</div>
                    </div>
                  ))}
                  {loading && (
                    <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 text-xs font-medium text-slate-500">
                      <LoaderCircle className="h-4 w-4 animate-spin text-indigo-600" />
                      ORACTO is routing and generating a response...
                    </div>
                  )}
                  <div ref={messagesEndRef} />
                </div>
              ) : (
                <div className="flex h-full min-h-[260px] items-center justify-center text-center text-slate-400">
                  Awaiting a routed response from Oracto.
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {result && (
        <div className="space-y-6">
          {/* Offline / Demo / Local Recovery Metadata Banner */}
          {result.response_source && result.response_source !== "live_provider" && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-semibold">
                    Response source:{" "}
                    {result.response_source === "local_ollama"
                      ? `Local Ollama (${result.model})`
                      : "Local Knowledge Base"}
                  </span>
                  <span>
                    Response type:{" "}
                    {result.response_type === "local_model_generation"
                      ? "Local Model Generation"
                      : "Stored Reference Answer"}
                  </span>
                  <span>External API cost: $0.00</span>
                  <span>API required: No</span>
                </div>
                {result.knowledge_confidence != null && (
                  <span className="rounded-full border border-amber-300 bg-white px-2.5 py-0.5 font-semibold text-amber-800">
                    Match confidence: {(result.knowledge_confidence * 100).toFixed(1)}%
                    {result.knowledge_source_page ? ` · PDF p.${result.knowledge_source_page}` : ""}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Top Metrics Cards */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              {[
                { label: "Complexity", value: result.complexity, detail: `Confidence ${(result.confidence * 100).toFixed(1)}%` },
                { label: "Selected model", value: result.model, detail: `Provider: ${result.provider}` },
                { label: "Actual cost", value: result.actual_cost != null ? `$${result.actual_cost.toFixed(6)}` : "Unknown (pricing unverified)", detail: `Latency: ${result.latency_ms} ms` },
                { label: "Quality", value: result.quality_score !== null ? `${(result.quality_score * 100).toFixed(1)}%` : "N/A", detail: result.verification_status },
              ].map((item) => (
                <div key={item.label} className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">{item.label}</p>
                  <p className="mt-3 text-xl font-semibold capitalize text-slate-900">{item.value}</p>
                  <p className="mt-1 text-sm text-slate-500">{item.detail}</p>
                </div>
              ))}
            </div>
          </div>

          {/* Generation Settings Response Panel */}
          {result.generation_settings && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="mb-4 flex items-center justify-between">
                <h3 className="text-lg font-semibold text-slate-900">Generation Settings</h3>
                <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-xs font-medium capitalize text-indigo-700">
                  Mode: {result.generation_settings.mode}
                </span>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Mode</p>
                  <p className="mt-2 text-xl font-semibold capitalize text-slate-900">{result.generation_settings.mode}</p>
                  <p className="mt-1 text-xs text-slate-500">
                    {result.generation_settings.mode === "automatic"
                      ? "Complexity-optimized"
                      : "User override"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Complexity</p>
                  <p className="mt-2 text-xl font-semibold capitalize text-slate-900">{result.complexity}</p>
                  <p className="mt-1 text-xs text-slate-500">Classification tier {result.required_tier}</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Temperature</p>
                  <p className="mt-2 text-xl font-semibold text-slate-900">
                    {result.generation_settings.temperature.toFixed(2)}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">Sampling randomness</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">Max Tokens</p>
                  <p className="mt-2 text-xl font-semibold text-slate-900">{result.generation_settings.max_tokens}</p>
                  <p className="mt-1 text-xs text-slate-500">Response token ceiling</p>
                </div>
              </div>
            </div>
          )}

          {/* Execution Trace */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h3 className="text-lg font-semibold text-slate-900">Execution trace</h3>
            <div className="mt-6">
              {[
                { step: "1", label: "Prompt", detail: prompt.trim() || "Request captured" },
                { step: "2", label: "Complexity Analysis", detail: `${result.complexity.toUpperCase()} • ${(result.confidence * 100).toFixed(1)}% confidence` },
                {
                  step: "3",
                  label: "Automatic Generation Settings",
                  detail: `${result.generation_settings?.mode === "automatic" ? "Automatic" : "Manual"} • Temp: ${result.generation_settings?.temperature?.toFixed(2)} • Max tokens: ${result.generation_settings?.max_tokens}`,
                },
                { step: "4", label: "Intelligent Model Routing", detail: `${result.provider} • ${result.model} • Tier ${result.quality_tier}` },
                { step: "5", label: "LLM Generation", detail: `${result.output.length} chars • ${result.latency_ms} ms • ${result.actual_cost != null ? `$${result.actual_cost.toFixed(6)}` : "Cost unknown"}` },
                { step: "6", label: "Quality Verification", detail: `${((result.quality_score ?? 0) * 100).toFixed(1)}% • ${result.verification_status}` },
                { step: "7", label: "Escalation", detail: result.escalated ? "Escalated" : "Not escalated" },
              ].map((entry, index) => (
                <div key={entry.step} className="flex gap-4">
                  <div className="flex flex-col items-center">
                    <div className="flex h-9 w-9 items-center justify-center rounded-full bg-indigo-100 text-sm font-semibold text-indigo-700">
                      {entry.step}
                    </div>
                    {index < 6 && <ArrowDown className="my-2 h-4 w-4 text-slate-300" />}
                  </div>
                  <div className="flex-1 rounded-xl border border-slate-200 bg-slate-50 p-3">
                    <p className="text-sm font-semibold text-slate-900">{entry.label}</p>
                    <p className="mt-1 text-sm text-slate-600">{entry.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* NLP Metrics Panel */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="mb-4 flex flex-wrap items-center gap-3">
              <h3 className="text-lg font-semibold text-slate-900">NLP Metrics</h3>
              <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[10px] font-medium text-amber-700">
                BLEU · ROUGE-L · Hallucination need reference answer · Perplexity evaluated by DistilGPT-2
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              {[
                {
                  icon: Clock,
                  label: "Inference Time",
                  value: `${result.inference_time_ms ?? result.latency_ms} ms`,
                  status: "evaluated" as const,
                  note: "Provider generation time",
                },
                {
                  icon: BarChart2,
                  label: "BLEU Score",
                  value: result.bleu_score != null ? `${(result.bleu_score * 100).toFixed(1)}%` : null,
                  status: result.bleu_score != null ? "evaluated" as const : "not_evaluated" as const,
                  good: result.bleu_score != null ? result.bleu_score >= 0.5 : null,
                  note: "Requires reference answer",
                },
                {
                  icon: Activity,
                  label: "Perplexity",
                  value: result.perplexity_score != null ? result.perplexity_score.toFixed(2) : null,
                  status: result.perplexity_score != null ? ("evaluated" as const) : ("not_evaluated" as const),
                  good: result.perplexity_score != null ? result.perplexity_score < 100 : null,
                  note: "Scorer: DistilGPT-2 (local)",
                },
                {
                  icon: AlertTriangle,
                  label: "Hallucination",
                  value: result.hallucination_rate != null ? `${(result.hallucination_rate * 100).toFixed(1)}%` : null,
                  status: result.hallucination_rate != null ? "evaluated" as const : "not_evaluated" as const,
                  good: result.hallucination_rate != null ? result.hallucination_rate <= 0.2 : null,
                  note: "Requires reference answer",
                },
                {
                  icon: TrendingUp,
                  label: "ROUGE-L",
                  value: result.rouge_score != null ? `${(result.rouge_score * 100).toFixed(1)}%` : null,
                  status: result.rouge_score != null ? "evaluated" as const : "not_evaluated" as const,
                  good: result.rouge_score != null ? result.rouge_score >= 0.5 : null,
                  note: "Requires reference answer",
                },
              ].map(({ icon: Icon, label, value, status, good, note }) => (
                <div key={label} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                  <div className="flex items-center gap-2 mb-2">
                    <Icon className="h-4 w-4 text-slate-400" />
                    <p className="text-xs font-medium uppercase tracking-[0.12em] text-slate-500">{label}</p>
                  </div>
                  <p className={`text-lg font-semibold ${status === "evaluated" ? "text-slate-900" : "text-slate-400 italic"}`}>
                    {status === "not_evaluated" ? "Not Evaluated" : (value ?? "—")}
                  </p>
                  {status === "evaluated" && good !== null && good !== undefined && (
                    <span className={`mt-1.5 inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      good ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                           : "bg-rose-50 text-rose-700 border border-rose-200"
                    }`}>
                      {good ? "Good" : "Review"}
                    </span>
                  )}
                  {status !== "evaluated" && (
                    <span className="mt-1.5 inline-block rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[10px] text-slate-500">
                      {note}
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Comprehensive NLP Evaluation (Module 2 Integration) */}
          {result.evaluation && (
            <div className="rounded-2xl border border-indigo-100 bg-white p-6 shadow-sm">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                    <Sparkles className="h-4 w-4" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">NLP Evaluation Suite</h3>
                    <p className="text-xs text-slate-500">
                      Standardized metrics & qualitative dimension analysis
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
                    <ShieldCheck className="h-3.5 w-3.5 text-indigo-500" />
                    Judge: {result.evaluation.judge_metrics.judge_model}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
                    Method: {result.evaluation.judge_metrics.scoring_method === "llm_judge" ? "LLM Judge" : "Rubric Fallback"}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
                    <Clock className="h-3 w-3 text-slate-400" />
                    {result.evaluation.evaluation_time_ms} ms
                  </span>
                </div>
              </div>

              {/* Reference-Based Metrics (0.0 - 1.0) */}
              <div className="mb-6">
                <div className="mb-3 flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                    <Scale className="h-3.5 w-3.5 text-indigo-600" />
                    Reference-Based Metrics (0.00 – 1.00 scale)
                  </h4>
                  {result.evaluation.has_reference ? (
                    <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                      <CheckCircle2 className="h-3 w-3" />
                      Evaluated against Ground Truth
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700">
                      <Info className="h-3 w-3" />
                      No Reference Answer (Metrics Omitted)
                    </span>
                  )}
                </div>

                {result.evaluation.has_reference && result.evaluation.reference_metrics ? (
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                    {[
                      { name: "BLEU", val: result.evaluation.reference_metrics.bleu, desc: "BLEU-4 n-gram precision" },
                      { name: "ROUGE-1", val: result.evaluation.reference_metrics.rouge_1, desc: "Unigram overlap F1" },
                      { name: "ROUGE-2", val: result.evaluation.reference_metrics.rouge_2, desc: "Bigram overlap F1" },
                      { name: "ROUGE-L", val: result.evaluation.reference_metrics.rouge_l, desc: "LCS sequence F1" },
                      { name: "METEOR", val: result.evaluation.reference_metrics.meteor, desc: "Harmonic recall penalty" },
                      { name: "BERTScore", val: result.evaluation.reference_metrics.bert_score, desc: "Embedding cosine alignment" },
                    ].map((m) => (
                      <div key={m.name} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-medium text-slate-600">{m.name}</span>
                          <span className="text-sm font-bold text-slate-900">
                            {m.val != null ? m.val.toFixed(3) : "—"}
                          </span>
                        </div>
                        <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                          <div
                            className="h-full rounded-full bg-indigo-600 transition-all duration-300"
                            style={{ width: `${Math.round((m.val ?? 0) * 100)}%` }}
                          />
                        </div>
                        <p className="mt-1.5 text-[10px] text-slate-400 truncate">{m.desc}</p>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs text-slate-600 flex items-start gap-2">
                    <Info className="h-4 w-4 text-indigo-500 mt-0.5 shrink-0" />
                    <div>
                      <p className="font-medium text-slate-800">Ground-truth reference answer was not provided.</p>
                      <p className="mt-0.5 text-slate-500">
                        In accordance with evaluation principles, reference-based metrics (BLEU, ROUGE-1/2/L, METEOR, BERTScore) are strictly omitted rather than fabricated. Qualitative evaluation has been generated by the evaluator below.
                      </p>
                    </div>
                  </div>
                )}
              </div>

              {/* Judge-Based Qualitative Dimensions (0.0 - 1.0) */}
              <div>
                <div className="mb-3 flex items-center justify-between">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-600 flex items-center gap-1.5">
                    <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                    Judge-Based Qualitative Dimensions (0.00 – 1.00 scale)
                  </h4>
                  <span className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
                    Overall Quality: {(result.evaluation.judge_metrics.overall * 100).toFixed(1)}%
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                  {[
                    { label: "Factuality", score: result.evaluation.judge_metrics.factuality, desc: "Truthfulness & fidelity" },
                    { label: "Relevance", score: result.evaluation.judge_metrics.relevance, desc: "Prompt intent alignment" },
                    { label: "Coherence", score: result.evaluation.judge_metrics.coherence, desc: "Logical structure & flow" },
                    { label: "Fluency", score: result.evaluation.judge_metrics.fluency, desc: "Grammar & natural tone" },
                    { label: "Completeness", score: result.evaluation.judge_metrics.completeness, desc: "Constraint coverage" },
                  ].map((dim) => (
                    <div key={dim.label} className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-medium text-slate-600">{dim.label}</span>
                        <span className="text-sm font-bold text-slate-900">{dim.score.toFixed(2)}</span>
                      </div>
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                        <div
                          className="h-full rounded-full bg-emerald-500 transition-all duration-300"
                          style={{ width: `${Math.round(dim.score * 100)}%` }}
                        />
                      </div>
                      <p className="mt-1.5 text-[10px] text-slate-400">{dim.desc}</p>
                    </div>
                  ))}
                </div>

                {result.evaluation.judge_metrics.reasoning && (
                  <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs text-slate-600">
                    <span className="font-semibold text-slate-800">Evaluator Critique: </span>
                    {result.evaluation.judge_metrics.reasoning}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Quality Dimensions */}
          {result.quality && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h3 className="text-lg font-semibold text-slate-900">Quality dimensions</h3>
              <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
                {Object.entries(result.quality.dimensions).map(([dimension, score]) => (
                  <div key={dimension} className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                    <p className="text-xs font-medium uppercase tracking-[0.14em] text-slate-500">
                      {dimension.replaceAll("_", " ")}
                    </p>
                    <p className="mt-2 text-2xl font-semibold text-slate-900">
                      {(score * 100).toFixed(0)}%
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
