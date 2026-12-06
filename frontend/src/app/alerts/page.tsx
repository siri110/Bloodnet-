"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, SampleBanner } from "@/components/ui";
import { api } from "@/lib/api";
import { componentLabel } from "@/lib/format";

type Alert = {
  id: number;
  hospital_name: string;
  blood_group: string;
  component: string;
  classification: string;
  usable_units: number;
  forecasted_demand: number;
  safety_stock: number;
  expected_incoming: number;
  potential_shortage: number;
  surplus_units: number;
  expiring_soon_units: number;
  forecast_period_days: number;
};

export default function AlertsPage() {
  const [rows, setRows] = useState<Alert[]>([]);
  const [error, setError] = useState("");

  async function load() {
    setRows(await api<Alert[]>("/api/alerts"));
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, []);

  return (
    <AppShell title="Shortage Alerts">
      <SampleBanner />
      <div className="mb-4">
        <Button
          onClick={async () => {
            await api("/api/alerts/refresh", { method: "POST" });
            await load();
          }}
        >
          Recalculate alerts
        </Button>
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <Card className="overflow-auto">
        {rows.length === 0 ? (
          <Empty title="No alert rows" body="Train forecasts and refresh alerts." />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Hospital</th>
                <th>Product</th>
                <th>Usable</th>
                <th>Forecast</th>
                <th>Safety</th>
                <th>Incoming</th>
                <th>Shortage</th>
                <th>Surplus</th>
                <th>Expiring</th>
                <th>Class</th>
                <th>Horizon</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.hospital_name}</td>
                  <td>
                    {r.blood_group} {componentLabel(r.component)}
                  </td>
                  <td>{r.usable_units}</td>
                  <td>{r.forecasted_demand}</td>
                  <td>{r.safety_stock}</td>
                  <td>{r.expected_incoming}</td>
                  <td className={r.potential_shortage > 0 ? "font-semibold text-red-700" : ""}>{r.potential_shortage}</td>
                  <td>{r.surplus_units}</td>
                  <td>{r.expiring_soon_units}</td>
                  <td>
                    <Badge value={r.classification} />
                  </td>
                  <td>{r.forecast_period_days}d</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="mt-4 text-xs text-slate-500">
          Potential shortage = max(0, forecasted demand + safety stock − projected available inventory). Projected
          inventory includes usable stock and in-transit receipts, and excludes expired units.
        </p>
      </Card>
    </AppShell>
  );
}
