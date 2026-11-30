import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { Sparkles } from "lucide-react";

import { useAuth } from "../context/AuthContext";

export function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const location = useLocation();

  // Prevent flashing protected content during session restoration
  if (isLoading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#F8FAFC]">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-100 text-indigo-600 shadow-sm animate-pulse">
          <Sparkles className="h-6 w-6" />
        </div>
        <p className="mt-4 text-sm font-medium text-slate-500">
          Authenticating session...
        </p>
      </div>
    );
  }

  // Redirect unauthenticated users to /login, saving their intended destination
  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  // Key the wrapper by user.id so switching accounts cleanly resets all component state
  return <React.Fragment key={user.id}>{children}</React.Fragment>;
}

export default ProtectedRoute;
