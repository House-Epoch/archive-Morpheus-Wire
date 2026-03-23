import { Link } from 'react-router-dom'
import { BookOpen, Network, BarChart3, Sparkles } from 'lucide-react'

export default function Landing() {
  return (
    <div className="h-screen flex flex-col bg-[#0a0a0a] overflow-y-auto">
      {/* Nav */}
      <nav className="flex items-center justify-between px-8 py-5 border-b border-[#1a1a1a]">
        <span className="text-lg font-light tracking-wide text-gray-300">
          Lucid Lines
        </span>
        <div className="flex items-center gap-3">
          <Link
            to="/login"
            className="px-5 py-2 text-sm text-gray-400 hover:text-white transition-colors"
          >
            Login
          </Link>
          <Link
            to="/register"
            className="px-5 py-2 text-sm bg-green-600 hover:bg-green-500 rounded-lg transition-colors font-medium text-white"
          >
            Get Started
          </Link>
        </div>
      </nav>

      {/* Hero */}
      <section className="flex-1 flex flex-col items-center justify-center px-6 py-28 text-center relative overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-b from-green-950/20 via-[#0a0a0a] to-[#0a0a0a] pointer-events-none" />

        <div className="relative z-10 max-w-3xl">
          <div className="inline-flex items-center gap-2 px-3 py-1 mb-8 text-xs font-medium text-green-400 bg-green-500/10 border border-green-500/20 rounded-full">
            <Sparkles className="w-3 h-3" />
            AI-Powered Narrative Analysis
          </div>

          <h1 className="text-5xl md:text-7xl font-bold tracking-tight mb-6 bg-gradient-to-r from-white via-gray-200 to-gray-500 bg-clip-text text-transparent">
            Lucid Lines AI
          </h1>

          <p className="text-xl md:text-2xl text-gray-400 mb-10 leading-relaxed">
            Narrative world-building, powered by AI.
            <br />
            <span className="text-gray-600">
              Extract entities, trace story threads, and visualize your narrative universe.
            </span>
          </p>

          <div className="flex items-center justify-center gap-4">
            <Link
              to="/register"
              className="px-8 py-3 bg-green-600 hover:bg-green-500 rounded-xl text-base font-medium transition-all hover:shadow-lg hover:shadow-green-500/20 text-white"
            >
              Get Started
            </Link>
            <Link
              to="/login"
              className="px-8 py-3 bg-[#1a1a1a] hover:bg-[#222] border border-[#2a2a2a] rounded-xl text-base font-medium transition-all text-gray-300"
            >
              Login
            </Link>
          </div>
        </div>
      </section>

      {/* Features */}
      <section className="px-6 py-24 border-t border-[#1a1a1a]">
        <div className="max-w-5xl mx-auto grid grid-cols-1 md:grid-cols-3 gap-6">
          <FeatureCard
            icon={<BookOpen className="w-6 h-6 text-green-400" />}
            title="Source Ingestion"
            description="Upload scripts, manuscripts, or prose. The AI parses and structures your narrative automatically."
          />
          <FeatureCard
            icon={<Network className="w-6 h-6 text-green-400" />}
            title="Entity Extraction"
            description="Characters, locations, factions, and props — identified and cataloged with rich metadata."
          />
          <FeatureCard
            icon={<BarChart3 className="w-6 h-6 text-green-400" />}
            title="Chronograph"
            description="Visualize narrative threads as intensity curves across your story's timeline."
          />
        </div>
      </section>

      <footer className="px-8 py-6 border-t border-[#1a1a1a] text-center text-sm text-gray-700">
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
    <div className="bg-[#111] border border-[#2a2a2a] rounded-xl p-6 hover:border-gray-700 transition-colors">
      <div className="p-3 bg-[#1a1a1a] rounded-lg w-fit mb-4">{icon}</div>
      <h3 className="text-lg font-semibold mb-2 text-gray-100">{title}</h3>
      <p className="text-gray-500 text-sm leading-relaxed">{description}</p>
    </div>
  )
}
