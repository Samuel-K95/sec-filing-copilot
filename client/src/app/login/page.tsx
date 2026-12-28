"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { CitedMark } from "@/components/cited-logo";
import { useToast } from "@/components/toast";
import { ThemeToggle } from "@/components/theme-toggle";
import { OAuthButtons } from "@/components/oauth-buttons";

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-background" />}>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [loading, setLoading] = useState(false);
  const { toast } = useToast();

  useEffect(() => {
    if (searchParams.get("error") === "oauth") {
      toast({
        tone: "error",
        title: "Google sign-in failed",
        description: "Try again, or sign in with email and password.",
      });
    }
  }, [searchParams, toast]);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);

    const formData = new FormData(e.currentTarget);
    const email = formData.get("email");
    const password = formData.get("password");

    try {
      const csrfReq = await fetch("/v1/auth/csrf");
      const { csrf_token } = await csrfReq.json();

      const res = await fetch("/v1/auth/login", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf_token,
        },
        body: JSON.stringify({ email, password }),
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "Failed to sign in");
      }

      toast({
        tone: "success",
        title: "Signed in",
        description: "Your private filing threads are ready.",
      });
      router.push("/app");
      router.refresh();
    } catch (err: any) {
      toast({
        tone: "error",
        title: "Sign in failed",
        description: err.message || "Check your email and password.",
      });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative min-h-screen flex items-center justify-center p-6 bg-background">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>
      <main className="w-full max-w-sm p-8 border border-border rounded-xl bg-card shadow-sm">
        <div className="mb-8">
          <Link href="/" className="mb-2 inline-flex items-center gap-2 text-xs font-semibold tracking-widest uppercase text-accent">
            <CitedMark />
            Cited
          </Link>
          <h1 className="text-2xl font-bold">Sign in</h1>
          <p className="text-muted-foreground mt-1 text-sm">Open your private filing research threads.</p>
        </div>

        <form onSubmit={onSubmit} className="space-y-4">
          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="email">Email</label>
            <input
              id="email"
              name="email"
              type="email"
              required
              className="w-full px-3 py-2 border border-input rounded-md focus:outline-none focus:ring-2 focus:ring-ring bg-background text-sm transition-shadow"
            />
          </div>
          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="password">Password</label>
            <input
              id="password"
              name="password"
              type="password"
              required
              minLength={8}
              className="w-full px-3 py-2 border border-input rounded-md focus:outline-none focus:ring-2 focus:ring-ring bg-background text-sm transition-shadow"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full flex items-center justify-center py-2.5 px-4 bg-accent text-accent-foreground rounded-md text-sm font-medium hover:opacity-90 transition-opacity disabled:opacity-50"
          >
            {loading ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : null}
            Sign in
          </button>
        </form>

        <div className="mt-6">
          <OAuthButtons />
        </div>

        <div className="mt-8 space-y-4 text-center text-sm text-muted-foreground">
          <p>No account? <Link href="/register" className="text-accent hover:underline">Create one</Link></p>
          <p><Link href="/" className="hover:underline">Back to the landing page</Link></p>
        </div>
      </main>
    </div>
  );
}
