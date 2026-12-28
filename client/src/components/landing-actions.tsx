"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useToast } from "@/components/toast";

async function logout() {
  const csrfReq = await fetch("/v1/auth/csrf");
  const { csrf_token } = await csrfReq.json();
  const res = await fetch("/v1/auth/logout", {
    method: "POST",
    headers: { "X-CSRF-Token": csrf_token },
  });
  if (!res.ok) throw new Error("Could not sign out");
  window.location.href = "/";
}

export function LandingNav({ signedIn }: { signedIn: boolean }) {
  const { toast } = useToast();

  async function onLogout() {
    try {
      await logout();
    } catch (err) {
      toast({
        tone: "error",
        title: "Sign out failed",
        description: err instanceof Error ? err.message : "Try again.",
      });
    }
  }

  if (signedIn) {
    return (
      <>
        <Link href="/app" className="text-sm font-medium text-muted-foreground hover:text-foreground transition-colors">
          Open workspace
        </Link>
        <button
          type="button"
          onClick={onLogout}
          className="text-sm font-medium px-4 py-2 bg-foreground text-background rounded-full hover:opacity-90 transition-opacity"
        >
          Log out
        </button>
      </>
    );
  }

  return (
    <>
      <Link href="/login" className="text-sm font-medium text-muted-foreground hover:text-foreground transition-colors">
        Sign in
      </Link>
      <Link href="/register" className="text-sm font-medium px-4 py-2 bg-foreground text-background rounded-full hover:opacity-90 transition-opacity">
        Get Started
      </Link>
    </>
  );
}

export function LandingHeroActions({ signedIn }: { signedIn: boolean }) {
  if (signedIn) {
    return (
      <Link href="/app" className="w-full sm:w-auto px-8 py-4 bg-accent text-white rounded-full font-medium hover:shadow-lg hover:shadow-accent/20 hover:-translate-y-0.5 transition-all duration-300 flex items-center justify-center gap-2 group">
        Open Chat Workspace
        <ArrowRight size={18} className="group-hover:translate-x-1 transition-transform" />
      </Link>
    );
  }

  return (
    <>
      <Link href="/register" className="w-full sm:w-auto px-8 py-4 bg-accent text-white rounded-full font-medium hover:shadow-lg hover:shadow-accent/20 hover:-translate-y-0.5 transition-all duration-300 flex items-center justify-center gap-2 group">
        Open Chat Workspace
        <ArrowRight size={18} className="group-hover:translate-x-1 transition-transform" />
      </Link>
      <Link href="/login" className="w-full sm:w-auto px-8 py-4 bg-card text-foreground border border-border rounded-full font-medium hover:bg-muted transition-colors flex items-center justify-center">
        Sign In
      </Link>
    </>
  );
}

export function LandingFooterAction({ signedIn }: { signedIn: boolean }) {
  if (signedIn) {
    return (
      <Link href="/app" className="inline-flex items-center justify-center gap-2 px-8 py-4 bg-background text-foreground rounded-full font-semibold hover:scale-105 transition-transform duration-300">
        Open workspace
      </Link>
    );
  }

  return (
    <Link href="/register" className="inline-flex items-center justify-center gap-2 px-8 py-4 bg-background text-foreground rounded-full font-semibold hover:scale-105 transition-transform duration-300">
      Create your account
    </Link>
  );
}
