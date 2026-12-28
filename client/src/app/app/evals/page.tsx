import Link from "next/link";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { backendUrl } from "@/lib/backend";

async function getEvals(token: string) {
  try {
    const res = await fetch(backendUrl("/v1/evals/latest"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

async function getTelemetry(token: string) {
  try {
    const res = await fetch(backendUrl("/v1/telemetry"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

async function getUser(token: string) {
  try {
    const res = await fetch(backendUrl("/v1/auth/me"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export default async function EvalsPage() {
  const c = await cookies();
  const token = c.get("copilot_session")?.value;
  if (!token) redirect("/login");

  const user = await getUser(token);
  if (!user) redirect("/login");
  if (!user.is_admin) redirect("/app");

  const [evals, telemetry] = await Promise.all([getEvals(token), getTelemetry(token)]);

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="max-w-4xl mx-auto space-y-10">
        <header className="flex items-center justify-between border-b border-border pb-6">
          <div>
            <p className="text-xs font-semibold tracking-widest uppercase text-accent mb-1">Signed-in workspace</p>
            <h1 className="text-2xl font-bold">Evals & Telemetry</h1>
          </div>
          <Link href="/app" className="flex items-center gap-2 px-4 py-2 text-sm border border-border rounded-md hover:bg-muted transition-colors">
            <ArrowLeft className="w-4 h-4" /> Back to chat
          </Link>
        </header>

        {telemetry ? (
          <section className="grid grid-cols-2 md:grid-cols-5 gap-4">
            <div className="p-4 rounded-lg bg-card border border-border">
              <span className="text-xs text-muted-foreground block mb-1">Requests</span>
              <strong className="text-xl">{telemetry.requests}</strong>
            </div>
            <div className="p-4 rounded-lg bg-card border border-border">
              <span className="text-xs text-muted-foreground block mb-1">Cache hit rate</span>
              <strong className="text-xl">{telemetry.cache_hit_rate}</strong>
            </div>
            <div className="p-4 rounded-lg bg-card border border-border">
              <span className="text-xs text-muted-foreground block mb-1">Median TTFT</span>
              <strong className="text-xl">{telemetry.median_ttft_ms ?? "—"} ms</strong>
            </div>
            <div className="p-4 rounded-lg bg-card border border-border">
              <span className="text-xs text-muted-foreground block mb-1">Median latency</span>
              <strong className="text-xl">{telemetry.median_latency_ms ?? "—"} ms</strong>
            </div>
            <div className="p-4 rounded-lg bg-card border border-border">
              <span className="text-xs text-muted-foreground block mb-1">Total cost</span>
              <strong className="text-xl">${telemetry.total_cost_usd}</strong>
            </div>
          </section>
        ) : (
          <p className="text-muted-foreground">Unable to load telemetry.</p>
        )}

        <section>
          <h2 className="text-lg font-semibold mb-4">Latest eval gates</h2>
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full text-sm text-left">
              <thead className="bg-muted text-muted-foreground border-b border-border">
                <tr>
                  <th className="px-4 py-3 font-medium">Gate</th>
                  <th className="px-4 py-3 font-medium">Value</th>
                  <th className="px-4 py-3 font-medium">Threshold</th>
                  <th className="px-4 py-3 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {evals?.gates ? Object.entries(evals.gates).map(([name, gate]: any) => (
                  <tr key={name}>
                    <td className="px-4 py-3 capitalize">{name}</td>
                    <td className="px-4 py-3">{gate.value}</td>
                    <td className="px-4 py-3">{gate.min}</td>
                    <td className={`px-4 py-3 font-medium ${gate.passed ? "text-accent" : "text-warn"}`}>
                      {gate.passed ? "Pass" : "Fail"}
                    </td>
                  </tr>
                )) : (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-muted-foreground">No eval run recorded yet</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section>
          <h2 className="text-lg font-semibold mb-4">Recent traces</h2>
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full text-sm text-left">
              <thead className="bg-muted text-muted-foreground border-b border-border">
                <tr>
                  <th className="px-4 py-3 font-medium">Ticker</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Cache</th>
                  <th className="px-4 py-3 font-medium">TTFT ms</th>
                  <th className="px-4 py-3 font-medium">Latency ms</th>
                  <th className="px-4 py-3 font-medium">Cost USD</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {telemetry?.recent?.map((trace: any, i: number) => (
                  <tr key={i}>
                    <td className="px-4 py-3">{trace.ticker}</td>
                    <td className="px-4 py-3">{trace.status}</td>
                    <td className="px-4 py-3">{String(trace.cache_hit)}</td>
                    <td className="px-4 py-3">{trace.ttft_ms ?? "—"}</td>
                    <td className="px-4 py-3">{trace.latency_ms ?? "—"}</td>
                    <td className="px-4 py-3">${trace.cost_usd ?? "—"}</td>
                  </tr>
                )) || (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-muted-foreground">No recent traces</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
