const threadList = document.getElementById("thread-list");
const messagesNode = document.getElementById("messages");
const statusLine = document.getElementById("status-line");
const drawer = document.getElementById("citation-drawer");
const tickerInput = document.getElementById("ticker");
const questionInput = document.getElementById("question");
const emptyIndex = document.getElementById("empty-index");
const stopButton = document.getElementById("stop");
const TICKER_NAMES = {
  ALL: "All companies",
  AAPL: "Apple",
  NVDA: "NVIDIA",
  MSFT: "Microsoft",
  JPM: "JPMorgan",
};

let currentUser = null;
let currentThread = null;
let llmSettings = null;
let indexedTickers = [];
let seedTickers = ["AAPL", "NVDA", "MSFT", "JPM"];
let abortController = null;
let lastAssistantText = "";
const payloads = {};

async function boot() {
  currentUser = await apiJson("/v1/auth/me");
  document.getElementById("user-label").textContent = currentUser.display_name;
  if (currentUser.is_admin) {
    document.getElementById("admin-link").classList.remove("hidden");
    document.getElementById("evals-link").classList.remove("hidden");
  }
  const universe = await apiJson("/v1/tickers");
  indexedTickers = universe.indexed || [];
  seedTickers = universe.seed || seedTickers;
  fillTickerDropdown(tickerInput.value || "AAPL");
  await loadModelPicker();
  await refreshThreads();
  if (!currentThread) {
    await createThread();
  }
}

async function loadModelPicker() {
  llmSettings = await apiJson("/v1/llm/settings");
  const select = document.getElementById("chat-model");
  if (llmSettings.using_operator_default) {
    select.innerHTML = `<option value="">App default · ${escapeHtml(llmSettings.default_model)}</option>`;
    select.disabled = true;
    return;
  }
  select.disabled = false;
  const models = llmSettings.models || [];
  const known = models.some((model) => model.id === llmSettings.chat_model);
  select.innerHTML = models
    .map((model) => `<option value="${escapeHtml(model.id)}">${escapeHtml(model.label)}</option>`)
    .join("");
  if (!known) {
    select.insertAdjacentHTML(
      "beforeend",
      `<option value="${escapeHtml(llmSettings.chat_model)}">${escapeHtml(llmSettings.chat_model)}</option>`
    );
  }
  select.value = llmSettings.chat_model;
}

async function refreshThreads(query = "") {
  const suffix = query ? `?q=${encodeURIComponent(query)}` : "";
  const threads = await apiJson(`/v1/threads${suffix}`);
  threadList.innerHTML = threads
    .map(
      (thread) =>
        `<button type="button" class="thread-item${currentThread && currentThread.id === thread.id ? " active" : ""}" data-id="${thread.id}">
          <strong>${escapeHtml(thread.title)}</strong>
          <span>${escapeHtml(thread.ticker)}</span>
        </button>`
    )
    .join("");
  threadList.querySelectorAll(".thread-item").forEach((button) => {
    button.addEventListener("click", () => openThread(button.dataset.id));
  });
}

function tickerChoices() {
  return [
    ...new Set(["ALL", ...seedTickers, ...indexedTickers].map((ticker) => ticker.toUpperCase())),
  ];
}

function fillTickerDropdown(selected) {
  const tickers = tickerChoices();
  const current = (selected || "AAPL").toUpperCase();
  if (current && !tickers.includes(current)) tickers.push(current);
  tickerInput.innerHTML = tickers
    .map((ticker) => {
      const name = TICKER_NAMES[ticker];
      const label = name ? `${ticker} · ${name}` : ticker;
      return `<option value="${escapeHtml(ticker)}">${escapeHtml(label)}</option>`;
    })
    .join("");
  tickerInput.value = tickers.includes(current) ? current : tickers[0] || "AAPL";
}

async function createThread() {
  currentThread = await apiJson("/v1/threads", {
    method: "POST",
    body: JSON.stringify({ ticker: tickerInput.value.trim() || "AAPL" }),
  });
  await refreshThreads(document.getElementById("thread-search").value.trim());
  await openThread(currentThread.id);
}

async function openThread(threadId) {
  currentThread = await apiJson(`/v1/threads/${threadId}`);
  document.getElementById("thread-title").textContent = currentThread.title;
  fillTickerDropdown(currentThread.ticker);
  document.getElementById("thread-meta").textContent = `Ticker ${currentThread.ticker}. Follow-ups stay in this private thread.`;
  renderMessages(currentThread.messages || []);
  updateIndexState();
  await refreshThreads(document.getElementById("thread-search").value.trim());
}

function updateIndexState() {
  const ticker = tickerInput.value.trim().toUpperCase();
  const missing =
    ticker === "ALL"
      ? indexedTickers.length === 0
      : Boolean(ticker) && !indexedTickers.includes(ticker);
  emptyIndex.classList.toggle("hidden", !missing);
  const copy = document.getElementById("empty-index-copy");
  if (ticker === "ALL") {
    copy.textContent = currentUser?.is_admin
      ? "No companies have indexed filing chunks. Open the admin console to ingest and index them."
      : "No companies are indexed yet. Ask an admin to ingest and index filings.";
    return;
  }
  copy.textContent = currentUser?.is_admin
    ? `${ticker} has no indexed filing chunks. Open the admin console to ingest and index it.`
    : `${ticker} has no indexed filing chunks yet. Ask an admin to ingest and index this ticker.`;
}

function renderMessages(messages) {
  lastAssistantText = "";
  Object.keys(payloads).forEach((key) => delete payloads[key]);
  messagesNode.innerHTML = messages
    .map((message) => renderMessage(message))
    .join("");
  bindCitations();
  messagesNode.scrollTop = messagesNode.scrollHeight;
}

const STAGE_LABELS = {
  conversation: "Checking the conversation…",
  filing: "Starting filing research…",
  planning: "Planning the filing research…",
  decomposing: "Splitting the question into research jobs…",
  searching_web: "Searching the web for context…",
  researching: "Researching filings…",
  checking_evidence: "Checking evidence…",
  synthesizing: "Writing the answer…",
  verifying: "Verifying citations…",
  persist: "Saving research notes…",
  cache: "Loading a cached answer…",
  guardrail: "Checking the question…",
};

function stageLabel(data) {
  const stage = data?.stage || "";
  const ticker = data?.detail?.ticker || data?.ticker;
  const tickers = Array.isArray(data?.detail?.tickers) ? data.detail.tickers : [];
  if (stage === "researching" && ticker) {
    return `Researching ${ticker} filings…`;
  }
  if (stage === "researching" && tickers.length > 1) {
    return `Researching ${tickers.join(", ")} filings…`;
  }
  return STAGE_LABELS[stage] || `Stage: ${stage || "working"}`;
}

function renderMessage(message) {
  if (message.role === "user") {
    return `<article class="bubble user"><p>${escapeHtml(message.content)}</p></article>`;
  }
  lastAssistantText = message.content;
  const payload = message.payload || {};
  payloads[message.id] = payload;
  if (payload.status === "abstain") {
    return `<article class="bubble assistant abstain"><h2>Abstain</h2><p>The filings do not support an answer. Reason: <strong>${escapeHtml(payload.abstain_reason || "")}</strong>.</p></article>`;
  }
  if (payload.status === "chat") {
    return `<article class="bubble assistant"><p>${escapeHtml(payload.answer || message.content)}</p></article>`;
  }
  const claims = (payload.claims || [])
    .map((claim, claimIndex) => {
      const cites = (claim.citations || [])
        .map(
          (citation, citeIndex) =>
            `<button class="cite" data-claim="${claimIndex}" data-cite="${citeIndex}" data-message="${message.id}" type="button">[${escapeHtml(citation.ticker || "")} ${escapeHtml(citation.form_type || "source")} ${escapeHtml(citation.filing_date || "")}]</button>`
        )
        .join("");
      return `<p class="claim">${escapeHtml(claim.text)} ${cites}</p>`;
    })
    .join("");
  const sources = (payload.web_sources || [])
    .filter((source) => /^https?:\/\//i.test(String(source.url || "")))
    .map(
      (source) =>
        `<li><a href="${escapeHtml(source.url || "")}" target="_blank" rel="noreferrer">${escapeHtml(source.title || source.url || "Source")}</a></li>`
    )
    .join("");
  const sourceBlock = sources ? `<div class="web-sources"><h3>Web context</h3><ul>${sources}</ul></div>` : "";
  return `<article class="bubble assistant" data-message="${message.id}">
    <h2>${escapeHtml(payload.ticker || currentThread?.ticker || "")} answer</h2>
    <p>${escapeHtml(payload.answer || message.content)}</p>
    ${claims}
    ${sourceBlock}
  </article>`;
}

function bindCitations() {
  messagesNode.querySelectorAll(".cite").forEach((button) => {
    button.addEventListener("click", () => {
      const payload = payloads[button.dataset.message] || {};
      const claim = payload.claims[Number(button.dataset.claim)];
      const citation = claim.citations[Number(button.dataset.cite)];
      drawer.classList.remove("hidden");
      drawer.innerHTML = `
        <h2>Citation</h2>
        <p><strong>${escapeHtml(citation.ticker || "")} ${escapeHtml(citation.form_type || "")}</strong> ${escapeHtml(citation.filing_date || "")}</p>
        <p>Accession ${escapeHtml(citation.accession_no || "n/a")} · ${escapeHtml(citation.section || citation.concept || "")}</p>
        <p>Span ${citation.char_start ?? "?"}–${citation.char_end ?? "?"}</p>
        <blockquote>${escapeHtml(citation.excerpt || "")}</blockquote>
      `;
    });
  });
}

async function sendMessage(content) {
  if (!currentThread) await createThread();
  const ticker = tickerInput.value.trim().toUpperCase() || currentThread.ticker;
  if (ticker !== currentThread.ticker) {
    currentThread = await apiJson(`/v1/threads/${currentThread.id}`, {
      method: "PATCH",
      body: JSON.stringify({ ticker }),
    });
  }
  messagesNode.insertAdjacentHTML("beforeend", `<article class="bubble user"><p>${escapeHtml(content)}</p></article>`);
  statusLine.textContent = "Checking intent…";
  abortController = new AbortController();
  stopButton.classList.remove("hidden");
  try {
    const response = await api(`/v1/threads/${currentThread.id}/messages/stream`, {
      method: "POST",
      body: JSON.stringify({
        content,
        ticker,
        web_search: document.getElementById("web-search")?.checked !== false,
      }),
      signal: abortController.signal,
    });
    if (!response.ok || !response.body) {
      const payload = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(typeof payload.detail === "string" ? payload.detail : "Query failed");
    }
    await readSse(response.body);
    await openThread(currentThread.id);
  } catch (error) {
    if (error.name === "AbortError") {
      statusLine.textContent = "Generation stopped.";
    } else {
      statusLine.textContent = error.message;
    }
  } finally {
    abortController = null;
    stopButton.classList.add("hidden");
  }
}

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
        statusLine.textContent = stageLabel(event.data);
      } else if (event.event === "answer") {
        statusLine.textContent = event.data.status === "abstain" ? "Abstain" : "Answer ready";
        messagesNode.insertAdjacentHTML(
          "beforeend",
          renderMessage({
            id: "pending-answer",
            role: "assistant",
            content: event.data.answer || "",
            payload: event.data,
          })
        );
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

document.getElementById("new-chat").addEventListener("click", () => createThread());
document.getElementById("thread-search").addEventListener("input", (event) => {
  refreshThreads(event.target.value.trim());
});
document.getElementById("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = questionInput.value.trim();
  if (!content) return;
  questionInput.value = "";
  await sendMessage(content);
});
document.querySelectorAll(".preset").forEach((button) => {
  button.addEventListener("click", () => {
    fillTickerDropdown(button.dataset.ticker);
    questionInput.value = button.dataset.question;
    updateIndexState();
  });
});
document.getElementById("chat-model").addEventListener("change", async (event) => {
  if (!llmSettings || llmSettings.using_operator_default) return;
  const chatModel = event.target.value;
  try {
    llmSettings = await apiJson("/v1/llm/settings", {
      method: "PUT",
      body: JSON.stringify({ chat_model: chatModel }),
    });
    statusLine.textContent = `Chat model set to ${llmSettings.chat_model}.`;
  } catch (error) {
    statusLine.textContent = error.message;
    event.target.value = llmSettings.chat_model;
  }
});
tickerInput.addEventListener("change", async () => {
  updateIndexState();
  if (currentThread) {
    await apiJson(`/v1/threads/${currentThread.id}`, {
      method: "PATCH",
      body: JSON.stringify({ ticker: tickerInput.value.trim().toUpperCase() }),
    });
  }
});
document.getElementById("rename-thread").addEventListener("click", async () => {
  if (!currentThread) return;
  const title = window.prompt("Thread title", currentThread.title);
  if (!title) return;
  currentThread = await apiJson(`/v1/threads/${currentThread.id}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
  document.getElementById("thread-title").textContent = currentThread.title;
  await refreshThreads();
});
document.getElementById("delete-thread").addEventListener("click", async () => {
  if (!currentThread) return;
  await apiJson(`/v1/threads/${currentThread.id}`, { method: "DELETE" });
  currentThread = null;
  await refreshThreads();
  await createThread();
});
document.getElementById("logout").addEventListener("click", async () => {
  await apiJson("/v1/auth/logout", { method: "POST", body: "{}" });
  window.location.href = "/";
});
stopButton.addEventListener("click", () => abortController?.abort());
document.getElementById("copy-answer").addEventListener("click", async () => {
  if (!lastAssistantText) return;
  await navigator.clipboard.writeText(lastAssistantText);
  statusLine.textContent = "Copied the latest answer.";
});
document.getElementById("regenerate").addEventListener("click", async () => {
  if (!currentThread) return;
  statusLine.textContent = "Regenerating…";
  abortController = new AbortController();
  stopButton.classList.remove("hidden");
  try {
    const response = await api(`/v1/threads/${currentThread.id}/regenerate/stream`, {
      method: "POST",
      body: "{}",
      signal: abortController.signal,
    });
    if (!response.ok || !response.body) {
      const payload = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(typeof payload.detail === "string" ? payload.detail : "Regenerate failed");
    }
    await readSse(response.body);
    await openThread(currentThread.id);
  } catch (error) {
    statusLine.textContent = error.name === "AbortError" ? "Generation stopped." : error.message;
  } finally {
    abortController = null;
    stopButton.classList.add("hidden");
  }
});

boot().catch((error) => {
  statusLine.textContent = error.message;
  if (String(error.message).includes("authentication")) {
    window.location.href = "/login";
  }
});
