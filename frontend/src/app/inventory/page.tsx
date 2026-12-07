"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, Field, SampleBanner, inputClass } from "@/components/ui";
import { api, canWrite, isCentral, type User } from "@/lib/api";
import { COMPONENTS, GROUPS, componentLabel } from "@/lib/format";

type Facility = { id: number; name: string; facility_type: string };

type Batch = {
  id: number;
  batch_code: string;
  hospital_id: number;
  hospital_name: string;
  blood_group: string;
  component: string;
  units: number;
  usable_units: number;
  reserved_units: number;
  collection_date: string;
  expiry_date: string;
  days_to_expiry: number;
  storage_condition: string;
  status: string;
  expiring_soon: boolean;
};

type Tx = {
  id: number;
  hospital_name: string;
  transaction_type: string;
  blood_group: string;
  component: string;
  units: number;
  notes: string;
  created_at: string;
};

export default function InventoryPage() {
  const [user, setUser] = useState<User | null>(null);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [txs, setTxs] = useState<Tx[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    hospital_id: "",
    blood_group: "O+",
    component: "prbc",
    units: "4",
    collection_date: "",
    notes: "",
  });
  const [issue, setIssue] = useState({ blood_group: "O+", component: "prbc", units: "1", hospital_id: "" });

  async function load() {
    const [b, t, me, facs] = await Promise.all([
      api<Batch[]>("/api/inventory/batches"),
      api<Tx[]>("/api/inventory/transactions"),
      api<User>("/api/auth/me"),
      api<Facility[]>("/api/hospitals"),
    ]);
    setBatches(b);
    setTxs(t);
    setUser(me);
    setFacilities(facs);
    if (me.hospital_id) {
      setForm((f) => ({ ...f, hospital_id: String(me.hospital_id) }));
      setIssue((f) => ({ ...f, hospital_id: String(me.hospital_id) }));
    } else if (facs.length > 0) {
      setForm((f) => (f.hospital_id ? f : { ...f, hospital_id: String(facs[0].id) }));
      setIssue((f) => (f.hospital_id ? f : { ...f, hospital_id: String(facs[0].id) }));
    }
  }

  useEffect(() => {
    setForm((f) => (f.collection_date ? f : { ...f, collection_date: new Date().toISOString().slice(0, 10) }));
    load().catch((e) => setError(e.message));
  }, []);

  async function receive(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/api/inventory/receive", {
        method: "POST",
        body: JSON.stringify({
          hospital_id: Number(form.hospital_id),
          blood_group: form.blood_group,
          component: form.component,
          units: Number(form.units),
          collection_date: form.collection_date,
          notes: form.notes,
        }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Receive failed");
    } finally {
      setBusy(false);
    }
  }

  async function doIssue(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/api/inventory/issue", {
        method: "POST",
        body: JSON.stringify({
          hospital_id: Number(issue.hospital_id),
          blood_group: issue.blood_group,
          component: issue.component,
          units: Number(issue.units),
        }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Issue failed");
    } finally {
      setBusy(false);
    }
  }

  async function expire(batch: Batch, kind: "expire" | "discard") {
    setBusy(true);
    try {
      await api(`/api/inventory/${kind}`, {
        method: "POST",
        body: JSON.stringify({ hospital_id: batch.hospital_id, batch_id: batch.id }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed");
    } finally {
      setBusy(false);
    }
  }

  const write = canWrite(user?.role);
  const lockedFacility = Boolean(user?.hospital_id && !isCentral(user?.role));

  return (
    <AppShell title="Blood Inventory">
      <SampleBanner />
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      {write && (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <h2 className="mb-3 font-semibold">Receive stock</h2>
            <form className="grid gap-3 sm:grid-cols-2" onSubmit={receive}>
              <Field label="Facility">
                <select className={inputClass} value={form.hospital_id} disabled={lockedFacility} onChange={(e) => setForm({ ...form, hospital_id: e.target.value })} required>
                  {facilities.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Units">
                <input className={inputClass} type="number" min={1} value={form.units} onChange={(e) => setForm({ ...form, units: e.target.value })} />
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
              <Field label="Collection date">
                <input className={inputClass} type="date" value={form.collection_date} onChange={(e) => setForm({ ...form, collection_date: e.target.value })} />
              </Field>
              <div className="flex items-end">
                <Button type="submit" disabled={busy}>
                  Add received units
                </Button>
              </div>
            </form>
            <p className="mt-3 text-xs text-slate-500">Expiry defaults to component-specific shelf life. Platelets, plasma, PRBC and whole blood are not interchangeable.</p>
          </Card>
          <Card>
            <h2 className="mb-3 font-semibold">Issue units (FEFO)</h2>
            <form className="grid gap-3 sm:grid-cols-2" onSubmit={doIssue}>
              <Field label="Facility">
                <select className={inputClass} value={issue.hospital_id} disabled={lockedFacility} onChange={(e) => setIssue({ ...issue, hospital_id: e.target.value })} required>
                  {facilities.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Units">
                <input className={inputClass} type="number" min={1} value={issue.units} onChange={(e) => setIssue({ ...issue, units: e.target.value })} />
              </Field>
              <Field label="Blood group">
                <select className={inputClass} value={issue.blood_group} onChange={(e) => setIssue({ ...issue, blood_group: e.target.value })}>
                  {GROUPS.map((g) => (
                    <option key={g}>{g}</option>
                  ))}
                </select>
              </Field>
              <Field label="Component">
                <select className={inputClass} value={issue.component} onChange={(e) => setIssue({ ...issue, component: e.target.value })}>
                  {COMPONENTS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </Field>
              <div className="sm:col-span-2">
                <Button type="submit" disabled={busy}>
                  Issue by earliest expiry
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      <Card className="mt-6 overflow-auto">
        <h2 className="mb-4 font-semibold">Batches</h2>
        {batches.length === 0 ? (
          <Empty title="No inventory batches" body="Receive stock or wait for sample seed data to load." />
        ) : (
          <table>
            <thead>
              <tr>
                <th>Batch</th>
                <th>Hospital</th>
                <th>Product</th>
                <th>Usable</th>
                <th>Expiry</th>
                <th>Storage</th>
                <th>Status</th>
                {write && <th></th>}
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => (
                <tr key={b.id} className={b.expiring_soon ? "bg-amber-50" : ""}>
                  <td>{b.batch_code}</td>
                  <td>{b.hospital_name}</td>
                  <td>
                    {b.blood_group} {componentLabel(b.component)}
                  </td>
                  <td>
                    {b.usable_units} / {b.units}
                    {b.reserved_units ? ` (${b.reserved_units} reserved)` : ""}
                  </td>
                  <td>
                    {b.expiry_date} ({b.days_to_expiry}d)
                  </td>
                  <td className="text-xs">{b.storage_condition}</td>
                  <td>
                    <Badge value={b.expiring_soon ? "expiring_soon" : b.status} />
                  </td>
                  {write && (
                    <td className="space-x-2">
                      <button className="text-xs text-amber-700" onClick={() => expire(b, "expire")}>
                        Expire
                      </button>
                      <button className="text-xs text-red-700" onClick={() => expire(b, "discard")}>
                        Discard
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card className="mt-6 overflow-auto">
        <h2 className="mb-4 font-semibold">Immutable transaction history</h2>
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Hospital</th>
              <th>Type</th>
              <th>Product</th>
              <th>Units</th>
              <th>Notes</th>
            </tr>
          </thead>
          <tbody>
            {txs.map((t) => (
              <tr key={t.id}>
                <td>{new Date(t.created_at).toLocaleString()}</td>
                <td>{t.hospital_name}</td>
                <td>{t.transaction_type}</td>
                <td>
                  {t.blood_group} {componentLabel(t.component)}
                </td>
                <td>{t.units}</td>
                <td className="text-xs">{t.notes}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </AppShell>
  );
}
