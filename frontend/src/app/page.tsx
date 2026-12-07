"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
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
import { Badge, Button, Card, Empty, SampleBanner, Stat } from "@/components/ui";
import { api, isBloodBank, isDonor, type User } from "@/lib/api";
import { componentLabel } from "@/lib/format";

type Overview = {
  is_sample: boolean;
  total_hospitals: number;
  total_blood_banks: number;
  total_donors: number;
  active_donors: number;
  total_available_units: number;
  hospitals_facing_shortages: number;
  hospitals_with_surplus: number;
  units_expiring_soon: number;
  pending_requests: number;
  emergency_requests: number;
  active_transfers: number;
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
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<User>("/api/auth/me")
      .then((me) => {
        setUser(me);
        if (isDonor(me.role)) {
          router.replace("/donor");
          return;
        }
        return api<Overview>("/api/dashboard/overview").then(setData);
      })
      .catch((e) => setError(e.message));

    const ws = new WebSocket((process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace("http", "ws") + "/ws/inventory");
    ws.onmessage = () => {
      api<Overview>("/api/dashboard/overview").then(setData).catch(() => undefined);
    };
    return () => ws.close();
  }, [router]);

  const portalSubtitle = isBloodBank(user?.role)
    ? `Blood Bank Portal — ${user?.hospital_name || "Blood Bank"}`
    : user?.role === "hospital_admin"
    ? `Hospital Portal — ${user?.hospital_name || "Hospital"}`
    : "Admin & Network Overview";

  return (
    <AppShell title={portalSubtitle}>
      <SampleBanner />
      {error && <p className="mb-4 text-sm text-red-700">{error}</p>}
      {!data && !error && <p className="text-sm text-slate-500">Loading network overview…</p>}
      {data && (
        <>
          <div className="mb-5 flex flex-wrap gap-2">
            {user?.role === "hospital_admin" && (
              <>
                <Link href="/requests">
                  <Button>Raise Blood Request</Button>
                </Link>
                <Link href="/network">
                  <Button variant="ghost">View Nearby Blood Banks</Button>
                </Link>
                <Link href="/transfers">
                  <Button variant="ghost">Track Incoming Transfers</Button>
                </Link>
              </>
            )}
            {isBloodBank(user?.role) && (
              <>
                <Link href="/inventory">
                  <Button>Manage Inventory & Expiry</Button>
                </Link>
                <Link href="/requests">
                  <Button variant="ghost">Incoming Requests</Button>
                </Link>
                <Link href="/transfers">
                  <Button variant="ghost">Outgoing Transfers</Button>
                </Link>
              </>
            )}
            {user?.role === "central_admin" && (
              <>
                <Link href="/optimization">
                  <Button>Run Redistribution Optimizer</Button>
                </Link>
                <Link href="/alerts">
                  <Button variant="ghost">Shortage & Expiry Alerts</Button>
                </Link>
                <Link href="/donor">
                  <Button variant="ghost">Donor Directory ({data.active_donors} active)</Button>
                </Link>
              </>
            )}
          </div>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Connected hospitals" value={data.total_hospitals} hint={`${data.total_blood_banks} blood bank(s) connected`} />
            <Stat label="Registered donors" value={data.total_donors} hint={`${data.active_donors} currently available`} />
            <Stat label="Available blood units" value={data.total_available_units} hint="Usable, non-expired" />
            <Stat label="Units expiring soon" value={data.units_expiring_soon} hint="Prioritize FEFO issue/transfer" />
            <Stat label="Shortage facilities" value={data.hospitals_facing_shortages} hint={`${data.hospitals_with_surplus} with surplus`} />
            <Stat label="Pending requests" value={data.pending_requests} hint={`${data.emergency_requests} active urgent/critical`} />
            <Stat label="Active transfers" value={data.active_transfers} hint="Approved or in transit" />
            <Stat
              label="Last stock activity"
              value={data.last_inventory_update ? new Date(data.last_inventory_update).toLocaleDateString() : "—"}
              hint={data.last_inventory_update ? new Date(data.last_inventory_update).toLocaleTimeString() : "No transactions yet"}
            />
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
              <h2 className="mb-4 font-semibold">Facility stock comparison</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={data.hospital_comparison} layout="vertical">
                    <CartesianGrid strokeDasharray="3 3" stroke="#f1eaea" />
                    <XAxis type="number" />
                    <YAxis type="category" dataKey="hospital" width={170} />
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
            <h2 className="mb-4 font-semibold">Live hospital & blood bank inventory status</h2>
            {data.live_status.length === 0 ? (
              <Empty title="No live batches" body="Receive stock to populate this table." />
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Facility</th>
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
