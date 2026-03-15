import { Link } from 'react-router-dom'
import { Sparkles, BookOpen, Network, BarChart3 } from 'lucide-react'

export default function Landing() {
  return (
    <div className="min-h-screen flex flex-col">
      {/* Nav */}
      <nav className="flex items-center justify-between px-8 py-5 border-b border-gray-800/50">
        <div className="flex items-center gap-2">
          <Sparkles className="w-6 h-6 text-indigo-400" />
          <span className="text-lg font-semibold tracking-tight">Lucid Lines</span>
        </div>
        <div className="flex items-center gap-3">
          <Link
            to="/login"
            className="px-4 py-2 text-sm text-gray-300 hover:text-white transition-colors"
          >
            Login
          </Link>
          <Link
            to="/register"
            className="px-4 py-2 text-sm bg-indigo-600 hover:bg-indigo-500 rounded-lg transition-colors font-medium"
          >
            Get Started
          </Link>
        </div>
      </nav>

      {/* Hero */}
      <section className="flex-1 flex flex-col items-center justify-center px-6 py-24 text-center relative overflow-hidden">
        {/* Background gradient */}
        <div className="absolute inset-0 bg-gradient-to-b from-indigo-950/30 via-gray-950 to-gray-950 pointer-events-none" />
        <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[800px] h-[600px] bg-gradient-radial from-indigo-500/10 via-purple-500/5 to-transparent rounded-full blur-3xl pointer-events-none" />

        <div className="relative z-10 max-w-3xl">
          <div className="inline-flex items-center gap-2 px-3 py-1 mb-8 text-xs font-medium text-indigo-300 bg-indigo-500/10 border border-indigo-500/20 rounded-full">
            <Sparkles className="w-3 h-3" />
            AI-Powered Narrative Analysis
          </div>

          <h1 className="text-5xl md:text-7xl font-bold tracking-tight mb-6 bg-gradient-to-r from-white via-gray-200 to-gray-400 bg-clip-text text-transparent">
            Lucid Lines AI
          </h1>

          <p className="text-xl md:text-2xl text-gray-400 mb-10 leading-relaxed">
            Narrative world-building, powered by AI.
            <br />
            <span className="text-gray-500">
              Extract entities, trace story threads, and visualize your narrative universe.
            </span>
          </p>

          <div className="flex items-center justify-center gap-4">
            <Link
              to="/register"
              className="px-8 py-3 bg-indigo-600 hover:bg-indigo-500 rounded-xl text-base font-medium transition-all hover:shadow-lg hover:shadow-indigo-500/25"
            >
              Get Started
            </Link>
            <Link
              to="/login"
              className="px-8 py-3 bg-gray-800 hover:bg-gray-700 border border-gray-700 rounded-xl text-base font-medium transition-all"
            >
              Login
            </Link>
          </div>
        </div>
      </section>

      {/* Features */}
      <section className="px-6 py-24 border-t border-gray-800/50">
        <div className="max-w-5xl mx-auto grid grid-cols-1 md:grid-cols-3 gap-6">
          <FeatureCard
            icon={<BookOpen className="w-6 h-6 text-indigo-400" />}
            title="Source Ingestion"
            description="Upload scripts, manuscripts, or prose. The AI parses and structures your narrative automatically."
          />
          <FeatureCard
            icon={<Network className="w-6 h-6 text-purple-400" />}
            title="Entity Extraction"
            description="Characters, locations, factions, and props — identified and cataloged with rich metadata."
          />
          <FeatureCard
            icon={<BarChart3 className="w-6 h-6 text-indigo-400" />}
            title="Chronograph"
            description="Visualize narrative threads as intensity curves across your story's timeline."
          />
        </div>
      </section>

      {/* Footer */}
      <footer className="px-8 py-6 border-t border-gray-800/50 text-center text-sm text-gray-600">
        Lucid Lines AI
      </footer>
    </div>
  )
}

function FeatureCard({
  icon,
  title,
  description,
}: {
  icon: React.ReactNode
  title: string
  description: string
}) {
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-6 hover:border-gray-700 transition-colors">
      <div className="p-3 bg-gray-800 rounded-lg w-fit mb-4">{icon}</div>
      <h3 className="text-lg font-semibold mb-2 text-gray-100">{title}</h3>
      <p className="text-gray-400 text-sm leading-relaxed">{description}</p>
    </div>
  )
}
