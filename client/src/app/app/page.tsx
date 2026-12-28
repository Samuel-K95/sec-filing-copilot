import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AppShell } from "@/components/app-shell";
import { backendUrl } from "@/lib/backend";

async function getUser() {
  const c = await cookies();
  const token = c.get("copilot_session")?.value;
  if (!token) return null;

  try {
    const res = await fetch(backendUrl("/v1/auth/me"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

async function getThreads() {
  const c = await cookies();
  const token = c.get("copilot_session")?.value;
  if (!token) return [];

  try {
    const res = await fetch(backendUrl("/v1/threads"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return [];
    return res.json();
  } catch {
    return [];
  }
}

async function getTickers() {
  const c = await cookies();
  const token = c.get("copilot_session")?.value;
  if (!token) return { indexed: [], seed: [] };

  try {
    const res = await fetch(backendUrl("/v1/tickers"), {
      headers: { Cookie: `copilot_session=${token}` },
    });
    if (!res.ok) return { indexed: [], seed: [] };
    return res.json();
  } catch {
    return { indexed: [], seed: [] };
  }
}

export default async function AppPage() {
  const user = await getUser();
  if (!user) {
    redirect("/login");
  }

  const initialThreads = await getThreads();
  const initialTickers = await getTickers();

  return <AppShell user={user} initialThreads={initialThreads} initialTickers={initialTickers} />;
}
