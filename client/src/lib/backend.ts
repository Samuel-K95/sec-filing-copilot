const DEFAULT_BACKEND_URL = "http://127.0.0.1:8080";

export function backendUrl(path = ""): string {
  const base = (
    process.env.BACKEND_URL ||
    process.env.NEXT_PUBLIC_BACKEND_URL ||
    DEFAULT_BACKEND_URL
  ).replace(/\/$/, "");
  if (!path) return base;
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}
