import { Navigate, Routes, Route } from "react-router-dom";
import { isActiveSession, useSession } from "@/lib/auth";
import Home from "@/pages/Home";
import Workspace from "@/pages/Workspace";
import Settings from "@/pages/Settings";
import AppCenter from "@/pages/AppCenter";
import PlatformDetail from "@/pages/PlatformDetail";

// The legacy dashboard is only reachable with a session; signed-out visitors land on the holographic sign-in.
function RequireAuth({ children }: { children: React.ReactNode }) {
  const session = useSession();
  if (session.isPending) return null;
  return isActiveSession(session.data) ? <>{children}</> : <Navigate to="/" replace />;
}

// One <Route> per page in src/pages; BrowserRouter already wraps this in main.tsx.
export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Workspace />} />
      <Route path="/panel" element={<RequireAuth><Home /></RequireAuth>} />
      <Route path="/ayarlar" element={<RequireAuth><Settings /></RequireAuth>} />
      <Route path="/ayarlar/:category" element={<RequireAuth><Settings /></RequireAuth>} />
      <Route path="/uygulamalar" element={<RequireAuth><AppCenter /></RequireAuth>} />
      <Route path="/uygulamalar/:slug" element={<RequireAuth><PlatformDetail /></RequireAuth>} />
    </Routes>
  );
}
