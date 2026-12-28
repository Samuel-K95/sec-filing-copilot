import Link from "next/link";
import { ArrowRight, FileText, CheckCircle, Shield, BarChart3, Lock, Zap, FileSearch, Scale } from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";

export default function Home() {
  return (
    <div className="min-h-screen flex flex-col bg-background selection:bg-accent/20 overflow-x-hidden">
      {/* Navigation */}
      <header className="fixed top-0 w-full bg-background/80 backdrop-blur-md z-50 border-b border-border/50 transition-all duration-300">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2 group">
            <div className="w-8 h-8 rounded-lg bg-accent/10 flex items-center justify-center text-accent group-hover:bg-accent group-hover:text-white transition-colors duration-500">
              <Scale size={18} />
            </div>
            <span className="font-bold tracking-tight text-lg">Filing Copilot</span>
          </div>
          <nav className="flex items-center gap-4">
            <ThemeToggle />
            <Link href="/login" className="text-sm font-medium text-muted-foreground hover:text-foreground transition-colors">Sign in</Link>
            <Link href="/register" className="text-sm font-medium px-4 py-2 bg-foreground text-background rounded-full hover:opacity-90 transition-opacity">
              Get Started
            </Link>
          </nav>
        </div>
      </header>

      <main className="flex-1 pt-16">
        {/* Hero Section */}
        <section className="relative overflow-hidden pt-24 pb-32">
          {/* Subtle background glow */}
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-accent/5 rounded-full blur-3xl -z-10 animate-pulse" style={{ animationDuration: '4s' }} />
          
          <div className="max-w-6xl mx-auto px-6 text-center">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-accent/10 text-accent text-xs font-semibold tracking-wide uppercase mb-8 animate-in fade-in slide-in-from-bottom-4 duration-700">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75"></span>
                <span className="relative inline-flex rounded-full h-2 w-2 bg-accent"></span>
              </span>
              Live US Filings
            </div>
            
            <h1 className="text-5xl md:text-7xl font-bold tracking-tight mb-8 animate-in fade-in slide-in-from-bottom-8 duration-700 delay-100 max-w-4xl mx-auto leading-tight">
              Investigate SEC filings with <span className="text-transparent bg-clip-text bg-gradient-to-r from-accent to-emerald-600">absolute certainty</span>.
            </h1>
            
            <p className="text-lg md:text-xl text-muted-foreground max-w-2xl mx-auto mb-10 animate-in fade-in slide-in-from-bottom-8 duration-700 delay-200">
              Stop guessing. Get answers grounded exclusively in official 10-K and 10-Q text, cross-referenced with live XBRL company facts. Designed for financial rigor.
            </p>
            
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4 animate-in fade-in slide-in-from-bottom-8 duration-700 delay-300">
              <Link href="/register" className="w-full sm:w-auto px-8 py-4 bg-accent text-white rounded-full font-medium hover:shadow-lg hover:shadow-accent/20 hover:-translate-y-0.5 transition-all duration-300 flex items-center justify-center gap-2 group">
                Open Chat Workspace
                <ArrowRight size={18} className="group-hover:translate-x-1 transition-transform" />
              </Link>
              <Link href="/login" className="w-full sm:w-auto px-8 py-4 bg-card text-foreground border border-border rounded-full font-medium hover:bg-muted transition-colors flex items-center justify-center">
                Sign In
              </Link>
            </div>
          </div>
        </section>

        {/* Feature Grid */}
        <section className="py-24 bg-muted/30 border-y border-border/50">
          <div className="max-w-6xl mx-auto px-6">
            <div className="mb-16 text-center max-w-2xl mx-auto">
              <h2 className="text-3xl font-bold mb-4">A radically factual architecture</h2>
              <p className="text-muted-foreground">Every claim is traced back to the source. Built to prevent hallucinations, trading speculation, and unsourced summaries.</p>
            </div>

            <div className="grid md:grid-cols-3 gap-8">
              {[
                {
                  icon: <FileSearch className="text-accent" size={24} />,
                  title: "Deep Filing Retrieval",
                  description: "Hybrid vector + BM25 search across 10-Ks, 10-Qs, Risk Factors (Item 1A), and MD&A. Pulls exact paragraphs."
                },
                {
                  icon: <CheckCircle className="text-emerald-600" size={24} />,
                  title: "Clickable Citations",
                  description: "Every sentence generated requires an accession number, form type, date, and source excerpt. Click to verify instantly."
                },
                {
                  icon: <Shield className="text-orange-600" size={24} />,
                  title: "Strict Abstention",
                  description: "If the retrieved evidence is too weak, the system explicitly abstains rather than inventing an answer."
                },
                {
                  icon: <BarChart3 className="text-blue-600" size={24} />,
                  title: "XBRL Fact Cross-check",
                  description: "Numeric queries invoke a dedicated tool to lookup structured company facts (revenue, cash, debt) directly from EDGAR."
                },
                {
                  icon: <Lock className="text-indigo-600" size={24} />,
                  title: "Private Threads",
                  description: "Your research is isolated. End-to-end follow-up history is private to your authenticated account."
                },
                {
                  icon: <Zap className="text-yellow-600" size={24} />,
                  title: "Real-time SSE Streaming",
                  description: "Answers stream dynamically as LangGraph routes tools, evaluates evidence, and writes the cited response."
                }
              ].map((feature, i) => (
                <div key={i} className="group p-8 rounded-2xl bg-card border border-border hover:border-accent/30 hover:shadow-xl hover:shadow-accent/5 transition-all duration-300">
                  <div className="w-12 h-12 rounded-xl bg-muted flex items-center justify-center mb-6 group-hover:scale-110 transition-transform duration-300">
                    {feature.icon}
                  </div>
                  <h3 className="text-lg font-bold mb-3">{feature.title}</h3>
                  <p className="text-muted-foreground leading-relaxed">{feature.description}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Demo / UI Preview section */}
        <section className="py-24 overflow-hidden">
          <div className="max-w-6xl mx-auto px-6">
            <div className="flex flex-col lg:flex-row items-center gap-16">
              <div className="flex-1 space-y-8">
                <h2 className="text-4xl font-bold tracking-tight">Focus on insight, we handle the extraction.</h2>
                <ul className="space-y-6">
                  {[
                    "Query any indexed US ticker directly.",
                    "Ask follow-ups that automatically rewrite based on conversational context.",
                    "Review integrated telemetry and evaluation gates to ensure accuracy."
                  ].map((item, i) => (
                    <li key={i} className="flex gap-4">
                      <div className="w-6 h-6 rounded-full bg-accent/20 text-accent flex items-center justify-center flex-shrink-0 mt-0.5">
                        <CheckCircle size={14} />
                      </div>
                      <span className="text-lg text-muted-foreground">{item}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex-1 w-full max-w-lg relative">
                {/* Decorative dots */}
                <div className="absolute -top-10 -right-10 w-40 h-40 bg-[radial-gradient(var(--border)_1px,transparent_1px)] [background-size:16px_16px] opacity-50 z-0" />
                
                <div className="relative z-10 bg-card border border-border rounded-2xl shadow-2xl p-6 transform -rotate-2 hover:rotate-0 transition-transform duration-500">
                  <div className="flex items-center gap-3 mb-6 border-b border-border pb-4">
                    <div className="w-3 h-3 rounded-full bg-red-400" />
                    <div className="w-3 h-3 rounded-full bg-amber-400" />
                    <div className="w-3 h-3 rounded-full bg-green-400" />
                  </div>
                  <div className="space-y-4">
                    <div className="flex justify-end">
                      <div className="bg-[#e7f0ec] dark:bg-accent/20 text-foreground px-4 py-2 rounded-2xl rounded-tr-sm text-sm max-w-[80%]">
                        What supply chain risks does Apple disclose?
                      </div>
                    </div>
                    <div className="flex">
                      <div className="bg-background border border-border px-4 py-3 rounded-2xl rounded-tl-sm text-sm max-w-[90%] shadow-sm">
                        <p className="mb-2">Apple identifies several supply chain risks in its recent filings:</p>
                        <p className="mb-2">The Company relies on component and product manufacturing partners, many of whom are located outside of the US. <span className="inline-flex items-center justify-center px-1.5 py-0.5 rounded text-[10px] font-mono bg-accent/10 text-accent border border-accent/20 cursor-pointer">[10-K 2024]</span></p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Call to action */}
        <section className="py-24 bg-foreground text-background">
          <div className="max-w-4xl mx-auto px-6 text-center space-y-8">
            <h2 className="text-3xl md:text-5xl font-bold tracking-tight">Ready to research with rigor?</h2>
            <p className="text-lg text-muted-foreground opacity-80 max-w-xl mx-auto">
              Join the workspace to start questioning filings with pinpoint accuracy and confidence.
            </p>
            <div className="pt-4">
              <Link href="/register" className="inline-flex items-center justify-center gap-2 px-8 py-4 bg-background text-foreground rounded-full font-semibold hover:scale-105 transition-transform duration-300">
                Create your account
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="py-8 border-t border-border text-center text-sm text-muted-foreground">
        <p>SEC Filing Copilot &copy; {new Date().getFullYear()}. Not investment advice.</p>
      </footer>
    </div>
  );
}
