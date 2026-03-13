"use client";

import { useRouter } from "next/navigation";
import { PenLine, Globe, Clapperboard, Sparkles, BookOpen, Layers, Bot } from "lucide-react";

export function LandingPage() {
  const router = useRouter();

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      {/* Nav */}
      <header className="border-b border-border px-6 py-4 flex items-center justify-between">
        <span className="text-primary font-bold tracking-tight text-lg">Project Greenlight</span>
        <button
          onClick={() => router.push("/login")}
          className="text-sm text-muted-foreground hover:text-foreground transition-colors"
        >
          Sign In
        </button>
      </header>

      {/* Hero */}
      <section className="flex-1 flex flex-col items-center justify-center text-center px-6 py-24">
        <div className="inline-flex items-center gap-2 bg-primary/10 text-primary border border-primary/20 rounded-full px-4 py-1.5 text-xs font-medium mb-6 uppercase tracking-widest">
          <Sparkles size={12} />
          AI-Powered Filmmaking
        </div>
        <h1 className="text-5xl md:text-6xl font-bold tracking-tight mb-5 max-w-3xl leading-tight">
          From Script to Screen{" "}
          <span className="text-primary">in Minutes</span>
        </h1>
        <p className="text-lg text-muted-foreground max-w-xl mb-10">
          AI-powered storyboard generation for filmmakers, showrunners, and creative teams.
        </p>
        <button
          onClick={() => router.push("/login")}
          className="bg-primary text-primary-foreground hover:bg-primary/90 transition-colors px-8 py-3 rounded-md font-semibold text-base"
        >
          Get Started
        </button>
      </section>

      {/* How It Works */}
      <section className="border-t border-border px-6 py-20 bg-[#0d0d0d]">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl font-bold text-center mb-2">How It Works</h2>
          <p className="text-muted-foreground text-center mb-12 text-sm">
            Three steps from idea to production-ready storyboard.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
            {[
              {
                icon: PenLine,
                step: "01",
                title: "Write",
                desc: "Paste or upload your script. Our AI parses characters, locations, and scenes automatically.",
              },
              {
                icon: Globe,
                step: "02",
                title: "Build",
                desc: "Generate a living World Bible — entities, relationships, and continuity all in one place.",
              },
              {
                icon: Clapperboard,
                step: "03",
                title: "Produce",
                desc: "Export shot lists, storyboards, and production packages in the format your team needs.",
              },
            ].map(({ icon: Icon, step, title, desc }) => (
              <div key={step} className="relative flex flex-col items-center text-center">
                <div className="w-14 h-14 rounded-full bg-primary/10 border border-primary/20 flex items-center justify-center mb-4">
                  <Icon size={22} className="text-primary" />
                </div>
                <span className="text-xs text-primary font-mono mb-1">{step}</span>
                <h3 className="text-base font-semibold mb-2">{title}</h3>
                <p className="text-sm text-muted-foreground leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Feature Grid */}
      <section className="border-t border-border px-6 py-20">
        <div className="max-w-4xl mx-auto">
          <h2 className="text-2xl font-bold text-center mb-2">Everything You Need</h2>
          <p className="text-muted-foreground text-center mb-12 text-sm">
            Built for professional productions, not just demos.
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              {
                icon: Sparkles,
                title: "Entity Extraction",
                desc: "Automatically identify and track every character, location, and prop across your entire script with AI-driven precision.",
              },
              {
                icon: BookOpen,
                title: "World Bible",
                desc: "Build a persistent, searchable source of truth for your story's universe — relationships, backstory, and continuity included.",
              },
              {
                icon: Layers,
                title: "Multi-Format Output",
                desc: "Export to shot lists, storyboard PDFs, production breakdowns, and more — all formatted for your workflow.",
              },
              {
                icon: Bot,
                title: "AI Assistant",
                desc: "Ask questions about your script, brainstorm scene variations, or get production advice — your creative co-pilot is always on.",
              },
            ].map(({ icon: Icon, title, desc }) => (
              <div
                key={title}
                className="bg-[#141414] border border-border rounded-xl p-6 hover:border-primary/30 transition-colors"
              >
                <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center mb-4">
                  <Icon size={18} className="text-primary" />
                </div>
                <h3 className="font-semibold mb-2">{title}</h3>
                <p className="text-sm text-muted-foreground leading-relaxed">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer CTA */}
      <section className="border-t border-border px-6 py-20 bg-[#0d0d0d] text-center">
        <h2 className="text-3xl font-bold mb-3">Ready to visualize your story?</h2>
        <p className="text-muted-foreground mb-8 text-sm">
          Join filmmakers and creative teams already using Project Greenlight.
        </p>
        <div className="flex flex-col sm:flex-row items-center justify-center gap-3">
          <button
            onClick={() => router.push("/login")}
            className="bg-primary text-primary-foreground hover:bg-primary/90 transition-colors px-7 py-2.5 rounded-md font-semibold text-sm w-full sm:w-auto"
          >
            Create Account
          </button>
          <button
            onClick={() => router.push("/login")}
            className="border border-border text-foreground hover:border-primary/40 hover:bg-white/5 transition-colors px-7 py-2.5 rounded-md font-semibold text-sm w-full sm:w-auto"
          >
            Sign In
          </button>
        </div>
      </section>

      <footer className="border-t border-border px-6 py-5 text-center text-xs text-muted-foreground">
        &copy; {new Date().getFullYear()} Project Greenlight. All rights reserved.
      </footer>
    </div>
  );
}
