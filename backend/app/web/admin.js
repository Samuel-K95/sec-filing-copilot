const output = document.getElementById("admin-output");

function tickers() {
  return document
    .getElementById("tickers")
    .value.split(",")
    .map((item) => item.trim().toUpperCase())
    .filter(Boolean);
}

async function refreshUniverse() {
  const payload = await apiJson("/v1/tickers");
  document.getElementById("universe").textContent =
    `Seed: ${payload.seed.join(", ") || "none"} · Indexed: ${payload.indexed.join(", ") || "none"}`;
}

async function runAction(path, body) {
  output.textContent = "Working…";
  try {
    const payload = await apiJson(path, { method: "POST", body: JSON.stringify(body) });
    output.textContent = JSON.stringify(payload, null, 2);
    await refreshUniverse();
  } catch (error) {
    output.textContent = error.message;
  }
}

document.getElementById("ingest").addEventListener("click", () => {
  const selected = tickers();
  runAction("/v1/ingest", selected.length ? { tickers: selected } : {});
});
document.getElementById("index").addEventListener("click", () => {
  const selected = tickers();
  runAction("/v1/index", selected.length ? { tickers: selected } : {});
});
document.getElementById("eval").addEventListener("click", () => {
  runAction("/v1/evals/run", { live: false });
});

refreshUniverse().catch((error) => {
  output.textContent = error.message;
});
