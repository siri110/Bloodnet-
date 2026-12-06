"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import AppShell from "@/components/AppShell";
import { Button, Card, SampleBanner } from "@/components/ui";
import { api, canWrite, type User } from "@/lib/api";
import { COMPONENTS, GROUPS } from "@/lib/format";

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
  const [data, setData] = useState<Series | null>(null);
  const [metrics, setMetrics] = useState<Record<string, unknown> | null>(null);
  const [horizon, setHorizon] = useState(14);
  const [group, setGroup] = useState("O+");
  const [component, setComponent] = useState("prbc");
  const [message, setMessage] = useState("");

  async function load() {
    const me = await api<User>("/api/auth/me");
    setUser(me);
    const q = new URLSearchParams({ horizon: String(horizon), blood_group: group, component });
    if (me.hospital_id) q.set("hospital_id", String(me.hospital_id));
    setData(await api<Series>(`/api/ml/forecast?${q}`));
    setMetrics(await api("/api/ml/metrics"));
  }

  useEffect(() => {
    load().catch((e) => setMessage(e.message));
  }, [horizon, group, component]);

  const chart = [...(data?.history.slice(-60) || []), ...(data?.forecast || [])];

  return (
    <AppShell title="Demand Forecasting">
      <SampleBanner />
      <div className="mb-4 flex flex-wrap gap-3">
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
              Upload CSV
              <input
                type="file"
                className="hidden"
                accept=".csv,.xlsx"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const body = new FormData();
                  body.append("file", file);
                  await api("/api/ml/upload", { method: "POST", body });
                  setMessage("Dataset ingested. Train to refresh forecasts.");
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
              <Line type="monotone" dataKey="actual" stroke="#7a1f2b" dot={false} name="Historical (sample)" />
              <Line type="monotone" dataKey="predicted" stroke="#d97706" dot={false} name="Forecast (trained model)" />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-3 text-xs text-slate-500">
          Baseline comparison uses moving average, exponential smoothing and random forest with a chronological split.
          These outputs are generated from the sample historical demand table, not live hospital information.
        </p>
      </Card>
      {metrics && (
        <p className="mt-4 text-xs text-slate-500">Latest training run: {JSON.stringify({ model: metrics.model_name, rows: metrics.rows_used, sample: metrics.is_sample })}</p>
      )}
    </AppShell>
  );
}
