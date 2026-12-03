import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AuthProvider } from "./context/AuthContext";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { MainLayout } from "./layouts/MainLayout";

import { Analytics } from "./pages/Analytics";
import { ApiKeys } from "./pages/ApiKeys";
import { Dashboard } from "./pages/Dashboard";
import { Evaluation } from "./pages/Evaluation";
import { Login } from "./pages/Login";
import { Models } from "./pages/Models";
import { NotFound } from "./pages/NotFound";
import { Playground } from "./pages/Playground";
import { Quality } from "./pages/Quality";
import { Register } from "./pages/Register";
import { Requests } from "./pages/Requests";
import { Routing } from "./pages/Routing";
import { Settings } from "./pages/Settings";

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          {/* Public authentication routes */}
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          {/* Protected dashboard and workspace routes */}
          <Route
            element={
              <ProtectedRoute>
                <MainLayout />
              </ProtectedRoute>
            }
          >
            <Route path="/" element={<Navigate to="/dashboard" replace />} />
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/playground" element={<Playground />} />
            <Route path="/evaluation" element={<Evaluation />} />
            <Route path="/requests" element={<Requests />} />
            <Route path="/models" element={<Models />} />
            <Route path="/routing" element={<Routing />} />
            <Route path="/quality" element={<Quality />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/api-keys" element={<ApiKeys />} />
            <Route path="/settings" element={<Settings />} />
          </Route>

          {/* Catch-all 404 Route for unknown URLs */}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
