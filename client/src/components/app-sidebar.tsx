"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  KeyRound,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  Shield,
  User,
  X,
} from "lucide-react";
import { useState } from "react";
import { CitedMark } from "@/components/cited-logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { useToast } from "@/components/toast";
import { cn } from "@/lib/utils";

export function AppSidebar({
  user,
  initialThreads,
  collapsed,
  mobileOpen,
  onToggleCollapsed,
  onCloseMobile,
}: {
  user: any;
  initialThreads: any[];
  collapsed: boolean;
  mobileOpen: boolean;
  onToggleCollapsed: () => void;
  onCloseMobile: () => void;
}) {
  const [threads] = useState(initialThreads);
  const [query, setQuery] = useState("");
  const { toast } = useToast();
  const router = useRouter();
  const pathname = usePathname();
  const filtered = threads.filter((thread) =>
    thread.title.toLowerCase().includes(query.toLowerCase()),
  );

  async function logout() {
    try {
      const csrfReq = await fetch("/v1/auth/csrf");
      const { csrf_token } = await csrfReq.json();
      const res = await fetch("/v1/auth/logout", {
        method: "POST",
        headers: { "X-CSRF-Token": csrf_token },
      });
      if (!res.ok) throw new Error("Could not sign out");
      window.location.href = "/";
    } catch (err: any) {
      toast({
        tone: "error",
        title: "Sign out failed",
        description: err.message || "Try again.",
      });
    }
  }

  function rail(compact: boolean) {
    return (
    <aside
      className={cn(
        "flex h-full flex-col border-r border-border bg-muted/40",
        compact ? "w-[72px]" : "w-64",
      )}
    >
      <div className={cn("flex flex-col gap-2 p-3", compact && "items-center")}>
        <div className={cn("flex items-center gap-2", compact ? "justify-center" : "justify-between")}>
          <Link
            href="/"
            title="Cited"
            onClick={onCloseMobile}
            className="flex items-center gap-2 text-xs font-semibold tracking-widest uppercase text-accent hover:opacity-80"
          >
            <CitedMark />
            {compact ? null : "Cited"}
          </Link>
          <div className="flex items-center gap-1">
            <button
              type="button"
              title="New chat"
              onClick={() => {
                onCloseMobile();
                router.push("/app");
              }}
              className="p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors"
            >
              <Plus className="w-4 h-4" />
            </button>
            <button
              type="button"
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              onClick={onToggleCollapsed}
              className="hidden md:inline-flex p-1.5 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors"
            >
              {compact ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
            </button>
            <button
              type="button"
              title="Close sidebar"
              onClick={onCloseMobile}
              className="md:hidden p-1.5 rounded-md text-muted-foreground hover:text-foreground"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
        <div className={cn(compact ? "flex justify-center" : "")}>
          <ThemeToggle compact={compact} />
        </div>
      </div>

      {!compact && (
        <div className="px-3 pb-3">
          <div className="relative">
            <Search className="w-4 h-4 absolute left-2.5 top-2.5 text-muted-foreground" />
            <input
              type="search"
              placeholder="Search titles..."
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="w-full pl-9 pr-3 py-2 bg-background border border-input rounded-md text-sm focus:outline-none focus:ring-1 focus:ring-ring"
            />
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-2 pb-4 space-y-0.5">
        {filtered.map((thread) => (
          <Link
            key={thread.id}
            href={`/app?id=${thread.id}`}
            title={thread.title}
            onClick={onCloseMobile}
            className={cn(
              "flex rounded-md hover:bg-background transition-colors",
              compact ? "items-center justify-center px-0 py-2" : "flex-col gap-0.5 px-3 py-2",
            )}
          >
            {compact ? (
              <span className="text-[10px] font-semibold tracking-wide text-accent">
                {thread.ticker}
              </span>
            ) : (
              <>
                <span className="font-medium truncate text-sm">{thread.title}</span>
                <span className="text-xs text-muted-foreground">{thread.ticker}</span>
              </>
            )}
          </Link>
        ))}
      </div>

      <div className={cn("border-t border-border p-3 flex flex-col gap-1 text-sm", compact && "items-center")}>
        <Link
          href="/app/settings"
          title="Chat model"
          className={cn(
            "flex items-center gap-2 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors",
            compact ? "justify-center p-2" : "px-3 py-2",
            pathname === "/app/settings" && "text-foreground bg-background",
          )}
        >
          <KeyRound className="w-4 h-4" />
          {!compact && "Chat model"}
        </Link>
        {user.is_admin && (
          <Link
            href="/app/evals"
            title="Evals & Telemetry"
            className={cn(
              "flex items-center gap-2 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors",
              compact ? "justify-center p-2" : "px-3 py-2",
              pathname === "/app/evals" && "text-foreground bg-background",
            )}
          >
            <Settings className="w-4 h-4" />
            {!compact && "Evals & Telemetry"}
          </Link>
        )}
        {user.is_admin && (
          <Link
            href="/app/admin"
            title="Admin Console"
            className={cn(
              "flex items-center gap-2 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors",
              compact ? "justify-center p-2" : "px-3 py-2",
            )}
          >
            <Shield className="w-4 h-4" />
            {!compact && "Admin Console"}
          </Link>
        )}
        <button
          type="button"
          title="Log out"
          onClick={logout}
          className={cn(
            "flex items-center gap-2 rounded-md text-muted-foreground hover:text-foreground hover:bg-background transition-colors text-left",
            compact ? "justify-center p-2" : "px-3 py-2",
          )}
        >
          <LogOut className="w-4 h-4" />
          {!compact && "Log out"}
        </button>
        <div
          className={cn(
            "mt-1 border-t border-border pt-3 flex items-center gap-2 text-muted-foreground",
            compact ? "justify-center" : "px-3",
          )}
        >
          <User className="w-4 h-4" />
          {!compact && <span className="truncate">{user.display_name}</span>}
        </div>
      </div>
    </aside>
    );
  }

  return (
    <>
      <div className="hidden md:flex h-full">{rail(collapsed)}</div>
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-40 flex">
          <button
            type="button"
            aria-label="Close sidebar overlay"
            className="absolute inset-0 bg-black/40"
            onClick={onCloseMobile}
          />
          <div className="relative z-10 h-full w-64">{rail(false)}</div>
        </div>
      )}
    </>
  );
}
