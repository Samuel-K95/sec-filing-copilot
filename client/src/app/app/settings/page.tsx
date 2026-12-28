"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2 } from "lucide-react";
import { useToast } from "@/components/toast";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

type ChatModel = { id: string; label: string; vendor: string };

type LlmSettings = {
  provider: string;
  chat_model: string;
  has_key: boolean;
  key_last4?: string | null;
  using_operator_default: boolean;
  default_model: string;
  models: ChatModel[];
};

export default function SettingsPage() {
  const router = useRouter();
  const { toast } = useToast();
  const [settings, setSettings] = useState<LlmSettings | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [chatModel, setChatModel] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState<"save" | "clear" | null>(null);

  function applySettings(payload: LlmSettings) {
    setSettings(payload);
    const known = payload.models.some((model) => model.id === payload.chat_model);
    if (payload.using_operator_default) {
      setChatModel(payload.models[0]?.id || "");
      setCustomModel("");
      return;
    }
    if (known) {
      setChatModel(payload.chat_model);
      setCustomModel("");
    } else {
      setChatModel(payload.models[0]?.id || "");
      setCustomModel(payload.chat_model);
    }
  }

  useEffect(() => {
    async function load() {
      const res = await fetch("/v1/llm/settings");
      if (res.status === 401) {
        router.replace("/login");
        return;
      }
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Could not load model settings");
      }
      applySettings(data);
    }
    load().catch((err: Error) => {
      setError(err.message || "Could not load model settings");
    });
  }, [router]);

  function selectedModel() {
    return customModel.trim() || chatModel;
  }

  async function csrfToken() {
    const csrfReq = await fetch("/v1/auth/csrf");
    const { csrf_token } = await csrfReq.json();
    return csrf_token as string;
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    const model = selectedModel();
    if (!model) {
      setError("Pick a chat model.");
      return;
    }
    if (!apiKey.trim() && settings?.using_operator_default) {
      setError("Paste an OpenRouter API key first.");
      return;
    }
    setLoading("save");
    try {
      const csrf_token = await csrfToken();
      const res = await fetch("/v1/llm/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf_token },
        body: JSON.stringify({
          api_key: apiKey.trim() || null,
          chat_model: model,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Could not save model settings");
      }
      setApiKey("");
      applySettings(data);
      toast({
        tone: "success",
        title: "Model settings saved",
        description: `Chat will use ${data.chat_model} with your OpenRouter key.`,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not save model settings";
      setError(message);
      toast({ tone: "error", title: "Save failed", description: message });
    } finally {
      setLoading(null);
    }
  }

  async function useAppDefault() {
    setError("");
    setLoading("clear");
    try {
      const csrf_token = await csrfToken();
      const res = await fetch("/v1/llm/settings", {
        method: "DELETE",
        headers: { "X-CSRF-Token": csrf_token },
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Could not clear model settings");
      }
      setApiKey("");
      applySettings(data);
      toast({
        tone: "success",
        title: "Using the app default",
        description: `Chat is back on ${data.default_model}.`,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Could not clear model settings";
      setError(message);
      toast({ tone: "error", title: "Reset failed", description: message });
    } finally {
      setLoading(null);
    }
  }

  const status = !settings
    ? "Loading current settings..."
    : settings.using_operator_default
      ? `Using the app default chat model (${settings.default_model}). Paste an OpenRouter key to use your own model.`
      : `Using ${settings.chat_model} with your OpenRouter key ending in ${settings.key_last4}.`;
  const vendors = Array.from(new Set((settings?.models || []).map((model) => model.vendor)));

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      <div className="mx-auto max-w-2xl space-y-8">
        <header className="flex items-center justify-between border-b border-border pb-6">
          <div>
            <p className="mb-1 text-xs font-semibold uppercase tracking-widest text-accent">Signed-in workspace</p>
            <h1 className="text-2xl font-bold">Your chat model</h1>
          </div>
          <Link href="/app" className="flex items-center gap-2 rounded-md border border-border px-4 py-2 text-sm transition-colors hover:bg-muted">
            <ArrowLeft className="h-4 w-4" /> Back to chat
          </Link>
        </header>

        <section className="space-y-5 rounded-xl border border-border bg-card p-5">
          <p className="text-sm text-muted-foreground">
            Paste an OpenRouter API key, then pick the chat model that should route questions and write cited answers.
            Filing search still uses the app embedding model.
          </p>
          <p className="text-sm">{status}</p>
          <form onSubmit={save} className="space-y-4">
            <div className="space-y-2">
              <label htmlFor="api-key" className="text-sm font-medium">OpenRouter API key</label>
              <input
                id="api-key"
                type="password"
                autoComplete="off"
                placeholder={settings?.has_key ? "Leave blank to keep the saved key" : "sk-or-v1-…"}
                value={apiKey}
                onChange={(event) => setApiKey(event.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              />
              <p className="text-xs text-muted-foreground">
                {settings?.has_key
                  ? `Saved key ends in ${settings.key_last4}. Leave the key field blank to keep it and only change the model.`
                  : "The key is stored encrypted. After save, only the last 4 characters are shown."}
              </p>
            </div>
            <div className="space-y-2">
              <label htmlFor="chat-model" className="text-sm font-medium">Chat model</label>
              <Select value={chatModel || undefined} onValueChange={setChatModel} disabled={!settings}>
                <SelectTrigger id="chat-model" className="h-10 w-full" aria-label="Chat model">
                  <SelectValue placeholder="Select a chat model" />
                </SelectTrigger>
                <SelectContent className="max-h-80">
                  {vendors.map((vendor) => (
                    <SelectGroup key={vendor}>
                      <SelectLabel>{vendor}</SelectLabel>
                      {(settings?.models || [])
                        .filter((model) => model.vendor === vendor)
                        .map((model) => (
                          <SelectItem key={model.id} value={model.id}>
                            {model.label}
                          </SelectItem>
                        ))}
                    </SelectGroup>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <label htmlFor="custom-model" className="text-sm font-medium">Custom OpenRouter model id</label>
              <input
                id="custom-model"
                type="text"
                maxLength={128}
                placeholder="optional, e.g. openai/gpt-6.3-astra"
                value={customModel}
                onChange={(event) => setCustomModel(event.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              />
            </div>
            {error ? <p className="text-sm text-red-600">{error}</p> : null}
            <div className="flex flex-col gap-3 sm:flex-row">
              <button
                type="submit"
                disabled={loading !== null || !settings}
                className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-foreground disabled:opacity-50"
              >
                {loading === "save" ? <Loader2 className="mr-2 inline h-4 w-4 animate-spin" /> : null}
                Save model settings
              </button>
              <button
                type="button"
                disabled={loading !== null || !settings}
                onClick={useAppDefault}
                className="rounded-md border border-border px-4 py-2 text-sm font-medium disabled:opacity-50"
              >
                {loading === "clear" ? <Loader2 className="mr-2 inline h-4 w-4 animate-spin" /> : null}
                Use app default
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
