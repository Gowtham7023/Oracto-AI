import { Info, type LucideIcon } from "lucide-react";

type BadgeVariant = "positive" | "negative" | "neutral" | "warning" | "info";

interface NlpMetricCardProps {
  label: string;
  value: string | number;
  subtitle?: string;
  icon?: LucideIcon;
  badge?: {
    text: string;
    variant?: BadgeVariant;
  };
  /** Status: "evaluated" | "not_evaluated" | "failed" | "not_supported" */
  status?: "evaluated" | "not_evaluated" | "failed" | "not_supported";
  tooltip?: string;
  bottomMessage?: string;
}

const badgeColors: Record<BadgeVariant, string> = {
  positive: "bg-emerald-50 text-emerald-700 border-emerald-200",
  negative: "bg-rose-50 text-rose-700 border-rose-200",
  warning:  "bg-amber-50  text-amber-700  border-amber-200",
  neutral:  "bg-slate-100 text-slate-500  border-slate-200",
  info:     "bg-indigo-50 text-indigo-600 border-indigo-200",
};

export function NlpMetricCard({
  label,
  value,
  subtitle,
  icon: Icon,
  badge,
  status,
  tooltip,
  bottomMessage,
}: NlpMetricCardProps) {
  const isEvaluated   = status === "evaluated";
  const isFailed      = status === "failed";
  const isNotEval     = status === "not_evaluated";
  const isNotSupported = status === "not_supported";

  return (
    <div
      className="flex flex-col rounded-xl border border-slate-200 bg-white p-5 shadow-xs hover:border-slate-300 transition-all min-h-[9.5rem] relative group/card"
      title={tooltip}
    >
      {/* ── Header: label + icon ── */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 leading-tight">
            {label}
          </p>
          {tooltip && (
            <div className="relative group/tip cursor-help">
              <Info className="h-3 w-3 text-slate-400 hover:text-slate-600" />
              <div className="absolute left-1/2 -translate-x-1/2 bottom-full mb-2 hidden w-56 rounded-lg bg-slate-800 p-2 text-[10px] text-white shadow-lg z-20 group-hover/tip:block leading-snug">
                {tooltip}
              </div>
            </div>
          )}
        </div>
        {Icon && (
          <div className="flex-shrink-0 flex h-8 w-8 items-center justify-center rounded-lg bg-slate-50 text-slate-500 ring-1 ring-slate-100">
            <Icon className="h-4 w-4" />
          </div>
        )}
      </div>

      {/* ── Value ── */}
      <div className="mt-3 flex-1">
        {isEvaluated ? (
          <p className="text-2xl font-bold tracking-tight text-slate-900 leading-none">
            {value}
          </p>
        ) : (
          <p
            className={`text-sm font-semibold leading-snug ${
              isFailed
                ? "text-rose-600 italic"
                : isNotSupported
                ? "text-slate-400 italic"
                : "text-slate-500 italic"
            }`}
          >
            {value}
          </p>
        )}
      </div>

      {/* ── Badge (always on its own row, never overlaps value) ── */}
      {badge && (
        <div className="mt-2">
          <span
            className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold leading-tight ${
              badgeColors[badge.variant ?? "neutral"]
            }`}
          >
            {badge.text}
          </span>
        </div>
      )}

      {/* ── Subtitle ── */}
      {subtitle && (
        <p className="mt-2 text-[11px] text-slate-400 leading-relaxed">
          {subtitle}
        </p>
      )}

      {/* ── Bottom status strip for not-evaluated / failed / custom message ── */}
      {(isNotEval || isFailed || isNotSupported || bottomMessage) && (
        <div
          className={`mt-3 -mx-5 -mb-5 px-4 py-2 rounded-b-xl text-[10px] font-medium text-center ${
            isFailed
              ? "bg-rose-50 text-rose-600 border-t border-rose-100"
              : isNotSupported
              ? "bg-slate-50 text-slate-400 border-t border-slate-100"
              : bottomMessage
              ? "bg-slate-50/80 text-slate-500 border-t border-slate-100"
              : "bg-amber-50/60 text-amber-600 border-t border-amber-100"
          }`}
        >
          {bottomMessage || (isFailed ? "Evaluation failed" : "Not evaluated")}
        </div>
      )}
    </div>
  );
}
