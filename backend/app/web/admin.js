const output = document.getElementById("admin-output");
const guide = document.getElementById("guide");
let step = "ingest";
let prepared = [];

function tickers() {
  return document
    .getElementById("tickers")
    .value.split(",")
    .map((item) => item.trim().toUpperCase())
    .filter(Boolean);
}

function label() {
  const working = prepared.length ? prepared : tickers();
  return working.join(", ") || "the ticker";
}

function paintSteps() {
  for (const name of ["ingest", "index", "ready"]) {
    document.getElementById(`step-${name}`).classList.toggle("active", name === step);
  }
  if (step === "ingest") guide.textContent = `Next: ingest ${label()} from EDGAR.`;
  if (step === "index") guide.textContent = `Ingest finished. Index ${label()} so chat can use it.`;
  if (step === "ready") guide.textContent = `${label()} is indexed. Open chat and select it.`;
}

async function refreshUniverse() {
  const payload = await apiJson("/v1/tickers");
  document.getElementById("universe").textContent =
    `Seed: ${payload.seed.join(", ") || "none"} · Indexed: ${payload.indexed.join(", ") || "none"}`;
}

async function runAction(path, body, nextStep) {
  output.textContent = "Working…";
  try {
    const payload = await apiJson(path, { method: "POST", body: JSON.stringify(body) });
    output.textContent = JSON.stringify(payload, null, 2);
    if (nextStep) step = nextStep;
    paintSteps();
    await refreshUniverse();
  } catch (error) {
    output.textContent = error.message;
  }
}

document.getElementById("tickers").addEventListener("input", (event) => {
  event.target.value = event.target.value.toUpperCase();
  step = "ingest";
  prepared = [];
  paintSteps();
});

document.getElementById("ingest").addEventListener("click", () => {
  const selected = tickers();
  if (!selected.length) {
    guide.textContent = "Enter a ticker such as TSLA, then ingest it.";
    return;
  }
  prepared = selected;
  runAction("/v1/ingest", { tickers: selected }, "index");
});

document.getElementById("index").addEventListener("click", () => {
  const selected = prepared.length ? prepared : tickers();
  if (!selected.length) {
    guide.textContent = "Enter a ticker such as TSLA, then ingest it.";
    return;
  }
  if (step === "ingest") {
    guide.textContent = `Ingest ${selected.join(", ")} from EDGAR before indexing.`;
    return;
  }
  runAction("/v1/index", { tickers: selected }, "ready");
});

document.getElementById("sync").addEventListener("click", () => {
  const selected = tickers();
  runAction("/v1/sync", selected.length ? { tickers: selected } : {});
});

refreshUniverse()
  .then(paintSteps)
  .catch((error) => {
    output.textContent = error.message;
  });
