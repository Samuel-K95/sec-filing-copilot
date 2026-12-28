"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { ArrowLeft, Loader2 } from "lucide-react";
import { useToast } from "@/components/toast";

export default function AdminPage() {
  const [tickers, setTickers] = useState("");
  const [universe, setUniverse] = useState<{ seed: string[]; indexed: string[] }>({ seed: [], indexed: [] });
  const [output, setOutput] = useState("No admin action yet.");
  const [loading, setLoading] = useState(false);
  const { toast } = useToast();

  async function loadUniverse() {
    try {
      const res = await fetch("/v1/tickers");
      const data = await res.json();
      setUniverse(data);
    } catch (e) {}
  }

  useEffect(() => {
    loadUniverse();
  }, []);

  async function runAction(path: string, body: any) {
    setLoading(true);
    setOutput("Working...");
    try {
      const csrfReq = await fetch("/v1/auth/csrf");
      const { csrf_token } = await csrfReq.json();

      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
        body: JSON.stringify(body)
      });
      const data = await res.json();
      setOutput(JSON.stringify(data, null, 2));
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Admin action failed");
      }
      toast({
        tone: "success",
        title: path.includes("index") ? "Index finished" : path.includes("ingest") ? "Ingest finished" : "Eval run finished",
        description: "The latest admin result is shown below.",
      });
      await loadUniverse();
    } catch (e: any) {
      setOutput(e.message);
      toast({
        tone: "error",
        title: "Admin action failed",
        description: e.message || "The request did not complete.",
      });
    } finally {
      setLoading(false);
    }
  }

  const selectedTickers = tickers.split(",").map(t => t.trim().toUpperCase()).filter(Boolean);

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-4xl mx-auto space-y-10">
        <header className="flex items-center justify-between border-b border-border pb-6">
          <div>
            <p className="text-xs font-semibold tracking-widest uppercase text-accent mb-1">Admin</p>
            <h1 className="text-2xl font-bold">Ingest and index</h1>
          </div>
          <Link href="/app" className="flex items-center gap-2 px-4 py-2 text-sm border border-border rounded-md hover:bg-muted transition-colors">
            <ArrowLeft className="w-4 h-4" /> Back to chat
          </Link>
        </header>

        <section className="space-y-4">
          <p className="text-muted-foreground text-sm">
            Ingest pulls official EDGAR filings. Index parses, chunks, and embeds them. Live indexing needs a valid <code>OPENAI_API_KEY</code>.
          </p>
          <div className="text-sm font-medium">
            Seed: {universe.seed.join(", ") || "none"} &middot; Indexed: {universe.indexed.join(", ") || "none"}
          </div>
          
          <div className="p-4 border border-border bg-card rounded-xl flex flex-col md:flex-row gap-4 items-end">
            <div className="flex-1 w-full space-y-2">
              <label htmlFor="tickers" className="text-sm font-medium">Tickers</label>
              <input 
                id="tickers"
                type="text"
                placeholder="AAPL, NVDA, MSFT, JPM"
                value={tickers}
                onChange={e => setTickers(e.target.value)}
                className="w-full px-3 py-2 border border-input rounded-md text-sm uppercase"
              />
            </div>
            <div className="flex items-center gap-3 w-full md:w-auto">
              <button 
                disabled={loading}
                onClick={() => runAction("/v1/ingest", selectedTickers.length ? { tickers: selectedTickers } : {})}
                className="flex-1 md:flex-none px-4 py-2 bg-accent text-accent-foreground rounded-md text-sm font-medium hover:opacity-90 disabled:opacity-50"
              >
                Ingest
              </button>
              <button 
                disabled={loading}
                onClick={() => runAction("/v1/index", selectedTickers.length ? { tickers: selectedTickers } : {})}
                className="flex-1 md:flex-none px-4 py-2 bg-accent text-accent-foreground rounded-md text-sm font-medium hover:opacity-90 disabled:opacity-50"
              >
                Index
              </button>
              <button 
                disabled={loading}
                onClick={() => runAction("/v1/evals/run", { live: false })}
                className="flex-1 md:flex-none px-4 py-2 bg-accent text-accent-foreground rounded-md text-sm font-medium hover:opacity-90 disabled:opacity-50"
              >
                Run evals
              </button>
            </div>
          </div>
        </section>

        <section>
          <pre className="p-4 bg-primary text-primary-foreground rounded-xl overflow-x-auto text-xs leading-relaxed font-mono min-h-[200px] border border-border">
            {output}
          </pre>
        </section>
      </div>
    </div>
  );
}
