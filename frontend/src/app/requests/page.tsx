"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Field, SampleBanner, inputClass } from "@/components/ui";
import { api, canWrite, type User } from "@/lib/api";
import { COMPONENTS, GROUPS, componentLabel } from "@/lib/format";

type Req = {
  id: number;
  requesting_hospital_name: string;
  assigned_source_hospital_name: string | null;
  suggested_source_hospital_name: string | null;
  requesting_hospital_id: number;
  blood_group: string;
  component: string;
  units_requested: number;
  urgency: string;
  status: string;
  notes: string | null;
  created_at: string;
};

export default function RequestsPage() {
  const [user, setUser] = useState<User | null>(null);
  const [rows, setRows] = useState<Req[]>([]);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ hospital_id: "", blood_group: "O-", component: "prbc", units_requested: "3", urgency: "urgent", notes: "" });

  async function load() {
    const me = await api<User>("/api/auth/me");
    setUser(me);
    if (me.hospital_id) setForm((f) => ({ ...f, hospital_id: String(me.hospital_id) }));
    setRows(await api<Req[]>("/api/requests"));
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    try {
      await api("/api/requests", {
        method: "POST",
        body: JSON.stringify({ ...form, hospital_id: Number(form.hospital_id), units_requested: Number(form.units_requested) }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create request");
    }
  }

  async function act(id: number, action: string) {
    try {
      await api(`/api/requests/${id}/${action}`, { method: "POST", body: JSON.stringify({}) });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    }
  }

  return (
    <AppShell title="Blood Requests">
      <SampleBanner />
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      {canWrite(user?.role) && (
        <Card className="mb-6">
          <h2 className="mb-3 font-semibold">Submit a request</h2>
          <form className="grid gap-3 md:grid-cols-3" onSubmit={create}>
            <Field label="Requesting hospital ID">
              <input className={inputClass} value={form.hospital_id} onChange={(e) => setForm({ ...form, hospital_id: e.target.value })} required />
            </Field>
            <Field label="Blood group">
              <select className={inputClass} value={form.blood_group} onChange={(e) => setForm({ ...form, blood_group: e.target.value })}>
                {GROUPS.map((g) => (
                  <option key={g}>{g}</option>
                ))}
              </select>
            </Field>
            <Field label="Component">
              <select className={inputClass} value={form.component} onChange={(e) => setForm({ ...form, component: e.target.value })}>
                {COMPONENTS.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Units">
              <input className={inputClass} type="number" min={1} value={form.units_requested} onChange={(e) => setForm({ ...form, units_requested: e.target.value })} />
            </Field>
            <Field label="Urgency">
              <select className={inputClass} value={form.urgency} onChange={(e) => setForm({ ...form, urgency: e.target.value })}>
                <option value="routine">Routine</option>
                <option value="urgent">Urgent</option>
                <option value="critical">Critical</option>
              </select>
            </Field>
            <div className="flex items-end">
              <Button type="submit">Create request</Button>
            </div>
          </form>
        </Card>
      )}
      <Card className="overflow-auto">
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>From</th>
              <th>Suggested source</th>
              <th>Assigned source</th>
              <th>Product</th>
              <th>Units</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>#{r.id}</td>
                <td>{r.requesting_hospital_name}</td>
                <td>{r.suggested_source_hospital_name || "—"}</td>
                <td>{r.assigned_source_hospital_name || "—"}</td>
                <td>
                  {r.blood_group} {componentLabel(r.component)}
                </td>
                <td>{r.units_requested}</td>
                <td>
                  <Badge value={r.status} />
                </td>
                <td className="space-x-2 whitespace-nowrap text-xs">
                  {canWrite(user?.role) && r.status === "pending" && (
                    <>
                      <button className="text-emerald-700" onClick={() => act(r.id, "approve")}>
                        Approve
                      </button>
                      <button className="text-red-700" onClick={() => act(r.id, "reject")}>
                        Reject
                      </button>
                    </>
                  )}
                  {canWrite(user?.role) && r.status === "approved" && (
                    <button className="text-[#7a1f2b]" onClick={() => act(r.id, "dispatch")}>
                      Mark in transit
                    </button>
                  )}
                  {canWrite(user?.role) && r.status === "in_transit" && (
                    <button className="text-emerald-700" onClick={() => act(r.id, "receive")}>
                      Confirm receipt
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-4 text-xs text-slate-500">
          Destination inventory is updated only when receipt is confirmed. Approval reserves source stock; dispatch
          deducts it.
        </p>
      </Card>
    </AppShell>
  );
}
