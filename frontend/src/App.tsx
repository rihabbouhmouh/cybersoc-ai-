import { Link, Route, Routes } from "react-router-dom";
import { ChatAssistant } from "./components/ChatAssistant";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { RequireAuth } from "./auth/RequireAuth";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { IncidentDetailPage } from "./pages/IncidentDetailPage";
import { IncidentListPage } from "./pages/IncidentListPage";
import { LoginPage } from "./pages/LoginPage";
import { ObservabilityPage } from "./pages/ObservabilityPage";

function NotFound() {
  return (
    <section>
      <h1>Page not found</h1>
      <p><Link to="/">Back to incidents</Link></p>
    </section>
  );
}

function Header() {
  const { session, logout } = useAuth();
  return (
    <header className="header">
      <Link to="/" className="brand">CyberSOC AI</Link>
      <span className="muted small">SOC assistant · human approval required</span>
      {session && <Link to="/observability">Observability</Link>}
      {session && <Link to="/experiments">Experiments</Link>}
      {session && (
        <span className="row header-user">
          <span className="muted small">
            {session.userId} · {session.role}
          </span>
          <button type="button" onClick={logout}>Sign out</button>
        </span>
      )}
    </header>
  );
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<RequireAuth><IncidentListPage /></RequireAuth>} />
      <Route path="/incidents/:incidentId" element={<RequireAuth><IncidentDetailPage /></RequireAuth>} />
      <Route path="/observability" element={<RequireAuth><ObservabilityPage /></RequireAuth>} />
      <Route path="/experiments" element={<RequireAuth><ExperimentsPage /></RequireAuth>} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <div className="app">
        <Header />
        <main>
          <AppRoutes />
        </main>
        <ChatAssistant />
      </div>
    </AuthProvider>
  );
}
