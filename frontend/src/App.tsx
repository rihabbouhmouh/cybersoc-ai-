import { useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { NotificationCenter } from "./components/NotificationCenter";
import { ChatAssistant } from "./components/ChatAssistant";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { RequireAuth } from "./auth/RequireAuth";
import { ExperimentsPage } from "./pages/ExperimentsPage";
import { IncidentDetailPage } from "./pages/IncidentDetailPage";
import { IncidentListPage } from "./pages/IncidentListPage";
import { LoginPage } from "./pages/LoginPage";
import { ObservabilityPage } from "./pages/ObservabilityPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";

function NotFound() {
  return (
    <section>
      <h1>Page not found</h1>
      <p><Link to="/">Back to incidents</Link></p>
    </section>
  );
}

function WorkspaceShell() {
  const { session, logout } = useAuth();
  const [collapsed, setCollapsed] = useState(false);
  const { pathname } = useLocation();
  const incidentRoute = pathname.startsWith("/incidents/");
  const pageName = pathname === "/overview" ? "Security overview" : incidentRoute ? "Incident details" : pathname === "/observability" ? "Observability" : pathname === "/experiments" ? "Experiments" : "Incidents";
  if (!session) {
    return <div className="app signed-out"><main id="main-content"><AppRoutes /></main></div>;
  }
  return (
    <div className={`app workspace${collapsed ? " sidebar-collapsed" : ""}`}>
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="workspace-sidebar">
        <Link to="/overview" className="workspace-brand">
          <span className="brand-mark" aria-hidden="true">C</span>
          <span className="brand-text">CyberSOC <strong>AI</strong></span>
        </Link>
        <nav aria-label="Main navigation" className="workspace-nav">
          <NavLink to="/overview" className={({ isActive }) => isActive ? "nav-item selected" : "nav-item"}><span className="nav-symbol" aria-hidden="true">▥</span><span className="nav-label">Overview</span></NavLink>
          <NavLink to="/" end className={({ isActive }) => isActive || incidentRoute ? "nav-item selected" : "nav-item"} aria-current={incidentRoute ? "location" : undefined}>
            <span className="nav-symbol" aria-hidden="true">▤</span><span className="nav-label">Incidents</span>
          </NavLink>
          {(session.role === "analyst" || session.role === "admin") && <NavLink to="/observability" className={({ isActive }) => isActive ? "nav-item selected" : "nav-item"}><span className="nav-symbol" aria-hidden="true">⌁</span><span className="nav-label">Observability</span></NavLink>}
          <NavLink to="/experiments" className={({ isActive }) => isActive ? "nav-item selected" : "nav-item"}><span className="nav-symbol" aria-hidden="true">◇</span><span className="nav-label">Experiments</span></NavLink>
        </nav>
        <button type="button" className="sidebar-toggle" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed} onClick={() => setCollapsed(value => !value)}>
          <span aria-hidden="true">{collapsed ? "»" : "«"}</span><span className="nav-label">Collapse</span>
        </button>
        <div className="workspace-policy"><span className="policy-dot" aria-hidden="true" /><span className="policy-label">Human approval required</span></div>
      </aside>
      <div className="workspace-body">
        <header className="workspace-header">
          <span className="workspace-breadcrumb">{pageName}</span>
          <div className="workspace-account">
            <NotificationCenter key={session.userId} userId={session.userId} />
            <span className="account-avatar" aria-hidden="true">{session.userId.slice(0, 2).toUpperCase()}</span>
            <div className="account-label"><strong>{session.userId}</strong><span>{session.role}</span></div>
            <button type="button" className="sign-out" onClick={logout}>Sign out</button>
          </div>
        </header>
        <main id="main-content" tabIndex={-1}><AppRoutes /></main>
      </div>
      <ChatAssistant />
    </div>
  );
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<RequireAuth><IncidentListPage /></RequireAuth>} />
      <Route path="/overview" element={<RequireAuth><AnalyticsPage /></RequireAuth>} />
      <Route path="/incidents/:incidentId" element={<RequireAuth><IncidentDetailPage /></RequireAuth>} />
      <Route path="/observability" element={<RequireAuth><ObservabilityPage /></RequireAuth>} />
      <Route path="/experiments" element={<RequireAuth><ExperimentsPage /></RequireAuth>} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export default function App() {
  return <AuthProvider><WorkspaceShell /></AuthProvider>;
}
