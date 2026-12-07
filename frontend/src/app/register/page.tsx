"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { Activity } from "lucide-react";
import { api, setToken } from "@/lib/api";
import { GROUPS } from "@/lib/format";
import { Button, Field, inputClass } from "@/components/ui";

export default function DonorRegisterPage() {
  const router = useRouter();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    blood_group: "O+",
    city: "Sample Metro City",
    address: "",
    phone: "",
    latitude: "18.5204",
    longitude: "73.8567",
    is_available: true,
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api<{ access_token: string }>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          latitude: form.latitude ? Number(form.latitude) : null,
          longitude: form.longitude ? Number(form.longitude) : null,
        }),
      });
      setToken(res.access_token);
      router.push("/donor");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#f4f2f1] p-6">
      <form onSubmit={submit} className="w-full max-w-xl rounded-3xl border border-[#eadfdf] bg-white p-8 shadow-sm">
        <div className="mb-4 flex items-center gap-2 text-[#7a1f2b]">
          <Activity size={20} />
          <span className="text-xs font-semibold tracking-[0.25em]">BLOODNET DONOR REGISTRATION</span>
        </div>
        <h1 className="text-2xl font-semibold text-slate-900">Join the Blood Donor Network</h1>
        <p className="mt-1 text-sm text-slate-500">
          Register your blood group, location, and availability to receive urgent matching alerts from nearby hospitals.
        </p>

        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          <Field label="Full name">
            <input className={inputClass} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
          </Field>
          <Field label="Blood group">
            <select className={inputClass} value={form.blood_group} onChange={(e) => setForm({ ...form, blood_group: e.target.value })}>
              {GROUPS.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </Field>
          <Field label="Email">
            <input className={inputClass} type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
          </Field>
          <Field label="Password">
            <input className={inputClass} type="password" minLength={6} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
          </Field>
          <Field label="City">
            <input className={inputClass} value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} required />
          </Field>
          <Field label="Phone">
            <input className={inputClass} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91-..." />
          </Field>
          <Field label="Address / locality">
            <input className={inputClass} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Latitude">
              <input className={inputClass} value={form.latitude} onChange={(e) => setForm({ ...form, latitude: e.target.value })} />
            </Field>
            <Field label="Longitude">
              <input className={inputClass} value={form.longitude} onChange={(e) => setForm({ ...form, longitude: e.target.value })} />
            </Field>
          </div>
        </div>

        <label className="mt-4 flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={form.is_available} onChange={(e) => setForm({ ...form, is_available: e.target.checked })} />
          I am currently available for urgent blood donation requests
        </label>

        {error && <p className="mt-3 text-sm text-red-700">{error}</p>}

        <div className="mt-6 flex items-center justify-between">
          <Button type="submit" disabled={busy}>
            {busy ? "Creating profile..." : "Register as donor"}
          </Button>
          <Link href="/login" className="text-sm text-slate-600 hover:underline">
            Already registered? Sign in
          </Link>
        </div>
      </form>
    </div>
  );
}
