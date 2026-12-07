"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, SampleBanner } from "@/components/ui";
import { api, canWrite, isCentral, type User } from "@/lib/api";
import { componentLabel } from "@/lib/format";

type Transfer = {
  id: number;
  request_id: number | null;
  source_hospital_id: number;
  source_hospital_name: string;
  destination_hospital_id: number;
  destination_hospital_name: string;
  blood_group: string;
  component: string;
  units: number;
  batch_codes: string | null;
  status: string;
  created_at: string;
  dispatched_at: string | null;
  received_at: string | null;
};

export default function TransfersPage() {
  const [user, setUser] = useState<User | null>(null);
  const [direction, setDirection] = useState<"all" | "outgoing" | "incoming">("all");
  const [rows, setRows] = useState<Transfer[]>([]);
  const [error, setError] = useState("");

  async function load() {
    const [me, list] = await Promise.all([
      api<User>("/api/auth/me"),
      api<Transfer[]>(`/api/transfers?direction=${direction}`),
    ]);
    setUser(me);
    setRows(list);
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, [direction]);

  async function act(id: number, action: "dispatch" | "receive") {
    try {
      await api(`/api/transfers/${id}/${action}`, { method: "POST" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transfer action failed");
    }
  }

  return (
    <AppShell title="Blood Transfers & Redistribution">
      <SampleBanner />
      <div className="mb-4 flex flex-wrap gap-2">
        {(["all", "outgoing", "incoming"] as const).map((d) => (
          <Button key={d} variant={direction === d ? "primary" : "ghost"} onClick={() => setDirection(d)}>
            {d === "all" ? "All transfers" : d === "outgoing" ? "Outgoing dispatches" : "Incoming deliveries"}
          </Button>
        ))}
      </div>
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      <Card className="overflow-auto">
        {rows.length === 0 ? (
          <Empty title="No transfers found" body="Approved blood requests and optimization transfers appear here." />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Transfer</th>
                <th>Source</th>
                <th>Destination</th>
                <th>Product</th>
                <th>Units</th>
                <th>Batches</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => {
                const canDispatch =
                  canWrite(user?.role) &&
                  t.status === "approved" &&
                  (isCentral(user?.role) || user?.hospital_id === t.source_hospital_id);
                const canReceive =
                  canWrite(user?.role) &&
                  t.status === "in_transit" &&
                  (isCentral(user?.role) || user?.hospital_id === t.destination_hospital_id);
                return (
                  <tr key={t.id}>
                    <td>
                      #{t.id}
                      {t.request_id ? ` (Req #${t.request_id})` : ""}
                    </td>
                    <td>{t.source_hospital_name}</td>
                    <td>{t.destination_hospital_name}</td>
                    <td>
                      {t.blood_group} {componentLabel(t.component)}
                    </td>
                    <td>{t.units}</td>
                    <td className="text-xs text-slate-500">{t.batch_codes || "—"}</td>
                    <td>
                      <Badge value={t.status} />
                    </td>
                    <td className="space-x-2 whitespace-nowrap text-xs">
                      {canDispatch && (
                        <button className="font-medium text-[#7a1f2b]" onClick={() => act(t.id, "dispatch")}>
                          Dispatch transfer
                        </button>
                      )}
                      {canReceive && (
                        <button className="font-medium text-emerald-700" onClick={() => act(t.id, "receive")}>
                          Confirm receipt
                        </button>
                      )}
                      {!canDispatch && !canReceive && <span className="text-slate-400">—</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>
    </AppShell>
  );
}
