const queryPanel = document.getElementById("query-panel");
const evalsPanel = document.getElementById("evals-panel");
const form = document.getElementById("query-form");
const statusLine = document.getElementById("status-line");
const answerCard = document.getElementById("answer-card");
const drawer = document.getElementById("citation-drawer");

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
    tab.classList.add("active");
    const showEvals = tab.dataset.tab === "evals";
    queryPanel.classList.toggle("hidden", showEvals);
    evalsPanel.classList.toggle("hidden", !showEvals);
    if (showEvals) {
      loadTelemetry();
    }
  });
});

document.querySelectorAll(".preset").forEach((button) => {
  button.addEventListener("click", () => {
    document.getElementById("ticker").value = button.dataset.ticker;
    document.getElementById("question").value = button.dataset.question;
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const ticker = document.getElementById("ticker").value;
  const question = document.getElementById("question").value.trim();
  answerCard.classList.add("hidden");
  drawer.classList.add("hidden");
  statusLine.textContent = "Routing question…";
  try {
    const response = await fetch("/v1/query/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker, question }),
    });
    if (!response.ok || !response.body) {
      const payload = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(payload.detail || "Query failed");
    }
    await readSse(response.body);
  } catch (error) {
    statusLine.textContent = error.message;
  }
});

async function readSse(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      const event = parseSse(part);
      if (!event) continue;
      if (event.event === "status") {
        statusLine.textContent = `Stage: ${event.data.stage || "working"}`;
      } else if (event.event === "answer") {
        renderAnswer(event.data);
      } else if (event.event === "error") {
        throw new Error(event.data.detail || "Query failed");
      }
    }
  }
}

function parseSse(block) {
  const lines = block.split("\n");
  const event = { event: "message", data: {} };
  for (const line of lines) {
    if (line.startsWith("event:")) event.event = line.slice(6).trim();
    if (line.startsWith("data:")) event.data = JSON.parse(line.slice(5).trim());
  }
  return event.event ? event : null;
}

function renderAnswer(payload) {
  answerCard.classList.remove("hidden", "abstain");
  if (payload.status === "abstain") {
    answerCard.classList.add("abstain");
    answerCard.innerHTML = `<h2>Abstain</h2><p>The filings do not support an answer. Reason: <strong>${payload.abstain_reason}</strong>.</p>`;
    statusLine.textContent = `Abstained in ${payload.latency_ms ?? "?"} ms`;
    return;
  }
  const claims = (payload.claims || [])
    .map((claim, claimIndex) => {
      const cites = (claim.citations || [])
        .map(
          (citation, citeIndex) =>
            `<button class="cite" data-claim="${claimIndex}" data-cite="${citeIndex}" type="button">[${citation.form_type || "source"} ${citation.filing_date || ""}]</button>`
        )
        .join("");
      return `<p class="claim">${escapeHtml(claim.text)} ${cites}</p>`;
    })
    .join("");
  answerCard.innerHTML = `<h2>${escapeHtml(payload.ticker)} answer</h2><p>${escapeHtml(payload.answer || "")}</p>${claims}`;
  answerCard.querySelectorAll(".cite").forEach((button) => {
    button.addEventListener("click", () => {
      const claim = payload.claims[Number(button.dataset.claim)];
      const citation = claim.citations[Number(button.dataset.cite)];
      drawer.classList.remove("hidden");
      drawer.innerHTML = `
        <h2>Citation</h2>
        <p><strong>${escapeHtml(citation.form_type || "")}</strong> ${escapeHtml(citation.filing_date || "")}</p>
        <p>Accession ${escapeHtml(citation.accession_no || "n/a")} · ${escapeHtml(citation.section || citation.concept || "")}</p>
        <p>Span ${citation.char_start ?? "?"}–${citation.char_end ?? "?"}</p>
        <blockquote>${escapeHtml(citation.excerpt || "")}</blockquote>
      `;
    });
  });
  statusLine.textContent = `Answered in ${payload.latency_ms ?? "?"} ms · cache ${payload.cache_hit ? "hit" : "miss"}`;
}

async function loadTelemetry() {
  const [telemetry, evals] = await Promise.all([
    fetch("/v1/telemetry").then((response) => response.json()),
    fetch("/v1/evals/latest").then((response) => response.json()),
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

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}
