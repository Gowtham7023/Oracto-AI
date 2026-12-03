import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  HelpCircle,
  KeyRound,
  Loader2,
  PlugZap,
  Save,
  ShieldCheck,
  Trash2,
} from "lucide-react";

import { LoadingState } from "../components/LoadingState";
import { getApiErrorMessage } from "../services/api";
import { apiKeysService } from "../services/apiKeysService";
import type { ApiKeyProvider, ApiKeyStatus } from "../types/api";

type ProviderSetupGuide = {
  docsUrl: string;
  keyLabel: string;
  keyPlaceholder: string;
  steps: string[];
};

const SETUP_GUIDES: Record<ApiKeyProvider, ProviderSetupGuide> = {
  ollama: {
    docsUrl: "https://ollama.com/settings/keys",
    keyLabel: "Ollama Cloud API Key",
    keyPlaceholder: "Enter your Ollama Cloud API key",
    steps: [
      "Sign in at ollama.com and open Settings → API Keys.",
      "Create a new API key and paste it above.",
      "Leave Base URL as https://ollama.com for Ollama Cloud (or enter your self-hosted endpoint).",
    ],
  },
  groq: {
    docsUrl: "https://console.groq.com/keys",
    keyLabel: "Groq API Key",
    keyPlaceholder: "gsk_...",
    steps: [
      "Sign in to the Groq Cloud Console (console.groq.com).",
      "Navigate to API Keys → Create API Key.",
      "Copy the gsk_... key and save it here (used as Tier 1 secondary fallback).",
    ],
  },
  gemini: {
    docsUrl: "https://aistudio.google.com/apikey",
    keyLabel: "Google Gemini API Key",
    keyPlaceholder: "AIza...",
    steps: [
      "Open Google AI Studio (aistudio.google.com/apikey).",
      "Click Create API key and select a Google Cloud project.",
      "Paste the AIza... key above (used for Tier 2 routing and optional LLM quality judge).",
    ],
  },
  openai: {
    docsUrl: "https://platform.openai.com/api-keys",
    keyLabel: "OpenAI API Key",
    keyPlaceholder: "sk-...",
    steps: [
      "Log in to platform.openai.com and open API Keys.",
      "Click Create new secret key.",
      "Paste the sk-... key above (used as Tier 2 secondary fallback).",
    ],
  },
  claude: {
    docsUrl: "https://console.anthropic.com/settings/keys",
    keyLabel: "Anthropic Claude API Key",
    keyPlaceholder: "sk-ant-...",
    steps: [
      "Open console.anthropic.com → Settings → API Keys.",
      "Create a key and ensure billing credits are active.",
      "Paste the sk-ant-... key above (used for Tier 3 complex reasoning).",
    ],
  },
  cloudflare: {
    docsUrl: "https://dash.cloudflare.com/profile/api-tokens",
    keyLabel: "Cloudflare Workers AI API Token",
    keyPlaceholder: "Enter Cloudflare Workers AI token",
    steps: [
      "Open the Cloudflare Dashboard and copy your Account ID from the Workers & Pages overview.",
      "Go to My Profile → API Tokens → Create Token using the Workers AI template.",
      "Enter both your Account ID and API Token above (used as Tier 3 secondary fallback).",
    ],
  },
};

function statusBadge(item: ApiKeyStatus) {
  if (!item.is_configured) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
        Not Configured
      </span>
    );
  }
  if (item.source === "env") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-xs font-medium text-sky-700">
        Server Env Active
      </span>
    );
  }
  if (item.connection_status === "connected") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
        <CheckCircle2 className="h-3.5 w-3.5" />
        Connected
      </span>
    );
  }
  if (item.connection_status === "failed") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-red-200 bg-red-50 px-2.5 py-0.5 text-xs font-medium text-red-700">
        <AlertCircle className="h-3.5 w-3.5" />
        Connection Failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700">
      Saved (Untested)
    </span>
  );
}

export function ApiKeys() {
  const [items, setItems] = useState<ApiKeyStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState("");

  // Per-provider form & UI state
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [accountInputs, setAccountInputs] = useState<Record<string, string>>({});
  const [baseUrlInputs, setBaseUrlInputs] = useState<Record<string, string>>({});
  const [showKey, setShowKey] = useState<Record<string, boolean>>({});
  const [openGuide, setOpenGuide] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState<Record<string, boolean>>({});
  const [testing, setTesting] = useState<Record<string, boolean>>({});
  const [deleting, setDeleting] = useState<Record<string, boolean>>({});
  const [feedback, setFeedback] = useState<
    Record<string, { type: "success" | "error"; message: string }>
  >({});

  const fetchKeys = useCallback(async () => {
    setPageError("");
    try {
      const data = await apiKeysService.listKeys();
      setItems(data);
      setBaseUrlInputs((prev) => {
        const next = { ...prev };
        for (const item of data) {
          if (item.provider === "ollama" && item.base_url && !next.ollama) {
            next.ollama = item.base_url;
          }
        }
        return next;
      });
    } catch (err) {
      setPageError(getApiErrorMessage(err, "Failed to load API keys."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchKeys();
  }, [fetchKeys]);

  const handleSave = async (provider: ApiKeyProvider) => {
    const apiKey = (keyInputs[provider] ?? "").trim();
    const accountId = (accountInputs[provider] ?? "").trim();
    const baseUrl = (baseUrlInputs[provider] ?? "").trim();

    if (!apiKey) {
      setFeedback((prev) => ({
        ...prev,
        [provider]: { type: "error", message: "Please enter an API key before saving." },
      }));
      return;
    }
    if (provider === "cloudflare" && !accountId) {
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: "error",
          message: "Cloudflare Workers AI requires an Account ID.",
        },
      }));
      return;
    }

    setSaving((prev) => ({ ...prev, [provider]: true }));
    setFeedback((prev) => {
      const next = { ...prev };
      delete next[provider];
      return next;
    });

    try {
      const updated = await apiKeysService.saveKey(provider, {
        api_key: apiKey,
        account_id: provider === "cloudflare" ? accountId : undefined,
        base_url: provider === "ollama" && baseUrl ? baseUrl : undefined,
      });
      setItems((prev) => prev.map((it) => (it.provider === provider ? updated : it)));
      // Clear sensitive inputs after saving
      setKeyInputs((prev) => ({ ...prev, [provider]: "" }));
      setAccountInputs((prev) => ({ ...prev, [provider]: "" }));
      setShowKey((prev) => ({ ...prev, [provider]: false }));
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: "success",
          message: "API key encrypted and saved. Click Test Connection to verify.",
        },
      }));
    } catch (err) {
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: "error",
          message: getApiErrorMessage(err, "Failed to save API key."),
        },
      }));
    } finally {
      setSaving((prev) => ({ ...prev, [provider]: false }));
    }
  };

  const handleTest = async (provider: ApiKeyProvider) => {
    const rawKey = (keyInputs[provider] ?? "").trim();
    const rawAccount = (accountInputs[provider] ?? "").trim();
    const rawBaseUrl = (baseUrlInputs[provider] ?? "").trim();

    setTesting((prev) => ({ ...prev, [provider]: true }));
    setFeedback((prev) => {
      const next = { ...prev };
      delete next[provider];
      return next;
    });

    try {
      const res = await apiKeysService.testConnection(
        provider,
        rawKey
          ? {
              api_key: rawKey,
              account_id: provider === "cloudflare" ? rawAccount : undefined,
              base_url: provider === "ollama" && rawBaseUrl ? rawBaseUrl : undefined,
            }
          : undefined
      );
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: res.success ? "success" : "error",
          message: res.message,
        },
      }));
      await fetchKeys();
    } catch (err) {
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: "error",
          message: getApiErrorMessage(err, "Connection test failed."),
        },
      }));
    } finally {
      setTesting((prev) => ({ ...prev, [provider]: false }));
    }
  };

  const handleDelete = async (provider: ApiKeyProvider) => {
    setDeleting((prev) => ({ ...prev, [provider]: true }));
    setFeedback((prev) => {
      const next = { ...prev };
      delete next[provider];
      return next;
    });

    try {
      await apiKeysService.deleteKey(provider);
      setKeyInputs((prev) => ({ ...prev, [provider]: "" }));
      setAccountInputs((prev) => ({ ...prev, [provider]: "" }));
      setFeedback((prev) => ({
        ...prev,
        [provider]: { type: "success", message: "Saved API key deleted." },
      }));
      await fetchKeys();
    } catch (err) {
      setFeedback((prev) => ({
        ...prev,
        [provider]: {
          type: "error",
          message: getApiErrorMessage(err, "Failed to delete API key."),
        },
      }));
    } finally {
      setDeleting((prev) => ({ ...prev, [provider]: false }));
    }
  };

  if (loading) {
    return <LoadingState message="Loading your encrypted API key vault..." />;
  }

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600 ring-1 ring-indigo-100">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                Bring Your Own API Key (BYOK)
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Your provider credentials are encrypted at rest and strictly isolated to your
                account. Keys are never exposed in browser storage, logs, or API responses.
              </p>
            </div>
          </div>
          <div className="inline-flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700">
            <ShieldCheck className="h-4 w-4" />
            Encrypted at Rest (Fernet)
          </div>
        </div>
      </div>

      {pageError && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {pageError}
        </div>
      )}

      {/* Provider Cards Grid */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {items.map((item) => {
          const guide = SETUP_GUIDES[item.provider];
          const fb = feedback[item.provider];
          const isVisible = !!showKey[item.provider];
          const isGuideOpen = !!openGuide[item.provider];
          const isBusy =
            !!saving[item.provider] || !!testing[item.provider] || !!deleting[item.provider];

          return (
            <div
              key={item.provider}
              className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
            >
              <div>
                {/* Card Header */}
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-semibold text-slate-900">
                        {item.display_name}
                      </h3>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                        Tier {item.tier}
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">
                      Model: <code className="font-mono text-slate-700">{item.model_id}</code>
                    </p>
                  </div>
                  {statusBadge(item)}
                </div>

                {/* Saved Masked Key Summary */}
                {item.is_configured && (
                  <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        Stored key:{" "}
                        <code className="font-mono font-semibold text-slate-800">
                          {item.masked_key || "****"}
                        </code>
                      </span>
                      {item.masked_account_id && (
                        <span>
                          Account ID:{" "}
                          <code className="font-mono font-semibold text-slate-800">
                            {item.masked_account_id}
                          </code>
                        </span>
                      )}
                    </div>
                    {item.last_error && item.connection_status === "failed" && (
                      <p className="mt-1.5 text-red-600">Last error: {item.last_error}</p>
                    )}
                  </div>
                )}

                {/* Inputs */}
                <div className="mt-4 space-y-3">
                  {item.provider === "cloudflare" && (
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">
                        Cloudflare Account ID
                      </label>
                      <input
                        type="text"
                        autoComplete="off"
                        value={accountInputs[item.provider] ?? ""}
                        onChange={(e) =>
                          setAccountInputs((prev) => ({
                            ...prev,
                            [item.provider]: e.target.value,
                          }))
                        }
                        placeholder={
                          item.source === "user" && item.masked_account_id
                            ? `Saved (${item.masked_account_id}) — enter new ID to update`
                            : "Enter Cloudflare Account ID"
                        }
                        className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
                      />
                    </div>
                  )}

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">
                      {guide.keyLabel}
                    </label>
                    <div className="relative">
                      <input
                        type={isVisible ? "text" : "password"}
                        autoComplete="new-password"
                        value={keyInputs[item.provider] ?? ""}
                        onChange={(e) =>
                          setKeyInputs((prev) => ({
                            ...prev,
                            [item.provider]: e.target.value,
                          }))
                        }
                        placeholder={
                          item.source === "user" && item.masked_key
                            ? `Saved (${item.masked_key}) — enter new key to update`
                            : guide.keyPlaceholder
                        }
                        className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-3 pr-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setShowKey((prev) => ({
                            ...prev,
                            [item.provider]: !prev[item.provider],
                          }))
                        }
                        aria-label={isVisible ? "Hide API key" : "Show API key"}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
                      >
                        {isVisible ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                      </button>
                    </div>
                  </div>

                  {item.provider === "ollama" && (
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">
                        Base URL (optional)
                      </label>
                      <input
                        type="url"
                        value={baseUrlInputs.ollama ?? ""}
                        onChange={(e) =>
                          setBaseUrlInputs((prev) => ({ ...prev, ollama: e.target.value }))
                        }
                        placeholder="https://ollama.com"
                        className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
                      />
                    </div>
                  )}
                </div>

                {/* Inline Feedback */}
                {fb && (
                  <div
                    className={`mt-3 rounded-xl border px-3 py-2 text-xs ${
                      fb.type === "success"
                        ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                        : "border-red-200 bg-red-50 text-red-700"
                    }`}
                  >
                    {fb.message}
                  </div>
                )}
              </div>

              {/* Actions & Setup Guide */}
              <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleSave(item.provider)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {saving[item.provider] ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Save className="h-3.5 w-3.5" />
                    )}
                    {item.source === "user" ? "Update Key" : "Save Key"}
                  </button>

                  <button
                    type="button"
                    disabled={isBusy || (!item.is_configured && !(keyInputs[item.provider] ?? "").trim())}
                    onClick={() => void handleTest(item.provider)}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
                  >
                    {testing[item.provider] ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <PlugZap className="h-3.5 w-3.5 text-indigo-600" />
                    )}
                    Test Connection
                  </button>

                  {item.source === "user" && (
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => void handleDelete(item.provider)}
                      className="ml-auto inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
                    >
                      {deleting[item.provider] ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                      Delete
                    </button>
                  )}
                </div>

                {/* Collapsible Setup Instructions */}
                <div>
                  <button
                    type="button"
                    onClick={() =>
                      setOpenGuide((prev) => ({
                        ...prev,
                        [item.provider]: !prev[item.provider],
                      }))
                    }
                    className="flex w-full items-center justify-between text-xs font-medium text-slate-500 hover:text-slate-700"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <HelpCircle className="h-3.5 w-3.5" />
                      Setup instructions
                    </span>
                    {isGuideOpen ? (
                      <ChevronUp className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronDown className="h-3.5 w-3.5" />
                    )}
                  </button>

                  {isGuideOpen && (
                    <div className="mt-2 rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs text-slate-600">
                      <ol className="list-decimal space-y-1 pl-4">
                        {guide.steps.map((step, i) => (
                          <li key={i}>{step}</li>
                        ))}
                      </ol>
                      <a
                        href={guide.docsUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-2 inline-block font-medium text-indigo-600 hover:underline"
                      >
                        Open {item.display_name} Console →
                      </a>
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
