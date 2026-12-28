"use client";

import { useEffect, useState } from "react";

type Providers = { google: boolean; github: boolean };

export function OAuthButtons() {
  const [providers, setProviders] = useState<Providers>({ google: true, github: false });

  useEffect(() => {
    let cancelled = false;

    async function loadProviders(attempt = 0) {
      try {
        const response = await fetch("/v1/auth/providers");
        if (!response.ok) throw new Error("providers unavailable");
        const payload = (await response.json()) as Providers;
        if (!cancelled) setProviders(payload);
      } catch {
        if (attempt < 4) {
          window.setTimeout(() => loadProviders(attempt + 1), 400 * (attempt + 1));
          return;
        }
      }
    }

    loadProviders();
    return () => {
      cancelled = true;
    };
  }, []);

  if (!providers.google && !providers.github) return null;

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3 text-xs uppercase tracking-widest text-muted-foreground">
        <span className="h-px flex-1 bg-border" />
        or
        <span className="h-px flex-1 bg-border" />
      </div>
      {providers.google ? (
        <a
          href="/v1/auth/oauth/google"
          className="flex w-full items-center justify-center gap-2 rounded-md border border-border bg-background px-4 py-2.5 text-sm font-medium transition-colors hover:bg-muted"
        >
          <GoogleMark />
          Continue with Google
        </a>
      ) : null}
      {providers.github ? (
        <a
          href="/v1/auth/oauth/github"
          className="flex w-full items-center justify-center rounded-md border border-border bg-background px-4 py-2.5 text-sm font-medium transition-colors hover:bg-muted"
        >
          Continue with GitHub
        </a>
      ) : null}
    </div>
  );
}

function GoogleMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.82-.07-1.64-.23-2.43H12v4.6h6.46a5.52 5.52 0 0 1-2.4 3.63v3h3.88c2.27-2.09 3.55-5.17 3.55-8.8z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.97-1.07 7.96-2.93l-3.88-3c-1.08.74-2.47 1.17-4.08 1.17-3.14 0-5.8-2.12-6.75-4.97H1.24v3.09A12 12 0 0 0 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.25 14.27A7.2 7.2 0 0 1 4.87 12c0-.79.14-1.56.38-2.27V6.64H1.24A12 12 0 0 0 0 12c0 1.94.46 3.77 1.24 5.36l4.01-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.76 0 3.34.6 4.59 1.79l3.44-3.44C17.96 1.14 15.24 0 12 0A12 12 0 0 0 1.24 6.64l4.01 3.09C6.2 6.87 8.86 4.75 12 4.75z"
      />
    </svg>
  );
}
