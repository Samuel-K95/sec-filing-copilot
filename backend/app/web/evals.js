async function loadTelemetry() {
  const [telemetry, evals] = await Promise.all([
    apiJson("/v1/telemetry"),
    apiJson("/v1/evals/latest"),
  ]);
  const cards = [
    ["Requests", telemetry.requests],
    ["Cache hit rate", telemetry.cache_hit_rate],
    ["Median TTFT ms", telemetry.median_ttft_ms ?? "—"],
    ["Median latency ms", telemetry.median_latency_ms ?? "—"],
    ["Total cost USD", telemetry.total_cost_usd],
  ];
  document.getElementById("metric-cards").innerHTML = cards
    .map(([label, value]) => `<article><span>${label}</span><strong>${value}</strong></article>`)
    .join("");
  const gates = evals.gates || {};
  document.querySelector("#eval-table tbody").innerHTML = Object.entries(gates)
    .map(([name, gate]) => {
      const result = gate.passed ? "pass" : "fail";
      return `<tr><td>${name}</td><td>${gate.value}</td><td>${gate.min}</td><td class="${result}">${result}</td></tr>`;
    })
    .join("") || `<tr><td colspan="4">${evals.detail || "No eval run recorded yet"}</td></tr>`;
  document.querySelector("#trace-table tbody").innerHTML = (telemetry.recent || [])
    .map(
      (trace) =>
        `<tr><td>${trace.ticker}</td><td>${trace.status || ""}</td><td>${trace.cache_hit}</td><td>${trace.ttft_ms ?? ""}</td><td>${trace.latency_ms ?? ""}</td><td>${trace.cost_usd ?? ""}</td></tr>`
    )
    .join("");
}

loadTelemetry().catch((error) => {
  document.getElementById("metric-cards").innerHTML = `<article>${escapeHtml(error.message)}</article>`;
});
