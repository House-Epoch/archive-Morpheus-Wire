import { useNavigate } from 'react-router-dom'

export default function Journeys() {
  const navigate = useNavigate()

  return (
    <div className="min-h-screen bg-gray-950 flex flex-col items-center justify-center">
      <h1 className="text-4xl font-bold text-white mb-4">Journeys</h1>
      <p className="text-gray-400 text-lg mb-8">Coming Soon</p>
      <button
        onClick={() => navigate('/dashboard')}
        className="px-4 py-2 text-sm border border-[#333] rounded text-gray-400 hover:text-white hover:border-gray-500 transition-colors"
      >
        Back to Dashboard
      </button>
    </div>
  )
}
