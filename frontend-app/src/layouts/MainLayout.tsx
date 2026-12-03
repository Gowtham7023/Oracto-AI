import {
  BarChart3,
  Bell,
  Database,
  KeyRound,
  LayoutDashboard,
  LogOut,
  MessageSquareText,
  Route,
  Settings2,
  ShieldCheck,
  Sparkles,
  Waypoints,
  type LucideIcon,
} from "lucide-react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../context/AuthContext";

type NavigationItem = {
  name: string;
  path: string;
  icon: LucideIcon;
};

const navigationGroups: { label: string; items: NavigationItem[] }[] = [
  {
    label: "Overview",
    items: [{ name: "Dashboard", path: "/dashboard", icon: LayoutDashboard }],
  },
  {
    label: "Workspace",
    items: [
      { name: "Playground", path: "/playground", icon: MessageSquareText },
      { name: "Requests", path: "/requests", icon: Database },
      { name: "Models", path: "/models", icon: Waypoints },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { name: "Routing", path: "/routing", icon: Route },
      { name: "Quality", path: "/quality", icon: ShieldCheck },
      { name: "Evaluation", path: "/evaluation", icon: Sparkles },
      { name: "Analytics", path: "/analytics", icon: BarChart3 },
    ],
  },
  {
    label: "System",
    items: [
      { name: "API Keys", path: "/api-keys", icon: KeyRound },
      { name: "Settings", path: "/settings", icon: Settings2 },
    ],
  },
];

const pageMeta: Record<string, { title: string; subtitle: string }> = {
  "/dashboard": {
    title: "Dashboard",
    subtitle: "Monitor routing, cost efficiency, and model performance.",
  },
  "/playground": {
    title: "LLM Playground",
    subtitle: "Test Oracto's intelligent routing with real prompts.",
  },
  "/requests": {
    title: "Requests",
    subtitle: "Inspect request history and routing outcomes.",
  },
  "/models": {
    title: "Models",
    subtitle: "View configured LLM providers and capabilities.",
  },
  "/routing": {
    title: "Intelligent Routing",
    subtitle: "Understand how Oracto selects the best provider.",
  },
  "/quality": {
    title: "Quality Intelligence",
    subtitle: "Track verification quality and escalation outcomes.",
  },
  "/evaluation": {
    title: "NLP Evaluation",
    subtitle: "Benchmark models, manage datasets, and analyze NLP metric performance.",
  },
  "/analytics": {
    title: "Analytics",
    subtitle: "Explore cost, routing, quality, and classifier performance.",
  },
  "/api-keys": {
    title: "API Keys",
    subtitle: "Securely manage your own provider API keys (BYOK).",
  },
  "/settings": {
    title: "Settings",
    subtitle: "Manage system configuration and platform preferences.",
  },
};

export function MainLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  const currentMeta = pageMeta[location.pathname] ?? {
    title: "Dashboard",
    subtitle: "AI Cost Autopilot",
  };

  const displayName = user?.full_name?.trim() || user?.email || "User";
  const userInitial = displayName.charAt(0).toUpperCase();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-slate-900">
      {/* Sidebar */}
      <aside className="w-full max-w-[280px] border-r border-slate-200 bg-white flex flex-col">
        <div className="flex flex-1 flex-col p-5 overflow-y-auto">
          {/* Logo & Brand */}
          <div className="mb-8 flex items-center gap-3 px-2">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600 shadow-sm ring-1 ring-indigo-100">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <p className="text-2xl font-semibold tracking-tight">ORACTO</p>
              <p className="text-[11px] uppercase tracking-[0.18em] text-slate-500">
                AI Cost Autopilot
              </p>
            </div>
          </div>

          {/* Navigation Links */}
          <nav className="space-y-6 flex-1">
            {navigationGroups.map((group) => (
              <div key={group.label}>
                <p className="mb-2 px-3 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">
                  {group.label}
                </p>
                <div className="space-y-1.5">
                  {group.items.map(({ name, path, icon: Icon }) => (
                    <NavLink
                      key={path}
                      to={path}
                      className={({ isActive }) =>
                        `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                          isActive
                            ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-100"
                            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                        }`
                      }
                    >
                      {({ isActive }) => (
                        <>
                          <span
                            className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                              isActive
                                ? "bg-indigo-100 text-indigo-700"
                                : "bg-slate-100 text-slate-500"
                            }`}
                          >
                            <Icon className="h-4 w-4" />
                          </span>
                          <span>{name}</span>
                        </>
                      )}
                    </NavLink>
                  ))}
                </div>
              </div>
            ))}
          </nav>

          {/* Sidebar Footer User Card */}
          {user && (
            <div className="mt-6 pt-4 border-t border-slate-100">
              <div className="flex items-center justify-between rounded-xl bg-slate-50/70 p-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-100 text-xs font-bold text-indigo-700 ring-1 ring-indigo-200/50">
                    {userInitial}
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-semibold text-slate-800">
                      {displayName}
                    </p>
                    <p className="truncate text-[10px] text-slate-400">
                      {user.email}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  title="Sign out"
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600 transition"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 min-w-0 flex flex-col">
        <header className="flex h-20 items-center justify-between border-b border-slate-200 bg-white/90 px-6 shadow-[0_1px_0_rgba(15,23,42,0.04)] backdrop-blur-sm lg:px-8">
          <div>
            <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-slate-400">
              Oracto Control Plane
            </p>
            <h2 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
              {currentMeta.title}
            </h2>
          </div>

          <div className="flex items-center gap-3">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-sm text-emerald-700">
              <span className="h-2 w-2 rounded-full bg-emerald-500" />
              API Status
            </div>

            <button
              type="button"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-slate-300 hover:text-slate-900"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
            </button>

            {/* User Profile & Logout Header Menu */}
            {user && (
              <>
                <div className="h-6 w-px bg-slate-200 mx-1" />
                <div className="flex items-center gap-3 pl-1">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-100 text-xs font-bold text-indigo-700 shadow-sm ring-1 ring-indigo-200/60">
                      {userInitial}
                    </div>
                    <div className="hidden sm:block text-left">
                      <p className="text-xs font-semibold leading-tight text-slate-800 max-w-[140px] truncate">
                        {displayName}
                      </p>
                      <p className="text-[11px] leading-tight text-slate-400 max-w-[140px] truncate">
                        {user.email}
                      </p>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={handleLogout}
                    className="flex h-9 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 shadow-sm transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600"
                    title="Sign out of Oracto"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    <span className="hidden md:inline">Sign out</span>
                  </button>
                </div>
              </>
            )}
          </div>
        </header>

        <div className="flex-1 px-4 py-8 lg:px-8 max-w-7xl mx-auto w-full">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

export default MainLayout;
