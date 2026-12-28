"use client";

import { useEffect, useState } from "react";
import { AppSidebar } from "@/components/app-sidebar";
import { ChatMain } from "@/components/chat-main";

const COLLAPSE_KEY = "copilot-sidebar-collapsed";

export function AppShell({
  user,
  initialThreads,
  initialTickers,
}: {
  user: any;
  initialThreads: any[];
  initialTickers: any;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setCollapsed(window.localStorage.getItem(COLLAPSE_KEY) === "1");
  }, []);

  function toggleCollapsed() {
    setCollapsed((current) => {
      const next = !current;
      window.localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0");
      return next;
    });
  }

  return (
    <div className="flex h-screen bg-background overflow-hidden selection:bg-accent/20">
      <AppSidebar
        user={user}
        initialThreads={initialThreads}
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onToggleCollapsed={toggleCollapsed}
        onCloseMobile={() => setMobileOpen(false)}
      />
      <div className="flex-1 flex flex-col min-w-0">
        <ChatMain
          user={user}
          initialTickers={initialTickers}
          onOpenSidebar={() => setMobileOpen(true)}
        />
      </div>
    </div>
  );
}
