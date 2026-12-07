"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, SampleBanner } from "@/components/ui";
import { api, isCentral, type User } from "@/lib/api";
import { componentLabel } from "@/lib/format";

type Run = {
  id: number;
  objective_value: number;
  weights: Record<string, number>;
  created_at: string;
  results: {
    id: number;
    source_hospital: string;
    destination_hospital: string;
    blood_group: string;
    component: string;
    recommended_units: number;
    reason: string;
    distance_km: number;
    status: string;
  }[];
};

export default function OptimizationPage() {
  const [user, setUser] = useState<User | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<User>("/api/auth/me").then(setUser);
    api<Run | null>("/api/optimization/latest").then(setRun).catch((e) => setError(e.message));
  }, []);

  return (
    <AppShell title="Inventory Optimization">
      <SampleBanner />
      <Card className="mb-4">
        <p className="text-sm text-slate-600">
          The solver is a mixed-integer linear program. It minimises unmet demand, expected wastage, transport
          distance and unnecessary transfers, subject to source reserve levels, ABO/component compatibility and FEFO
          surplus. Recommendations require human review before any stock is moved. Destination inventory is not
          changed by running this model.
        </p>
        {run && (
          <p className="mt-2 text-xs text-slate-500">
            Weights: unmet {run.weights.unmet_demand}, wastage {run.weights.wastage}, transport {run.weights.transport},
            transfer penalty {run.weights.transfer_penalty}
          </p>
        )}
        {isCentral(user?.role) && (
          <div className="mt-4">
            <Button
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  setRun(await api<Run>("/api/optimization/run", { method: "POST" }));
                } catch (e) {
                  setError(e instanceof Error ? e.message : "Solver failed");
                } finally {
                  setBusy(false);
                }
              }}
            >
              {busy ? "Solving…" : "Run Optimization"}
            </Button>
          </div>
        )}
      </Card>
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      <Card className="overflow-auto">
        {!run?.results?.length ? (
          <Empty title="No recommendations yet" body="Central administrators can run the optimizer on current sample inventory and forecasts." />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Source</th>
                <th>Destination</th>
                <th>Product</th>
                <th>Units</th>
                <th>Distance</th>
                <th>Reason</th>
                <th>Status</th>
                {isCentral(user?.role) && <th></th>}
              </tr>
            </thead>
            <tbody>
              {run.results.map((r) => (
                <tr key={r.id}>
                  <td>{r.source_hospital}</td>
                  <td>{r.destination_hospital}</td>
                  <td>
                    {r.blood_group} {componentLabel(r.component)}
                  </td>
                  <td>{r.recommended_units}</td>
                  <td>{r.distance_km} km</td>
                  <td className="max-w-xl text-xs leading-relaxed">{r.reason}</td>
                  <td>
                    <Badge value={r.status} />
                  </td>
                  {isCentral(user?.role) && (
                    <td className="space-x-2 whitespace-nowrap">
                      {r.status === "pending" ? (
                        <>
                          <button
                            className="text-xs text-emerald-700"
                            onClick={async () => {
                              await api(`/api/optimization/${r.id}/approve`, { method: "POST" });
                              setRun(await api("/api/optimization/latest"));
                            }}
                          >
                            Approve
                          </button>
                          <button
                            className="text-xs text-red-700"
                            onClick={async () => {
                              await api(`/api/optimization/${r.id}/reject`, { method: "POST" });
                              setRun(await api("/api/optimization/latest"));
                            }}
                          >
                            Reject
                          </button>
                        </>
                      ) : (
                        <span className="text-xs text-slate-400">—</span>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </AppShell>
  );
}
