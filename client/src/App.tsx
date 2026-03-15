import { Routes, Route } from 'react-router-dom'
import Landing from './pages/Landing'
import Login from './pages/Login'
import Register from './pages/Register'
import Dashboard from './pages/Dashboard'
import Workspace from './pages/Workspace'
import ProjectInit from './pages/ProjectInit'
import AgentBackdoor from './pages/AgentBackdoor'
import ProtectedRoute from './components/ProtectedRoute'
import DevPanel from './components/DevPanel'

export default function App() {
  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <Dashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/project/:id/init"
          element={
            <ProtectedRoute>
              <ProjectInit />
            </ProtectedRoute>
          }
        />
        <Route
          path="/project/:id"
          element={
            <ProtectedRoute>
              <Workspace />
            </ProtectedRoute>
          }
        />
        <Route path="/agent-backdoor-frontend" element={<AgentBackdoor />} />
      </Routes>
      {import.meta.env.DEV && <DevPanel />}
    </div>
  )
}
