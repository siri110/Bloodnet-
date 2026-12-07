"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { Activity } from "lucide-react";
import { api, setToken } from "@/lib/api";
import { Button, Field, inputClass } from "@/components/ui";

const DEMOS = [
  { role: "Admin Portal (Central)", email: "admin@bloodnet.demo" },
  { role: "Hospital Portal (City General)", email: "hospital@citygeneral.demo" },
  { role: "Blood Bank Portal (Metro Central)", email: "bloodbank@bloodnet.demo" },
  { role: "Donor Portal (O- Donor)", email: "donor@bloodnet.demo" },
  { role: "Read-only viewer", email: "viewer@bloodnet.demo" },
];

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("admin@bloodnet.demo");
  const [password, setPassword] = useState("BloodNet#Demo1");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      const data = await api<{ access_token: string }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setToken(data.access_token);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-[#7a1f2b] p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <Activity />
          <span className="text-sm tracking-[0.3em]">BLOODNET</span>
        </div>
        <div>
          <h1 className="max-w-md text-4xl font-semibold leading-tight">
            Predictive blood shortage management across hospitals, blood banks, and donors.
          </h1>
          <p className="mt-4 max-w-md text-white/80">
            Forecast demand, monitor FEFO inventory, optimize inter-bank transfers, and match eligible donors in real time.
          </p>
        </div>
        <p className="text-sm text-white/70">Academic operations-management demonstration — not a clinical system.</p>
      </div>
      <div className="flex items-center justify-center bg-[#f4f2f1] p-6">
        <form onSubmit={onSubmit} className="w-full max-w-md rounded-3xl border border-[#eadfdf] bg-white p-8 shadow-sm">
          <p className="text-xs uppercase tracking-[0.2em] text-[#9a4a55]">Secure access</p>
          <h2 className="mt-2 text-2xl font-semibold">Sign in to BloodNet</h2>
          <div className="mt-6 space-y-4">
            <Field label="Email">
              <input className={inputClass} value={email} onChange={(e) => setEmail(e.target.value)} type="email" required />
            </Field>
            <Field label="Password">
              <input className={inputClass} value={password} onChange={(e) => setPassword(e.target.value)} type="password" required />
            </Field>
          </div>
          {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
          <div className="mt-6 flex items-center justify-between gap-3">
            <Button type="submit" disabled={loading}>
              {loading ? "Signing in..." : "Sign in"}
            </Button>
            <Link href="/register" className="text-sm font-medium text-[#7a1f2b] hover:underline">
              Register as a Donor →
            </Link>
          </div>
          <div className="mt-8">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Demo portal accounts</p>
            <p className="mt-1 text-xs text-slate-500">Password for every demo role: BloodNet#Demo1</p>
            <div className="mt-3 space-y-2">
              {DEMOS.map((d) => (
                <button
                  key={d.email}
                  type="button"
                  onClick={() => setEmail(d.email)}
                  className="flex w-full items-center justify-between rounded-xl border border-slate-200 px-3 py-2 text-left text-sm hover:bg-slate-50"
                >
                  <span>{d.role}</span>
                  <span className="text-xs text-slate-500">{d.email}</span>
                </button>
              ))}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
