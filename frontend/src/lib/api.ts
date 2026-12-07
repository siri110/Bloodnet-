export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const TOKEN_KEY = "bloodnet_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (res.status === 401) {
    clearToken();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.href = "/login";
    }
  }
  if (!res.ok) {
    let detail = "Request failed";
    try {
      const body = await res.json();
      detail = body.detail || JSON.stringify(body);
    } catch {
      detail = await res.text();
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  if (res.headers.get("content-type")?.includes("text/csv")) {
    return (await res.blob()) as T;
  }
  if (res.status === 204) return null as T;
  return res.json();
}

export type UserRole =
  | "central_admin"
  | "hospital_admin"
  | "blood_bank_admin"
  | "donor"
  | "read_only";

export type User = {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  hospital_id: number | null;
  hospital_name: string | null;
  facility_type?: string | null;
  donor_id?: number | null;
};

export const canWrite = (role?: string) =>
  role === "central_admin" || role === "hospital_admin" || role === "blood_bank_admin";
export const isCentral = (role?: string) => role === "central_admin";
export const isDonor = (role?: string) => role === "donor";
export const isBloodBank = (role?: string) => role === "blood_bank_admin";
