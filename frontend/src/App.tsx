import { Link, Route, Routes } from "react-router-dom";
import { DEV_USER_ID } from "./config";
import { IncidentDetailPage } from "./pages/IncidentDetailPage";
import { IncidentListPage } from "./pages/IncidentListPage";

function NotFound() {
  return (
    <section>
      <h1>Page not found</h1>
      <p><Link to="/">Back to incidents</Link></p>
    </section>
  );
}

export default function App() {
  return (
    <div className="app">
      <div className="dev-banner" role="note">
        Development mode: sign-in is not built yet. Actions are recorded as <strong>{DEV_USER_ID}</strong>.
      </div>
      <header className="header">
        <Link to="/" className="brand">CyberSOC AI</Link>
        <span className="muted small">SOC assistant · human approval required</span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<IncidentListPage />} />
          <Route path="/incidents/:incidentId" element={<IncidentDetailPage />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
    </div>
  );
}
