import { Link } from "react-router-dom";
import { ArrowLeft, Compass, Sparkles } from "lucide-react";

export function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#F8FAFC] px-4 py-12 sm:px-6 lg:px-8">
      {/* Brand Header */}
      <div className="mb-8 flex flex-col items-center text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600 shadow-sm ring-1 ring-indigo-200/60">
          <Sparkles className="h-6 w-6" />
        </div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          ORACTO
        </h1>
        <p className="mt-1 text-xs uppercase tracking-[0.2em] text-slate-500">
          AI Cost Autopilot
        </p>
      </div>

      {/* 404 Card */}
      <div className="w-full max-w-md rounded-2xl border border-slate-200/90 bg-white p-7 text-center shadow-xl shadow-slate-200/50 sm:p-9">
        <div className="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-100 text-slate-500 ring-1 ring-slate-200/60">
          <Compass className="h-7 w-7 text-indigo-600" />
        </div>

        <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 mb-1">
          404 Error
        </p>
        <h2 className="text-xl font-semibold tracking-tight text-slate-900">
          Page not found
        </h2>
        <p className="mt-2 text-sm text-slate-500 leading-relaxed">
          The page you requested doesn&apos;t exist or may have been moved.
        </p>

        <div className="mt-7 flex flex-col gap-3">
          <Link
            to="/dashboard"
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:bg-indigo-700 active:bg-indigo-800 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Return to Dashboard</span>
          </Link>
          <Link
            to="/login"
            className="flex w-full items-center justify-center rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-medium text-slate-600 shadow-sm transition hover:bg-slate-50 hover:text-slate-900"
          >
            Go to Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}

export default NotFound;
