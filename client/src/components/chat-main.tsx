"use client";

import { useState, useRef, useEffect, Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  ArrowUp,
  Check,
  Copy,
  ExternalLink,
  Globe,
  Menu,
  Search,
  Square,
} from "lucide-react";
import { useToast } from "@/components/toast";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";

type AgentChip = { ticker: string; job: string };
type ActivityState = {
  current: string;
  stages: string[];
  agents: AgentChip[];
  agentCount: number;
  webSources: number;
};

const EMPTY_ACTIVITY: ActivityState = {
  current: "Starting the research crew...",
  stages: [],
  agents: [],
  agentCount: 0,
  webSources: 0,
};

const STAGE_ORDER = [
  "guardrail",
  "conversation",
  "filing",
  "planning",
  "decomposing",
  "searching_web",
  "researching",
  "checking_evidence",
  "synthesizing",
  "verifying",
  "persist",
  "cache",
];

const STAGE_LABELS: Record<string, string> = {
  conversation: "Checking the conversation",
  filing: "Starting filing research",
  planning: "Planning the filing research",
  decomposing: "Splitting the question into research jobs",
  searching_web: "Searching the web for context",
  researching: "Researching filings",
  checking_evidence: "Checking evidence",
  synthesizing: "Writing the answer",
  verifying: "Verifying citations",
  persist: "Saving research notes",
  cache: "Loading a cached answer",
  guardrail: "Checking the question",
  final: "Finishing",
};

const JOB_LABELS: Record<string, string> = {
  narrative: "filings",
  numeric: "XBRL",
  research: "research",
};

function stageLabel(data: any): string {
  const stage = String(data?.stage || "");
  const ticker = data?.detail?.ticker || data?.ticker;
  const tickers = Array.isArray(data?.detail?.tickers) ? data.detail.tickers : [];
  const job = data?.detail?.job;
  if (stage === "researching" && ticker) {
    const jobLabel = job ? ` ${JOB_LABELS[job] || job}` : "";
    return `Researching ${ticker}${jobLabel}`;
  }
  if (stage === "researching" && tickers.length > 1) {
    return `Researching ${tickers.join(", ")} filings`;
  }
  if (stage === "searching_web") {
    const count = Number(data?.detail?.sources || 0);
    return count ? `Found ${count} web sources` : STAGE_LABELS.searching_web;
  }
  if (stage === "decomposing") {
    const agents = Number(data?.detail?.agents || 0);
    return agents ? `Launching ${agents} research agents` : STAGE_LABELS.decomposing;
  }
  return STAGE_LABELS[stage] || "Analyzing filings";
}

function payloadOf(message: any): any {
  if (message?.payload && typeof message.payload === "object") return message.payload;
  return message || {};
}

function assistantBody(message: any): string {
  const payload = payloadOf(message);
  if (payload?.status === "abstain") {
    return `**Abstain:** The filings do not support an answer. Reason: ${payload.abstain_reason || "insufficient evidence"}`;
  }
  return (
    payload?.answer ||
    message?.content ||
    payload?.content ||
    "I could not produce a reply. Please try again."
  );
}

function safeHttpUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.toString();
  } catch {
    return null;
  }
  return null;
}

const TICKER_NAMES: Record<string, string> = {
  ALL: "All companies",
  AAPL: "Apple",
  NVDA: "NVIDIA",
  MSFT: "Microsoft",
  JPM: "JPMorgan",
};

function tickerChoices(initialTickers: any, current: string): string[] {
  const seed = initialTickers.seed || ["AAPL", "NVDA", "MSFT", "JPM"];
  const indexed = initialTickers.indexed || [];
  const values = ["ALL", ...seed, ...indexed, current]
    .map((ticker: string) => String(ticker || "").trim().toUpperCase())
    .filter(Boolean);
  return [...new Set(values)];
}

function tickerLabel(option: string): string {
  return TICKER_NAMES[option] ? `${option} · ${TICKER_NAMES[option]}` : option;
}

export function ChatMain({
  user,
  initialTickers,
  onOpenSidebar,
}: {
  user: any;
  initialTickers: any;
  onOpenSidebar?: () => void;
}) {
  return (
    <Suspense fallback={<div className="flex-1 flex items-center justify-center">Loading...</div>}>
      <ChatContent user={user} initialTickers={initialTickers} onOpenSidebar={onOpenSidebar} />
    </Suspense>
  );
}

function ChatContent({
  user,
  initialTickers,
  onOpenSidebar,
}: {
  user: any;
  initialTickers: any;
  onOpenSidebar?: () => void;
}) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const threadId = searchParams.get("id");

  const [ticker, setTicker] = useState("AAPL");
  const [messages, setMessages] = useState<any[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [activity, setActivity] = useState<ActivityState>(EMPTY_ACTIVITY);
  const [copied, setCopied] = useState<number | null>(null);
  const [webSearch, setWebSearch] = useState(true);
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const { toast } = useToast();

  const indexed = initialTickers.indexed || [];
  const options = tickerChoices(initialTickers, ticker);
  const selected = ticker.toUpperCase();
  const missing =
    selected === "ALL"
      ? indexed.length === 0
      : Boolean(selected) && !indexed.includes(selected);

  useEffect(() => {
    const stored = window.localStorage.getItem("copilot-web-search");
    if (stored === "0") setWebSearch(false);
  }, []);

  useEffect(() => {
    if (!missing) return;
    toast({
      tone: "warning",
      title: selected === "ALL" ? "No companies are indexed" : `${selected} is not indexed`,
      description: user.is_admin
        ? "Filing answers need ingested and indexed 10-K / 10-Q chunks. Open Admin to prepare this ticker."
        : "Filing answers need indexed chunks for this ticker. Ask an admin to ingest and index it.",
    });
  }, [missing, selected, toast, user.is_admin]);

  useEffect(() => {
    async function fetchThread() {
      if (!threadId) {
        setMessages([]);
        setTicker("AAPL");
        return;
      }
      try {
        const res = await fetch(`/v1/threads/${threadId}`);
        if (res.ok) {
          const data = await res.json();
          setMessages(data.messages || []);
          setTicker(data.ticker || "AAPL");
        }
      } catch (e) {}
    }
    fetchThread();
  }, [threadId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, activity.current]);

  function applyStatus(data: any) {
    const stage = String(data?.stage || "");
    setActivity((prev) => {
      const stages = prev.stages.includes(stage) || !stage ? prev.stages : [...prev.stages, stage];
      const agents = [...prev.agents];
      const tickerName = data?.detail?.ticker;
      const job = String(data?.detail?.job || "research");
      if (stage === "researching" && tickerName) {
        const exists = agents.some((agent) => agent.ticker === tickerName && agent.job === job);
        if (!exists) agents.push({ ticker: tickerName, job });
      }
      const planned = Number(data?.detail?.agents || 0);
      const webSources =
        stage === "searching_web" ? Number(data?.detail?.sources || 0) : prev.webSources;
      return {
        current: stageLabel(data),
        stages,
        agents,
        agentCount: Math.max(prev.agentCount, planned, agents.length),
        webSources,
      };
    });
  }

  async function onSubmit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!input.trim() || loading) return;

    const content = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content }]);
    setLoading(true);
    setActivity(EMPTY_ACTIVITY);
    abortRef.current = new AbortController();

    try {
      const csrfReq = await fetch("/v1/auth/csrf", { signal: abortRef.current.signal });
      const { csrf_token } = await csrfReq.json();

      let activeThreadId = threadId;
      if (!activeThreadId || activeThreadId === "new") {
        const tReq = await fetch("/v1/threads", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
          body: JSON.stringify({ ticker: ticker.toUpperCase(), title: content.slice(0, 80) }),
          signal: abortRef.current.signal,
        });
        const tData = await tReq.json();
        activeThreadId = tData.id;
        router.push(`/app?id=${activeThreadId}`);
      }

      const res = await fetch(`/v1/threads/${activeThreadId}/messages/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf_token,
        },
        body: JSON.stringify({ content, ticker: ticker.toUpperCase(), web_search: webSearch }),
        signal: abortRef.current.signal,
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(`Error: ${errorData.detail}`);
      }

      if (!res.body) throw new Error("No response body");
      let sawAssistant = false;

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";
        for (const part of parts) {
          const lines = part.split("\n");
          let event = "message";
          let data = null;
          for (const line of lines) {
            if (line.startsWith("event:")) event = line.slice(6).trim();
            if (line.startsWith("data:")) {
              try {
                data = JSON.parse(line.slice(5).trim());
              } catch (e) {}
            }
          }

          if (event === "error" && data) {
            throw new Error(data.detail || "Query failed");
          }

          if (event === "status" && data) {
            applyStatus(data);
          }

          if ((event === "answer" || event === "message") && data) {
            sawAssistant = true;
            const payload = data.payload || data;
            const assistant = {
              role: "assistant",
              content: assistantBody({ content: data.content, payload }),
              payload,
            };
            setMessages((prev) => {
              const next = [...prev];
              if (next.length && next[next.length - 1].role === "assistant") {
                next[next.length - 1] = assistant;
              } else {
                next.push(assistant);
              }
              return next;
            });
          }
        }
      }
      if (!sawAssistant) {
        throw new Error("The assistant returned an empty response.");
      }
    } catch (err: any) {
      if (err?.name === "AbortError") {
        toast({
          tone: "warning",
          title: "Stopped",
          description: "The research run was cancelled.",
        });
      } else {
        toast({
          tone: "error",
          title: "Could not complete that request",
          description: err.message || "The assistant returned an empty response.",
        });
      }
    } finally {
      setLoading(false);
      abortRef.current = null;
    }
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      onSubmit();
    }
  }

  async function onTickerChange(nextTicker: string) {
    const value = nextTicker.toUpperCase();
    setTicker(value);
    if (!threadId || threadId === "new") return;
    try {
      const csrfReq = await fetch("/v1/auth/csrf");
      const { csrf_token } = await csrfReq.json();
      await fetch(`/v1/threads/${threadId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
        body: JSON.stringify({ ticker: value }),
      });
    } catch (e) {}
  }

  async function copyAnswer(index: number, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(index);
      window.setTimeout(() => setCopied(null), 1200);
    } catch {
      toast({ tone: "error", title: "Could not copy", description: "Clipboard access was blocked." });
    }
  }

  return (
    <div className="flex-1 flex flex-col h-full bg-background relative">
      <header className="px-4 md:px-6 py-4 flex items-center justify-between gap-3 border-b border-border bg-background/80 backdrop-blur-sm z-10 sticky top-0">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            className="md:hidden p-2 rounded-md border border-border text-muted-foreground"
            onClick={onOpenSidebar}
            aria-label="Open sidebar"
          >
            <Menu className="w-4 h-4" />
          </button>
          <div className="min-w-0">
            <h2 className="font-semibold text-lg truncate">Filing research</h2>
            <p className="text-sm text-muted-foreground truncate">
              One company per chat, or ALL to run the research crew across indexed companies.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-muted-foreground hidden sm:inline">Ticker</span>
          <Select value={ticker.toUpperCase()} onValueChange={onTickerChange}>
            <SelectTrigger className="w-[180px] md:w-[210px]" aria-label="Company ticker">
              <SelectValue placeholder="Select ticker" />
            </SelectTrigger>
            <SelectContent align="end">
              {options.map((option) => (
                <SelectItem key={option} value={option}>
                  {tickerLabel(option)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 md:px-6 py-8">
        <div className="max-w-3xl mx-auto space-y-6 pb-28">
          {messages.length === 0 && !loading ? (
            <div className="flex flex-col items-center justify-center h-[50vh] text-center space-y-6">
              <div className="w-16 h-16 rounded-2xl bg-accent/10 flex items-center justify-center text-accent">
                <Search size={32} />
              </div>
              <div className="space-y-2">
                <h2 className="text-2xl font-semibold">What should the crew research?</h2>
                <p className="text-sm text-muted-foreground max-w-md mx-auto">
                  Filing claims stay tied to 10-K and 10-Q evidence. Web results add context and sources.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2 max-w-xl">
                <button
                  onClick={() => {
                    onTickerChange("AAPL");
                    setInput("What supply chain risks does Apple disclose in Item 1A?");
                  }}
                  className="px-4 py-2 text-sm bg-muted text-muted-foreground hover:text-foreground rounded-full transition-colors border border-border"
                >
                  AAPL risk factors
                </button>
                <button
                  onClick={() => {
                    onTickerChange("NVDA");
                    setInput("What does NVIDIA latest 10-Q MD&A say about supply constraints?");
                  }}
                  className="px-4 py-2 text-sm bg-muted text-muted-foreground hover:text-foreground rounded-full transition-colors border border-border"
                >
                  NVDA MD&A
                </button>
                <button
                  onClick={() => {
                    onTickerChange("ALL");
                    setInput("Compare supply chain risks across the indexed companies.");
                  }}
                  className="px-4 py-2 text-sm bg-muted text-muted-foreground hover:text-foreground rounded-full transition-colors border border-border"
                >
                  Compare all companies
                </button>
              </div>
            </div>
          ) : (
            messages.map((message, index) => {
              const payload = payloadOf(message);
              const citations = Array.isArray(payload?.citations) ? payload.citations : [];
              const webSources = Array.isArray(payload?.web_sources) ? payload.web_sources : [];
              const body = message.role === "assistant" ? assistantBody(message) : message.content;
              return (
                <div
                  key={message.id || index}
                  className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={cn(
                      "max-w-[90%] rounded-2xl",
                      message.role === "user"
                        ? "px-5 py-3.5 bg-accent/10 text-foreground"
                        : "w-full px-5 py-4 bg-card border border-border shadow-sm",
                    )}
                  >
                    {message.role === "assistant" ? (
                      <div className="space-y-4">
                        <div className="flex items-center justify-between gap-3">
                          <span className="text-[11px] font-semibold tracking-widest uppercase text-accent">
                            Research crew
                          </span>
                          <button
                            type="button"
                            onClick={() => copyAnswer(index, body)}
                            className="p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted"
                            title="Copy answer"
                          >
                            {copied === index ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                        <div className="prose prose-sm dark:prose-invert max-w-none">
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>{body}</ReactMarkdown>
                        </div>
                        {citations.length > 0 && (
                          <div className="space-y-2">
                            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                              Filing citations
                            </p>
                            {citations.map((citation: any, citeIndex: number) => (
                              <div
                                key={`${citation.accession_no || citeIndex}-${citeIndex}`}
                                className="rounded-xl border border-border bg-muted/40 px-3 py-2 text-sm"
                              >
                                <p className="text-xs text-muted-foreground mb-1">
                                  {citation.ticker ? `${citation.ticker} · ` : ""}
                                  {citation.form_type || citation.concept || citation.source || "filing"}
                                  {citation.section ? ` · ${citation.section}` : ""}
                                </p>
                                <p className="text-foreground/90">{citation.excerpt}</p>
                              </div>
                            ))}
                          </div>
                        )}
                        {webSources.length > 0 && (
                          <div className="space-y-2">
                            <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                              Web context
                            </p>
                            {webSources.map((source: any, sourceIndex: number) => {
                              const href = safeHttpUrl(String(source.url || ""));
                              if (!href) return null;
                              return (
                                <a
                                  key={`${href}-${sourceIndex}`}
                                  href={href}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="block rounded-xl border border-border px-3 py-2 hover:bg-muted/50 transition-colors"
                                >
                                  <span className="flex items-center gap-1.5 text-sm font-medium text-accent">
                                    {source.title || href}
                                    <ExternalLink className="w-3.5 h-3.5" />
                                  </span>
                                  {source.snippet ? (
                                    <span className="mt-1 block text-xs text-muted-foreground">
                                      {source.snippet}
                                    </span>
                                  ) : null}
                                </a>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    ) : (
                      <p className="whitespace-pre-wrap">{message.content}</p>
                    )}
                  </div>
                </div>
              );
            })
          )}

          {loading && <AgentActivity activity={activity} />}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="p-4 bg-gradient-to-t from-background via-background to-transparent pt-10 absolute bottom-0 left-0 right-0">
        <div className="max-w-3xl mx-auto relative">
          <form
            onSubmit={onSubmit}
            className="relative flex flex-col bg-card border border-border rounded-xl shadow-sm focus-within:ring-1 focus-within:ring-accent transition-shadow"
          >
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Say hello, or ask about a company's filings..."
              className="w-full max-h-60 min-h-[56px] px-4 py-4 bg-transparent resize-none focus:outline-none text-base disabled:opacity-50"
              rows={1}
              disabled={loading}
            />
            <div className="flex items-center justify-between px-3 pb-3">
              <button
                type="button"
                onClick={() => {
                  setWebSearch((current) => {
                    const next = !current;
                    window.localStorage.setItem("copilot-web-search", next ? "1" : "0");
                    return next;
                  });
                }}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors",
                  webSearch
                    ? "bg-accent/15 text-accent"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted",
                )}
                aria-pressed={webSearch}
                title="Include web search for extra context"
              >
                <Globe className="w-3.5 h-3.5" />
                Web search {webSearch ? "on" : "off"}
              </button>
              <div className="flex items-center gap-2">
                {loading ? (
                  <button
                    type="button"
                    onClick={() => abortRef.current?.abort()}
                    className="p-2 bg-accent/10 text-accent rounded-lg hover:bg-accent/20 transition-colors"
                    title="Stop"
                  >
                    <Square size={18} />
                  </button>
                ) : (
                  <button
                    type="submit"
                    disabled={!input.trim()}
                    className="p-2 bg-accent text-accent-foreground rounded-lg hover:opacity-90 disabled:opacity-50 transition-opacity"
                  >
                    <ArrowUp size={18} />
                  </button>
                )}
              </div>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

function AgentActivity({ activity }: { activity: ActivityState }) {
  const visibleStages = STAGE_ORDER.filter(
    (stage) => activity.stages.includes(stage) || stage === activity.stages[activity.stages.length - 1],
  );
  const stages = visibleStages.length ? visibleStages : activity.stages;
  const count = activity.agentCount || activity.agents.length;

  return (
    <div className="rounded-2xl border border-border bg-card shadow-sm px-5 py-4 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold tracking-widest uppercase text-accent">
            Agent activity
          </p>
          <p className="text-sm font-medium mt-1">{activity.current}</p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-semibold tabular-nums">{count || "—"}</p>
          <p className="text-xs text-muted-foreground">
            {count === 1 ? "agent working" : "agents working"}
          </p>
        </div>
      </div>

      {activity.agents.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {activity.agents.map((agent) => (
            <span
              key={`${agent.ticker}-${agent.job}`}
              className="inline-flex items-center gap-1.5 rounded-full border border-accent/20 bg-accent/10 px-2.5 py-1 text-xs text-accent"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-accent animate-pulse" />
              {agent.ticker} · {JOB_LABELS[agent.job] || agent.job}
            </span>
          ))}
        </div>
      )}

      <ol className="space-y-1.5">
        {stages.map((stage) => {
          const done = activity.stages.includes(stage) && stage !== activity.stages[activity.stages.length - 1];
          const active = stage === activity.stages[activity.stages.length - 1];
          return (
            <li key={stage} className="flex items-center gap-2 text-sm">
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  active ? "bg-accent animate-pulse" : done ? "bg-accent/70" : "bg-border",
                )}
              />
              <span className={active ? "text-foreground" : "text-muted-foreground"}>
                {STAGE_LABELS[stage] || stage}
                {stage === "searching_web" && activity.webSources
                  ? ` · ${activity.webSources} sources`
                  : ""}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
