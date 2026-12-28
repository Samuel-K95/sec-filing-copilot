const statusNode = document.getElementById("settings-status");
const errorNode = document.getElementById("settings-error");
const modelSelect = document.getElementById("chat-model");
const customModel = document.getElementById("custom-model");
const apiKeyInput = document.getElementById("api-key");
const keyHint = document.getElementById("key-hint");

function selectedModel() {
  const custom = customModel.value.trim();
  return custom || modelSelect.value;
}

function fillModels(models, current) {
  modelSelect.innerHTML = models
    .map((model) => `<option value="${escapeHtml(model.id)}">${escapeHtml(model.vendor)} · ${escapeHtml(model.label)}</option>`)
    .join("");
  const known = models.some((model) => model.id === current);
  if (known) {
    modelSelect.value = current;
    customModel.value = "";
  } else if (current) {
    customModel.value = current;
  }
}

function renderSettings(payload) {
  fillModels(payload.models || [], payload.using_operator_default ? payload.models?.[0]?.id : payload.chat_model);
  if (payload.using_operator_default) {
    statusNode.textContent = `Using the app default chat model (${payload.default_model}). Paste an OpenRouter key to use your own model.`;
    keyHint.textContent = "The key is stored encrypted. After save, only the last 4 characters are shown.";
    apiKeyInput.placeholder = "sk-or-v1-…";
  } else {
    statusNode.textContent = `Using ${payload.chat_model} with your OpenRouter key ending in ${payload.key_last4}.`;
    keyHint.textContent = `Saved key ends in ${payload.key_last4}. Leave the key field blank to keep it and only change the model.`;
    apiKeyInput.placeholder = "Leave blank to keep the saved key";
  }
}

async function loadSettings() {
  const payload = await apiJson("/v1/llm/settings");
  renderSettings(payload);
}

document.getElementById("llm-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  errorNode.classList.add("hidden");
  try {
    const payload = await apiJson("/v1/llm/settings", {
      method: "PUT",
      body: JSON.stringify({
        api_key: apiKeyInput.value.trim() || null,
        chat_model: selectedModel(),
      }),
    });
    apiKeyInput.value = "";
    renderSettings(payload);
  } catch (error) {
    showError(errorNode, error.message);
  }
});

document.getElementById("clear-key").addEventListener("click", async () => {
  errorNode.classList.add("hidden");
  try {
    const payload = await apiJson("/v1/llm/settings", { method: "DELETE" });
    apiKeyInput.value = "";
    customModel.value = "";
    renderSettings(payload);
  } catch (error) {
    showError(errorNode, error.message);
  }
});

loadSettings().catch((error) => {
  statusNode.textContent = error.message;
  if (String(error.message).includes("authentication")) {
    window.location.href = "/login";
  }
});
