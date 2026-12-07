"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, Field, SampleBanner, inputClass } from "@/components/ui";
import { api, canWrite, isCentral, type User } from "@/lib/api";
import { COMPONENTS, GROUPS, componentLabel } from "@/lib/format";

type Facility = { id: number; name: string; facility_type: string };

type Req = {
  id: number;
  requesting_hospital_name: string;
  assigned_source_hospital_id: number | null;
  assigned_source_hospital_name: string | null;
  suggested_source_hospital_id: number | null;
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

type DonorMatch = {
  id: number;
  request_id: number;
  donor_name: string;
  donor_blood_group: string;
  donor_city: string;
  donor_phone: string;
  distance_km: number;
  match_score: number;
  status: string;
};

export default function RequestsPage() {
  const [user, setUser] = useState<User | null>(null);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [rows, setRows] = useState<Req[]>([]);
  const [selectedReqId, setSelectedReqId] = useState<number | null>(null);
  const [matches, setMatches] = useState<DonorMatch[]>([]);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState({ hospital_id: "", blood_group: "O-", component: "prbc", units_requested: "3", urgency: "urgent", notes: "" });

  async function load() {
    const [me, facs, reqs] = await Promise.all([
      api<User>("/api/auth/me"),
      api<Facility[]>("/api/hospitals"),
      api<Req[]>("/api/requests"),
    ]);
    setUser(me);
    setFacilities(facs);
    setRows(reqs);
    if (me.hospital_id) {
      setForm((f) => ({ ...f, hospital_id: String(me.hospital_id) }));
    } else if (facs.length > 0) {
      setForm((f) => (f.hospital_id ? f : { ...f, hospital_id: String(facs[0].id) }));
    }
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, []);

  async function loadMatches(reqId: number) {
    setSelectedReqId(reqId);
    setMatches(await api<DonorMatch[]>(`/api/donors/request/${reqId}/matches`));
  }

  async function findDonors(reqId: number) {
    setError("");
    try {
      const list = await api<DonorMatch[]>(`/api/donors/match-request/${reqId}`, { method: "POST" });
      setSelectedReqId(reqId);
      setMatches(list);
      setMsg(list.length ? `Matched ${list.length} eligible donor(s) for Request #${reqId}.` : "No additional eligible donors available.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Donor matching failed");
    }
  }

  async function completeDonation(matchId: number) {
    setError("");
    try {
      await api(`/api/donors/matches/${matchId}/complete`, { method: "POST" });
      setMsg("Donation recorded and 1 unit added to inventory.");
      if (selectedReqId) await loadMatches(selectedReqId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record donation");
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const created = await api<Req>("/api/requests", {
        method: "POST",
        body: JSON.stringify({ ...form, hospital_id: Number(form.hospital_id), units_requested: Number(form.units_requested) }),
      });
      await load();
      await loadMatches(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create request");
    }
  }

  async function act(id: number, action: string) {
    setError("");
    try {
      await api(`/api/requests/${id}/${action}`, { method: "POST", body: JSON.stringify({}) });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    }
  }

  const lockedFacility = Boolean(user?.hospital_id && !isCentral(user?.role));

  return (
    <AppShell title="Blood Requests & Donor Fallback">
      <SampleBanner />
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      {msg && <p className="mb-3 text-sm text-emerald-700">{msg}</p>}
      {canWrite(user?.role) && (
        <Card className="mb-6">
          <h2 className="mb-3 font-semibold">Raise a blood requirement</h2>
          <form className="grid gap-3 md:grid-cols-3" onSubmit={create}>
            <Field label="Requesting hospital / facility">
              <select
                className={inputClass}
                value={form.hospital_id}
                disabled={lockedFacility}
                onChange={(e) => setForm({ ...form, hospital_id: e.target.value })}
                required
              >
                {facilities.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name} ({f.facility_type === "blood_bank" ? "Blood Bank" : "Hospital"})
                  </option>
                ))}
              </select>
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
              <th>Urgency</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const sourceId = r.assigned_source_hospital_id ?? r.suggested_source_hospital_id;
              const isSourceOrCentral = isCentral(user?.role) || (user?.hospital_id && sourceId === user.hospital_id);
              const isDestOrCentral = isCentral(user?.role) || (user?.hospital_id && r.requesting_hospital_id === user.hospital_id);
              const canApproveReject = canWrite(user?.role) && r.status === "pending" && (isSourceOrCentral || isDestOrCentral);
              return (
                <tr key={r.id}>
                  <td>#{r.id}</td>
                  <td>{r.requesting_hospital_name}</td>
                  <td>{r.suggested_source_hospital_name || "No stock match"}</td>
                  <td>{r.assigned_source_hospital_name || "—"}</td>
                  <td>
                    {r.blood_group} {componentLabel(r.component)}
                  </td>
                  <td>{r.units_requested}</td>
                  <td>
                    <Badge value={r.urgency === "critical" ? "critical_shortage" : r.urgency} />
                  </td>
                  <td>
                    <Badge value={r.status} />
                  </td>
                  <td className="space-x-2 whitespace-nowrap text-xs">
                    {canApproveReject && sourceId && (
                      <button className="text-emerald-700" onClick={() => act(r.id, "approve")}>
                        Approve
                      </button>
                    )}
                    {canApproveReject && (
                      <button className="text-red-700" onClick={() => act(r.id, "reject")}>
                        Reject
                      </button>
                    )}
                    {canWrite(user?.role) && r.status === "approved" && isSourceOrCentral && (
                      <button className="text-[#7a1f2b]" onClick={() => act(r.id, "dispatch")}>
                        Mark in transit
                      </button>
                    )}
                    {canWrite(user?.role) && r.status === "in_transit" && isDestOrCentral && (
                      <button className="text-emerald-700" onClick={() => act(r.id, "receive")}>
                        Confirm receipt
                      </button>
                    )}
                    <button className="text-slate-700 underline" onClick={() => loadMatches(r.id)}>
                      Donors
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="mt-4 text-xs text-slate-500">
          Destination inventory updates only when receipt is confirmed. If blood bank stock is insufficient, trigger donor matching to alert compatible nearby donors.
        </p>
      </Card>

      {selectedReqId !== null && (
        <Card className="mt-6 overflow-auto">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-semibold">Matched Donors for Request #{selectedReqId}</h2>
            {canWrite(user?.role) && (
              <Button onClick={() => findDonors(selectedReqId)}>Find & Alert Matching Donors</Button>
            )}
          </div>
          {matches.length === 0 ? (
            <Empty title="No donors matched yet" body="Click 'Find & Alert Matching Donors' to notify compatible eligible donors nearby." />
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Donor</th>
                  <th>Group</th>
                  <th>City</th>
                  <th>Phone</th>
                  <th>Distance</th>
                  <th>Score</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {matches.map((m) => (
                  <tr key={m.id}>
                    <td className="font-medium">{m.donor_name}</td>
                    <td>{m.donor_blood_group}</td>
                    <td>{m.donor_city}</td>
                    <td>{m.donor_phone || "—"}</td>
                    <td>{m.distance_km} km</td>
                    <td>{m.match_score}</td>
                    <td>
                      <Badge value={m.status} />
                    </td>
                    <td>
                      {canWrite(user?.role) && m.status === "accepted" && (
                        <button className="text-xs font-medium text-emerald-700" onClick={() => completeDonation(m.id)}>
                          Record donation (+1 unit)
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}
    </AppShell>
  );
}
