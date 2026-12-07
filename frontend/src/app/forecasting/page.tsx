"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, SampleBanner } from "@/components/ui";
import { api, canWrite, isCentral, type User } from "@/lib/api";
import { COMPONENTS, GROUPS } from "@/lib/format";

type Facility = { id: number; name: string; facility_type: string };
type LocationRisk = {
  city: string;
  facilities: number;
  usable_units: number;
  forecasted_demand: number;
  shortage_units: number;
  surplus_units: number;
  expiring_soon_units: number;
  top_demand_group: string | null;
  risk_level: string;
};

type Series = {
  hospital_name: string | null;
  blood_group: string;
  component: string;
  model_name: string;
  horizon_days: number;
  mae: number | null;
  rmse: number | null;
  mape: number | null;
  is_sample: boolean;
  history: { date: string; actual: number | null; predicted: number | null }[];
  forecast: { date: string; actual: number | null; predicted: number | null }[];
};

export default function ForecastingPage() {
  const [user, setUser] = useState<User | null>(null);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [selectedFacility, setSelectedFacility] = useState<string>("");
  const [data, setData] = useState<Series | null>(null);
  const [risks, setRisks] = useState<LocationRisk[]>([]);
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null);
  const [horizon, setHorizon] = useState(14);
  const [group, setGroup] = useState("O+");
  const [component, setComponent] = useState("prbc");
  const [message, setMessage] = useState("");

  async function load() {
    const [me, facs, riskList] = await Promise.all([
      api<User>("/api/auth/me"),
      api<Facility[]>("/api/hospitals"),
      api<LocationRisk[]>("/api/alerts/location-risk"),
    ]);
    setUser(me);
    setFacilities(facs);
    setRisks(riskList);
    const q = new URLSearchParams({ horizon: String(horizon), blood_group: group, component });
    if (me.hospital_id && !isCentral(me.role)) {
      q.set("hospital_id", String(me.hospital_id));
    } else if (selectedFacility) {
      q.set("hospital_id", selectedFacility);
    }
    setData(await api<Series>(`/api/ml/forecast?${q}`));
    setMetrics(await api("/api/ml/metrics"));
  }

  useEffect(() => {
    load().catch((e) => setMessage(e.message));
  }, [horizon, group, component, selectedFacility]);

  const chart = [...(data?.history.slice(-60) || []), ...(data?.forecast || [])];

  return (
    <AppShell title="Demand Forecasting & Location Risk">
      <SampleBanner />
      <div className="mb-4 flex flex-wrap gap-3">
        {(!user?.hospital_id || isCentral(user?.role)) && (
          <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={selectedFacility} onChange={(e) => setSelectedFacility(e.target.value)}>
            <option value="">All network facilities</option>
            {facilities.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        )}
        <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={group} onChange={(e) => setGroup(e.target.value)}>
          {GROUPS.map((g) => (
            <option key={g}>{g}</option>
          ))}
        </select>
        <select className="rounded-xl border border-slate-200 px-3 py-2 text-sm" value={component} onChange={(e) => setComponent(e.target.value)}>
          {COMPONENTS.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
        {[7, 14, 30].map((h) => (
          <Button key={h} variant={horizon === h ? "primary" : "ghost"} onClick={() => setHorizon(h)}>
            Next {h} days
          </Button>
        ))}
        {canWrite(user?.role) && (
          <>
            <Button
              onClick={async () => {
                await api(`/api/ml/train?horizon=${horizon}`, { method: "POST" });
                await load();
                setMessage("Model retrained on historical demand using chronological validation.");
              }}
            >
              Train models
            </Button>
            <label className="cursor-pointer rounded-xl border border-slate-200 px-4 py-2 text-sm">
              Upload CSV / e-RaktKosh
              <input
                type="file"
                className="hidden"
                accept=".csv,.xlsx"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const body = new FormData();
                  body.append("file", file);
                  const res = await api<{ rows_ingested: number }>("/api/ml/upload", { method: "POST", body });
                  setMessage(`Ingested ${res.rows_ingested} rows. Click Train models to refresh forecasts.`);
                }}
              />
            </label>
          </>
        )}
      </div>
      {message && <p className="mb-3 text-sm text-slate-600">{message}</p>}
      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <p className="text-xs uppercase text-slate-500">Selected model</p>
          <p className="mt-2 font-semibold">{data?.model_name || "untrained"}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase text-slate-500">MAE</p>
          <p className="mt-2 text-2xl">{data?.mae?.toFixed(2) ?? "—"}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase text-slate-500">RMSE</p>
          <p className="mt-2 text-2xl">{data?.rmse?.toFixed(2) ?? "—"}</p>
        </Card>
        <Card>
          <p className="text-xs uppercase text-slate-500">MAPE</p>
          <p className="mt-2 text-2xl">{data?.mape ? `${data.mape.toFixed(1)}%` : "n/a"}</p>
        </Card>
      </div>
      <Card className="mt-6">
        <h2 className="mb-4 font-semibold">
          Historical demand and {horizon}-day forecast
          {data?.hospital_name ? ` — ${data.hospital_name}` : ""}
        </h2>
        <div className="h-80">
          <ResponsiveContainer>
            <LineChart data={chart}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
              <XAxis dataKey="date" hide />
              <YAxis />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="actual" stroke="#7a1f2b" dot={false} name="Historical" />
              <Line type="monotone" dataKey="predicted" stroke="#d97706" dot={false} name="Forecast (trained model)" />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Chronological validation compares moving average, exponential smoothing, and random forest. Supports standard demand CSV/Excel and e-RaktKosh column formats.
        </p>
      </Card>

      <Card className="mt-6 overflow-auto">
        <h2 className="mb-3 font-semibold">Location Risk & High-Demand Blood Groups</h2>
        <table>
          <thead>
            <tr>
              <th>City / Location</th>
              <th>Facilities</th>
              <th>Usable Units</th>
              <th>Forecast Demand</th>
              <th>Projected Shortage</th>
              <th>Top Demand Group</th>
              <th>Risk</th>
            </tr>
          </thead>
          <tbody>
            {risks.map((r) => (
              <tr key={r.city}>
                <td className="font-medium">{r.city}</td>
                <td>{r.facilities}</td>
                <td>{r.usable_units}</td>
                <td>{r.forecasted_demand}</td>
                <td className={r.shortage_units > 0 ? "font-semibold text-red-700" : ""}>{r.shortage_units}</td>
                <td>{r.top_demand_group || "—"}</td>
                <td>
                  <Badge value={r.risk_level === "critical" ? "critical_shortage" : r.risk_level === "moderate" ? "low_stock" : "adequate"} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {metrics && (
        <p className="mt-4 text-xs text-slate-500">Latest training run: {JSON.stringify({ model: metrics.model_name, rows: metrics.rows_used, sample: metrics.is_sample })}</p>
      )}
    </AppShell>
  );
}
