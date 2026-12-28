"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Loader2 } from "lucide-react";
import { useToast } from "@/components/toast";

type Step = "ingest" | "index" | "ready";

const STEPS: { id: Step; label: string; detail: string }[] = [
  { id: "ingest", label: "Ingest", detail: "Pull the latest 10-K and 10-Q filings from EDGAR." },
  { id: "index", label: "Index", detail: "Chunk and embed those filings so chat can cite them." },
  { id: "ready", label: "Use in chat", detail: "Select the ticker in a new chat." },
];

export default function AdminPage() {
  const [tickers, setTickers] = useState("");
  const [universe, setUniverse] = useState<{ seed: string[]; indexed: string[] }>({ seed: [], indexed: [] });
  const [output, setOutput] = useState("Enter a ticker, then ingest it. Index comes next.");
  const [loading, setLoading] = useState<"ingest" | "index" | "sync" | null>(null);
  const [step, setStep] = useState<Step>("ingest");
  const [prepared, setPrepared] = useState<string[]>([]);
  const { toast } = useToast();

  async function loadUniverse() {
    try {
      const res = await fetch("/v1/tickers");
      const data = await res.json();
      setUniverse(data);
    } catch {
      /* keep the last known universe */
    }
  }

  useEffect(() => {
    loadUniverse();
  }, []);

  const selectedTickers = tickers
    .split(",")
    .map((ticker) => ticker.trim().toUpperCase())
    .filter(Boolean);
  const working = prepared.length ? prepared : selectedTickers;
  const label = working.join(", ") || "the ticker";

  async function runAction(
    action: "ingest" | "index" | "sync",
    path: string,
    body: { tickers?: string[]; live?: boolean },
    next?: Step,
  ) {
    setLoading(action);
    setOutput("Working...");
    try {
      const csrfReq = await fetch("/v1/auth/csrf");
      const { csrf_token } = await csrfReq.json();
      const res = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      setOutput(JSON.stringify(data, null, 2));
      if (!res.ok) {
        const detail = data.detail;
        throw new Error(typeof detail === "string" ? detail : "Admin action failed");
      }
      if (next) setStep(next);
      toast({
        tone: "success",
        title: next === "index" ? "Ingest finished" : next === "ready" ? "Index finished" : "Sync finished",
        description:
          next === "index"
            ? `Index ${label} next so chat can use the filings.`
            : next === "ready"
              ? `${label} is indexed. Open chat and select it.`
              : "The latest admin result is shown below.",
      });
      await loadUniverse();
    } catch (error) {
      const message = error instanceof Error ? error.message : "The request did not complete.";
      setOutput(message);
      toast({ tone: "error", title: "Admin action failed", description: message });
    } finally {
      setLoading(null);
    }
  }

  function requireTickers() {
    if (selectedTickers.length) {
      setPrepared(selectedTickers);
      return selectedTickers;
    }
    toast({
      tone: "warning",
      title: "Enter a ticker first",
      description: "Type TSLA, or several tickers separated by commas.",
    });
    return null;
  }

  function ingest() {
    const chosen = requireTickers();
    if (!chosen) return;
    runAction("ingest", "/v1/ingest", { tickers: chosen }, "index");
  }

  function index() {
    const chosen = prepared.length ? prepared : requireTickers();
    if (!chosen) return;
    if (step === "ingest") {
      toast({
        tone: "warning",
        title: "Ingest first",
        description: `Pull ${chosen.join(", ")} from EDGAR before indexing.`,
      });
      return;
    }
    runAction("index", "/v1/index", { tickers: chosen }, "ready");
  }

  function syncIndexed() {
    const body = selectedTickers.length ? { tickers: selectedTickers } : {};
    runAction("sync", "/v1/sync", body);
  }

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="mx-auto max-w-4xl space-y-8">
        <header className="flex items-center justify-between border-b border-border pb-6">
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-widest text-accent">Admin</p>
            <h1 className="text-2xl font-bold">Add a company</h1>
          </div>
          <Link href="/app" className="flex items-center gap-2 rounded-md border border-border px-4 py-2 text-sm transition-colors hover:bg-muted">
            <ArrowLeft className="h-4 w-4" /> Back to chat
          </Link>
        </header>

        <ol className="grid gap-3 md:grid-cols-3">
          {STEPS.map((item, index) => {
            const active = item.id === step;
            const done = STEPS.findIndex((entry) => entry.id === step) > index;
            return (
              <li
                key={item.id}
                className={`rounded-xl border p-4 ${active ? "border-accent bg-card" : "border-border bg-card/60"}`}
              >
                <p className="text-xs font-semibold uppercase tracking-wide text-accent">
                  {done ? "Done" : `Step ${index + 1}`}
                </p>
                <p className="mt-1 font-medium">{item.label}</p>
                <p className="mt-1 text-sm text-muted-foreground">{item.detail}</p>
              </li>
            );
          })}
        </ol>

        <section className="space-y-4 rounded-xl border border-border bg-card p-4">
          <p className="text-sm text-muted-foreground">
            Seed: {universe.seed.join(", ") || "none"} · Indexed: {universe.indexed.join(", ") || "none"}
          </p>
          <div className="space-y-2">
            <label htmlFor="tickers" className="text-sm font-medium">Ticker</label>
            <input
              id="tickers"
              type="text"
              placeholder="TSLA"
              value={tickers}
              onChange={(event) => {
                setTickers(event.target.value.toUpperCase());
                setStep("ingest");
                setPrepared([]);
              }}
              className="w-full rounded-md border border-input px-3 py-2 text-sm uppercase"
            />
          </div>
          <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
            {step === "ingest" && `Next: ingest ${label} from EDGAR.`}
            {step === "index" && `Ingest finished. Index ${label} so the chat dropdown can use it.`}
            {step === "ready" && `${label} is indexed. Open chat and select it.`}
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <button
              type="button"
              disabled={loading !== null}
              onClick={ingest}
              className={`rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50 ${
                step === "ingest" ? "bg-accent text-accent-foreground" : "border border-border"
              }`}
            >
              {loading === "ingest" ? <Loader2 className="mr-2 inline h-4 w-4 animate-spin" /> : null}
              Ingest
            </button>
            <button
              type="button"
              disabled={loading !== null}
              onClick={index}
              className={`rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50 ${
                step === "index" ? "bg-accent text-accent-foreground" : "border border-border"
              }`}
            >
              {loading === "index" ? <Loader2 className="mr-2 inline h-4 w-4 animate-spin" /> : null}
              Index
            </button>
            <Link
              href="/app"
              className={`rounded-md px-4 py-2 text-center text-sm font-medium ${
                step === "ready" ? "bg-accent text-accent-foreground" : "border border-border"
              }`}
            >
              Open chat
            </Link>
          </div>
        </section>

        <section className="space-y-3">
          <h2 className="text-sm font-semibold">Refresh companies already indexed</h2>
          <p className="text-sm text-muted-foreground">
            Sync pulls current EDGAR filings and reindexes them. Leave the ticker blank to refresh the indexed set, or enter tickers to refresh only those.
          </p>
          <button
            type="button"
            disabled={loading !== null}
            onClick={syncIndexed}
            className="rounded-md border border-border px-4 py-2 text-sm font-medium disabled:opacity-50"
          >
            Sync
          </button>
        </section>

        <pre className="min-h-[200px] overflow-x-auto rounded-xl border border-border bg-primary p-4 font-mono text-xs leading-relaxed text-primary-foreground">
          {output}
        </pre>
      </div>
    </div>
  );
}
