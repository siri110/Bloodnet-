"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Card, Empty, SampleBanner, inputClass } from "@/components/ui";
import { api } from "@/lib/api";

type Hospital = {
  id: number;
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
  is_sample: boolean;
};

export default function NetworkPage() {
  const [rows, setRows] = useState<Hospital[]>([]);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("all");

  useEffect(() => {
    api<Hospital[]>("/api/hospitals").then(setRows);
  }, []);

  const filtered = rows.filter((h) => {
    const text = `${h.name} ${h.address} ${h.city}`.toLowerCase();
    const okQ = text.includes(q.toLowerCase());
    const okS = status === "all" || h.status === status;
    return okQ && okS;
  });

  const mapped = useMemo(() => filtered.filter((h) => h.latitude != null && h.longitude != null), [filtered]);

  return (
    <AppShell title="Hospital Network">
      <SampleBanner />
      <div className="mb-4 flex flex-wrap gap-3">
        <input className={`${inputClass} max-w-sm`} placeholder="Search name or address" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className={inputClass + " max-w-40"} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="all">All statuses</option>
          <option value="shortage">Shortage</option>
          <option value="surplus">Surplus</option>
          <option value="adequate">Adequate</option>
        </select>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="mb-3 font-semibold">Map of stored coordinates</h2>
          {mapped.length === 0 ? (
            <Empty title="No coordinates stored" body="The map only plots hospitals that have latitude and longitude saved in the database." />
          ) : (
            <iframe
              title="Sample hospital map"
              className="h-80 w-full rounded-xl border"
              src={`https://www.openstreetmap.org/export/embed.html?bbox=${
                Math.min(...mapped.map((h) => h.longitude!)) - 0.08
              }%2C${Math.min(...mapped.map((h) => h.latitude!)) - 0.08}%2C${
                Math.max(...mapped.map((h) => h.longitude!)) + 0.08
              }%2C${Math.max(...mapped.map((h) => h.latitude!)) + 0.08}&layer=mapnik&marker=${mapped[0].latitude}%2C${mapped[0].longitude}`}
            />
          )}
          <p className="mt-2 text-xs text-slate-500">Markers use stored sample coordinates, not invented points at render time.</p>
        </Card>
        <Card className="overflow-auto">
          <h2 className="mb-3 font-semibold">Directory</h2>
          {filtered.length === 0 ? (
            <Empty title="No hospitals match" body="Adjust search or filters." />
          ) : (
            <div className="space-y-3">
              {filtered.map((h) => (
                <Link key={h.id} href={`/network/${h.id}`} className="block rounded-2xl border border-slate-100 p-4 hover:bg-slate-50">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="font-medium">{h.name}</p>
                      <p className="text-sm text-slate-500">{h.address}</p>
                      <p className="text-xs text-slate-400">
                        {h.latitude}, {h.longitude} · {h.total_units} units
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
