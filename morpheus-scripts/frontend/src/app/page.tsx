import Link from "next/link";

const FEATURES = [
  {
    icon: "📏",
    title: "Adaptive Length",
    description: "From TikTok scripts to feature films - automatic structure scaling",
  },
  {
    icon: "💫",
    title: "Emotional Tracking",
    description: "500-point emotional library with valence-arousal mapping",
  },
  {
    icon: "◉",
    title: "Visual Edit",
    description: "Chronograph interface for visual story manipulation",
  },
  {
    icon: "◆",
    title: "Entity Arcs",
    description: "Track every character's emotional journey through your story",
  },
];

export default function Home() {
  return (
    <main className="min-h-screen flex flex-col">
      {/* Navbar */}
      <nav className="flex items-center justify-between px-8 py-4 border-b border-[var(--border)]">
        <div className="flex items-center gap-2">
          <span className="glyph text-2xl text-[var(--primary)]">◉</span>
          <span className="font-bold text-lg">Morpheus Script</span>
        </div>
        <div className="flex gap-4">
          <Link
            href="/login"
            className="px-4 py-2 text-sm hover:text-[var(--primary)] transition"
          >
            Login
          </Link>
          <Link
            href="/dashboard"
            className="px-4 py-2 text-sm bg-[var(--primary)] text-white rounded-lg hover:opacity-90 transition"
          >
            Start
          </Link>
        </div>
      </nav>

      {/* Hero Section */}
      <section className="flex-1 flex flex-col items-center justify-center p-8 text-center">
        <h1 className="text-5xl md:text-6xl font-bold mb-4">
          MORPHEUS SCRIPT
        </h1>
        <p className="text-xl md:text-2xl text-[var(--primary)] mb-2">
          Context-Aware Narrative Orchestration
        </p>
        <p className="text-[var(--muted)] mb-8 max-w-xl">
          Build stories with emotional intelligence. Track character arcs,
          manage relationships, and visualize your narrative in real-time.
        </p>

        <div className="flex gap-4 mb-16">
          <Link
            href="/dashboard"
            className="px-6 py-3 bg-[var(--primary)] text-white rounded-lg font-medium hover:opacity-90 transition"
          >
            Start Writing
          </Link>
          <Link
            href="/debug"
            className="px-6 py-3 border border-[var(--border)] rounded-lg font-medium hover:border-[var(--primary)] transition"
          >
            See Demo
          </Link>
        </div>

        {/* Feature Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 max-w-5xl w-full">
          {FEATURES.map((feature) => (
            <div
              key={feature.title}
              className="p-6 bg-[var(--card)] rounded-lg border border-[var(--border)] hover:border-[var(--primary)] transition-colors"
            >
              <div className="text-3xl mb-3">{feature.icon}</div>
              <h3 className="text-lg font-semibold mb-2">{feature.title}</h3>
              <p className="text-sm text-[var(--muted)]">{feature.description}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Demo Preview Section */}
      <section className="p-8 bg-[var(--card)] border-t border-[var(--border)]">
        <div className="max-w-5xl mx-auto">
          <h2 className="text-2xl font-bold mb-6 text-center">
            Interactive Chronograph Preview
          </h2>
          <div className="bg-[var(--background)] rounded-lg p-6 border border-[var(--border)]">
            <div className="space-y-4">
              {/* Entity Lane Preview */}
              <div className="flex items-center gap-4">
                <span className="glyph text-xl" style={{ color: "#4A90D9" }}>◆</span>
                <span className="text-sm w-20">MEI</span>
                <div className="flex-1 h-2 bg-[var(--border)] rounded-full relative">
                  <div className="absolute inset-y-0 left-0 w-3/4 bg-gradient-to-r from-blue-500 via-purple-500 to-green-500 rounded-full" />
                </div>
              </div>
              <div className="flex items-center gap-4">
                <span className="glyph text-xl" style={{ color: "#E53935" }}>■</span>
                <span className="text-sm w-20">EMPEROR</span>
                <div className="flex-1 h-2 bg-[var(--border)] rounded-full relative">
                  <div className="absolute inset-y-0 left-0 w-1/2 bg-gradient-to-r from-red-500 via-orange-500 to-yellow-500 rounded-full" />
                </div>
              </div>
              <div className="flex items-center gap-4">
                <span className="glyph text-xl" style={{ color: "#7CB342" }}>▲</span>
                <span className="text-sm w-20">LIN</span>
                <div className="flex-1 h-2 bg-[var(--border)] rounded-full relative">
                  <div className="absolute inset-y-0 left-0 w-2/3 bg-gradient-to-r from-green-500 via-teal-500 to-blue-500 rounded-full" />
                </div>
              </div>
            </div>
            <p className="text-center text-sm text-[var(--muted)] mt-4">
              Track emotional arcs across your entire narrative
            </p>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="p-8 border-t border-[var(--border)] text-center text-sm text-[var(--muted)]">
        <p>Morpheus Script v2 — Context-Aware Narrative Orchestration</p>
      </footer>
    </main>
  );
}

