"use client";

import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import AppShell from "@/components/AppShell";
import { Badge, Card, Empty, SampleBanner, Stat } from "@/components/ui";
import { api } from "@/lib/api";
import { componentLabel } from "@/lib/format";

type Overview = {
  is_sample: boolean;
  total_hospitals: number;
  total_available_units: number;
  hospitals_facing_shortages: number;
  hospitals_with_surplus: number;
  units_expiring_soon: number;
  pending_requests: number;
  last_inventory_update: string | null;
  group_distribution: { name: string; units: number }[];
  component_distribution: { name: string; units: number }[];
  hospital_comparison: { hospital: string; units: number }[];
  actual_vs_predicted: { date: string; actual: number; predicted: number }[];
  monthly_consumption: { month: string; units: number }[];
  wastage_trends: { month: string; units: number }[];
  live_status: {
    hospital: string;
    location: string;
    blood_group: string;
    component: string;
    available_units: number;
    status: string;
    last_updated: string | null;
  }[];
};

export default function OverviewPage() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<Overview>("/api/dashboard/overview")
      .then(setData)
      .catch((e) => setError(e.message));
    const ws = new WebSocket((process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace("http", "ws") + "/ws/inventory");
    ws.onmessage = () => {
      api<Overview>("/api/dashboard/overview").then(setData).catch(() => undefined);
    };
    return () => ws.close();
  }, []);

  return (
    <AppShell title="Overview">
      <SampleBanner />
      {error && <p className="mb-4 text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-500">Loading sample network overview…</p>}
      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <Stat label="Registered hospitals" value={data.total_hospitals} hint="Sample network" />
            <Stat label="Available blood units" value={data.total_available_units} hint="Usable, non-expired" />
            <Stat label="Hospitals facing shortages" value={data.hospitals_facing_shortages} />
            <Stat label="Hospitals with surplus" value={data.hospitals_with_surplus} />
            <Stat label="Units expiring soon" value={data.units_expiring_soon} />
            <Stat label="Pending blood requests" value={data.pending_requests} hint={data.last_inventory_update ? `Last update ${new Date(data.last_inventory_update).toLocaleString()}` : "No transactions yet"} />
          </div>

          <div className="mt-6 grid gap-4 xl:grid-cols-2">
            <Card>
              <h2 className="mb-4 font-semibold">Blood group inventory</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={data.group_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
                    <XAxis dataKey="name" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="units" fill="#7a1f2b" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-4 font-semibold">Component availability</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={data.component_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
                    <XAxis dataKey="name" hide />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="units" fill="#9a4a55" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-4 font-semibold">Hospital comparison</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={data.hospital_comparison} layout="vertical">
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
                    <XAxis type="number" />
                    <YAxis type="category" dataKey="hospital" width={160} />
                    <Tooltip />
                    <Bar dataKey="units" fill="#7a1f2b" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-4 font-semibold">Actual vs predicted demand</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <LineChart data={data.actual_vs_predicted}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
                    <XAxis dataKey="date" hide />
                    <YAxis />
                    <Tooltip />
                    <Legend />
                    <Line type="monotone" dataKey="actual" stroke="#7a1f2b" dot={false} />
                    <Line type="monotone" dataKey="predicted" stroke="#d97706" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-4 font-semibold">Monthly consumption</h2>
              <div className="h-56">
                <ResponsiveContainer>
                  <BarChart data={data.monthly_consumption}>
                    <XAxis dataKey="month" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="units" fill="#7a1f2b" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card>
              <h2 className="mb-4 font-semibold">Wastage trend</h2>
              <div className="h-56">
                <ResponsiveContainer>
                  <BarChart data={data.wastage_trends}>
                    <XAxis dataKey="month" />
                    <YAxis />
                    <Tooltip />
                    <Bar dataKey="units" fill="#b45309" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <Card className="mt-6 overflow-auto">
            <h2 className="mb-4 font-semibold">Live hospital inventory status</h2>
            {data.live_status.length === 0 ? (
              <Empty title="No live batches" body="Receive stock to populate this table." />
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Hospital</th>
                    <th>Location</th>
                    <th>Group</th>
                    <th>Component</th>
                    <th>Available</th>
                    <th>Status</th>
                    <th>Last updated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.live_status.map((row, i) => (
                    <tr key={i}>
                      <td>{row.hospital}</td>
                      <td>{row.location}</td>
                      <td>{row.blood_group}</td>
                      <td>{componentLabel(row.component)}</td>
                      <td>{row.available_units}</td>
                      <td>
                        <Badge value={row.status} />
                      </td>
                      <td>{row.last_updated ? new Date(row.last_updated).toLocaleString() : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </>
      )}
    </AppShell>
  );
}
