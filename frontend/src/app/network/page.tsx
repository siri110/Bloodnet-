"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useMemo, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, Field, SampleBanner, inputClass } from "@/components/ui";
import { api, isCentral, type User } from "@/lib/api";

type Hospital = {
  id: number;
  code: string;
  name: string;
  address: string;
  city: string;
  contact_phone: string;
  latitude: number | null;
  longitude: number | null;
  total_units: number;
  shortage_count: number;
  surplus_count: number;
  status: string;
  facility_type: string;
  is_sample: boolean;
};

function NetworkContent() {
  const searchParams = useSearchParams();
  const [user, setUser] = useState<User | null>(null);
  const [rows, setRows] = useState<Hospital[]>([]);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");
  const [facilityType, setFacilityType] = useState("all");
  const [showAdd, setShowAdd] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    code: "",
    name: "",
    address: "",
    city: "Sample Metro City",
    contact_phone: "",
    contact_email: "",
    latitude: "18.5204",
    longitude: "73.8567",
    min_reserve_units: "8",
    priority: "3",
    facility_type: "blood_bank",
  });

  async function load() {
    const [me, list] = await Promise.all([api<User>("/api/auth/me"), api<Hospital[]>("/api/hospitals")]);
    setUser(me);
    setRows(list);
  }

  useEffect(() => {
    const qp = searchParams.get("q");
    if (qp) setQ(qp);
    load().catch((e) => setError(e.message));
  }, [searchParams]);

  async function addFacility(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/api/hospitals", {
        method: "POST",
        body: JSON.stringify({
          ...form,
          latitude: form.latitude ? Number(form.latitude) : null,
          longitude: form.longitude ? Number(form.longitude) : null,
          min_reserve_units: Number(form.min_reserve_units),
          priority: Number(form.priority),
        }),
      });
      setShowAdd(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add facility");
    }
  }

  const filtered = rows.filter((h) => {
    const text = `${h.name} ${h.address} ${h.city} ${h.code}`.toLowerCase();
    const okQ = text.includes(q.toLowerCase());
    const okS = status === "all" || h.status === status;
    const okT = facilityType === "all" || h.facility_type === facilityType;
    return okQ && okS && okT;
  });

  const mapped = useMemo(() => filtered.filter((h) => h.latitude != null && h.longitude != null), [filtered]);

  return (
    <AppShell title="Hospitals & Blood Banks">
      <SampleBanner />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input className={`${inputClass} max-w-sm`} placeholder="Search name, code, city..." value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={inputClass + " max-w-44"} value={facilityType} onChange={(e) => setFacilityType(e.target.value)}>
          <option value="all">All facilities</option>
          <option value="hospital">Hospitals</option>
          <option value="blood_bank">Blood Banks</option>
        </select>
        <select className={inputClass + " max-w-40"} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="all">All statuses</option>
          <option value="shortage">Shortage</option>
          <option value="surplus">Surplus</option>
          <option value="adequate">Adequate</option>
        </select>
        {isCentral(user?.role) && (
          <Button variant={showAdd ? "ghost" : "primary"} onClick={() => setShowAdd((v) => !v)}>
            {showAdd ? "Cancel" : "Register Hospital / Blood Bank"}
          </Button>
        )}
      </div>

      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}

      {showAdd && isCentral(user?.role) && (
        <Card className="mb-6">
          <h2 className="mb-3 font-semibold">Register New Network Facility</h2>
          <form className="grid gap-3 md:grid-cols-3" onSubmit={addFacility}>
            <Field label="Type">
              <select className={inputClass} value={form.facility_type} onChange={(e) => setForm({ ...form, facility_type: e.target.value })}>
                <option value="blood_bank">Blood Bank</option>
                <option value="hospital">Hospital</option>
              </select>
            </Field>
            <Field label="Code">
              <input className={inputClass} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} placeholder="e.g. CBB2" required />
            </Field>
            <Field label="Name">
              <input className={inputClass} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            </Field>
            <Field label="Address">
              <input className={inputClass} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} required />
            </Field>
            <Field label="City">
              <input className={inputClass} value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} required />
            </Field>
            <Field label="Phone">
              <input className={inputClass} value={form.contact_phone} onChange={(e) => setForm({ ...form, contact_phone: e.target.value })} required />
            </Field>
            <Field label="Email">
              <input className={inputClass} type="email" value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} required />
            </Field>
            <Field label="Min reserve units">
              <input className={inputClass} type="number" min={0} value={form.min_reserve_units} onChange={(e) => setForm({ ...form, min_reserve_units: e.target.value })} />
            </Field>
            <div className="flex items-end">
              <Button type="submit">Save facility</Button>
            </div>
          </form>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-semibold">Map of stored coordinates</h2>
          {mapped.length === 0 ? (
            <Empty title="No coordinates stored" body="The map only plots facilities that have latitude and longitude saved in the database." />
          ) : (
            <iframe
              title="Network map"
              className="h-80 w-full rounded-xl border"
              src={`https://www.openstreetmap.org/export/embed.html?bbox=${
                Math.min(...mapped.map((h) => h.longitude!)) - 0.08
              }%2C${Math.min(...mapped.map((h) => h.latitude!)) - 0.08}%2C${
                Math.max(...mapped.map((h) => h.longitude!)) + 0.08
              }%2C${Math.max(...mapped.map((h) => h.latitude!)) + 0.08}&layer=mapnik&marker=${mapped[0].latitude}%2C${mapped[0].longitude}`}
            />
          )}
          <p className="mt-2 text-xs text-slate-500">Markers use stored database coordinates.</p>
        </Card>
        <Card className="overflow-auto">
          <h2 className="mb-3 font-semibold">Directory ({filtered.length})</h2>
          {filtered.length === 0 ? (
            <Empty title="No facilities match" body="Adjust search or filters." />
          ) : (
            <div className="space-y-3">
              {filtered.map((h) => (
                <Link key={h.id} href={`/network/${h.id}`} className="block rounded-2xl border border-slate-100 p-4 hover:bg-slate-50">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <p className="font-medium">{h.name}</p>
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] uppercase tracking-wide text-slate-600">
                          {h.facility_type === "blood_bank" ? "Blood Bank" : "Hospital"}
                        </span>
                      </div>
                      <p className="text-sm text-slate-500">
                        {h.address}, {h.city}
                      </p>
                      <p className="text-xs text-slate-400">
                        {h.latitude}, {h.longitude} · {h.total_units} usable units
                      </p>
                    </div>
                    <Badge value={h.status} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}

export default function NetworkPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading network…</div>}>
      <NetworkContent />
    </Suspense>
  );
}
