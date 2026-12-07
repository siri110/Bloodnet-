"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Badge, Button, Card, Empty, Field, SampleBanner, Stat, inputClass } from "@/components/ui";
import { api, isDonor, type User } from "@/lib/api";
import { GROUPS, componentLabel } from "@/lib/format";

type DonorProfile = {
  id: number;
  full_name: string;
  email: string;
  blood_group: string;
  city: string;
  address: string;
  phone: string;
  latitude: number | null;
  longitude: number | null;
  is_available: boolean;
  is_eligible: boolean;
  days_until_eligible: number;
  last_donation_date: string | null;
  total_donations: number;
  is_sample: boolean;
};

type Match = {
  id: number;
  request_id: number;
  hospital_name: string;
  hospital_city: string;
  blood_group: string;
  component: string;
  urgency: string;
  units_requested: number;
  distance_km: number;
  match_score: number;
  status: string;
  created_at: string;
};

type Donation = {
  id: number;
  hospital_name: string | null;
  request_id: number | null;
  blood_group: string;
  component: string;
  units: number;
  donation_date: string;
  notes: string | null;
};

export default function DonorPortalPage() {
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<DonorProfile | null>(null);
  const [matches, setMatches] = useState<Match[]>([]);
  const [donations, setDonations] = useState<Donation[]>([]);
  const [directory, setDirectory] = useState<DonorProfile[]>([]);
  const [filterGroup, setFilterGroup] = useState("");
  const [availableOnly, setAvailableOnly] = useState(false);
  const [form, setForm] = useState({ blood_group: "O+", city: "", address: "", phone: "" });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const me = await api<User>("/api/auth/me");
    setUser(me);
    if (isDonor(me.role)) {
      const [p, m, d] = await Promise.all([
        api<DonorProfile>("/api/donors/me"),
        api<Match[]>("/api/donors/me/matches"),
        api<Donation[]>("/api/donors/me/donations"),
      ]);
      setProfile(p);
      setMatches(m);
      setDonations(d);
      setForm({ blood_group: p.blood_group, city: p.city, address: p.address, phone: p.phone });
    } else {
      const q = new URLSearchParams();
      if (filterGroup) q.set("blood_group", filterGroup);
      if (availableOnly) q.set("available_only", "true");
      setDirectory(await api<DonorProfile[]>(`/api/donors?${q}`));
    }
  }

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, [filterGroup, availableOnly]);

  async function toggleAvailability() {
    if (!profile) return;
    const updated = await api<DonorProfile>("/api/donors/me", {
      method: "PATCH",
      body: JSON.stringify({ is_available: !profile.is_available }),
    });
    setProfile(updated);
    setMsg(`Availability set to ${updated.is_available ? "Available" : "Unavailable"}.`);
  }

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    const updated = await api<DonorProfile>("/api/donors/me", {
      method: "PATCH",
      body: JSON.stringify(form),
    });
    setProfile(updated);
    setMsg("Donor profile updated.");
  }

  async function respond(matchId: number, decision: "accepted" | "declined") {
    await api(`/api/donors/matches/${matchId}/respond`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    });
    setMsg(`Request ${decision}.`);
    await load();
  }

  if (user && !isDonor(user.role)) {
    return (
      <AppShell title="Registered Donor Directory">
        <SampleBanner />
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <select className={inputClass + " max-w-44"} value={filterGroup} onChange={(e) => setFilterGroup(e.target.value)}>
            <option value="">All blood groups</option>
            {GROUPS.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={availableOnly} onChange={(e) => setAvailableOnly(e.target.checked)} />
            Available donors only
          </label>
        </div>
        {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
        <Card className="overflow-auto">
          {directory.length === 0 ? (
            <Empty title="No matching donors" body="Adjust blood group or availability filters." />
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Blood Group</th>
                  <th>City</th>
                  <th>Phone</th>
                  <th>Availability</th>
                  <th>Eligibility</th>
                  <th>Donations</th>
                </tr>
              </thead>
              <tbody>
                {directory.map((d) => (
                  <tr key={d.id}>
                    <td className="font-medium">{d.full_name}</td>
                    <td>{d.blood_group}</td>
                    <td>{d.city}</td>
                    <td>{d.phone || "—"}</td>
                    <td>
                      <Badge value={d.is_available ? "available" : "unavailable"} />
                    </td>
                    <td>{d.is_eligible ? "Eligible now" : `Wait ${d.days_until_eligible}d`}</td>
                    <td>{d.total_donations}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </AppShell>
    );
  }

  return (
    <AppShell title="Donor Portal">
      <SampleBanner />
      {error && <p className="mb-3 text-sm text-red-700">{error}</p>}
      {msg && <p className="mb-3 text-sm text-emerald-700">{msg}</p>}

      {profile && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Blood group" value={profile.blood_group} hint={profile.city} />
            <Stat
              label="Availability"
              value={profile.is_available ? "Available" : "Paused"}
              hint={profile.is_available ? "Visible for urgent matches" : "Not receiving matches"}
            />
            <Stat
              label="Eligibility"
              value={profile.is_eligible ? "Eligible" : `${profile.days_until_eligible}d wait`}
              hint={profile.last_donation_date ? `Last donated ${profile.last_donation_date}` : "No prior donation"}
            />
            <Stat label="Total donations" value={profile.total_donations} hint="Recorded contributions" />
          </div>

          <div className="mt-6 grid gap-4 lg:grid-cols-3">
            <Card>
              <div className="flex items-center justify-between">
                <h2 className="font-semibold">My Profile & Availability</h2>
                <Button variant={profile.is_available ? "ghost" : "primary"} onClick={toggleAvailability}>
                  {profile.is_available ? "Pause availability" : "Set available"}
                </Button>
              </div>
              <form className="mt-4 space-y-3" onSubmit={saveProfile}>
                <Field label="Blood group">
                  <select className={inputClass} value={form.blood_group} onChange={(e) => setForm({ ...form, blood_group: e.target.value })}>
                    {GROUPS.map((g) => (
                      <option key={g}>{g}</option>
                    ))}
                  </select>
                </Field>
                <Field label="City">
                  <input className={inputClass} value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} />
                </Field>
                <Field label="Address">
                  <input className={inputClass} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
                </Field>
                <Field label="Phone">
                  <input className={inputClass} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
                </Field>
                <Button type="submit">Update profile</Button>
              </form>
            </Card>

            <Card className="overflow-auto lg:col-span-2">
              <h2 className="mb-3 font-semibold">Nearby & Eligible Blood Requests</h2>
              {matches.length === 0 ? (
                <Empty title="No active requests matched" body="You will be alerted here whenever a nearby hospital needs your compatible blood group." />
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Hospital</th>
                      <th>Requirement</th>
                      <th>Urgency</th>
                      <th>Distance</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {matches.map((m) => (
                      <tr key={m.id}>
                        <td>
                          <p className="font-medium">{m.hospital_name}</p>
                          <p className="text-xs text-slate-500">{m.hospital_city}</p>
                        </td>
                        <td>
                          {m.units_requested}u {m.blood_group} {componentLabel(m.component)}
                        </td>
                        <td>
                          <Badge value={m.urgency === "critical" ? "critical_shortage" : m.urgency} />
                        </td>
                        <td>{m.distance_km} km</td>
                        <td>
                          <Badge value={m.status} />
                        </td>
                        <td className="space-x-2 whitespace-nowrap text-xs">
                          {m.status === "notified" && (
                            <>
                              <button className="font-medium text-emerald-700" onClick={() => respond(m.id, "accepted")}>
                                Accept
                              </button>
                              <button className="font-medium text-red-700" onClick={() => respond(m.id, "declined")}>
                                Decline
                              </button>
                            </>
                          )}
                          {m.status === "accepted" && <span className="text-emerald-700">Confirmed — report to facility</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          <Card className="mt-6 overflow-auto">
            <h2 className="mb-3 font-semibold">Donation History</h2>
            {donations.length === 0 ? (
              <Empty title="No donations recorded yet" body="Completed donations will appear in your history." />
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Facility</th>
                    <th>Product</th>
                    <th>Units</th>
                    <th>Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {donations.map((d) => (
                    <tr key={d.id}>
                      <td>{d.donation_date}</td>
                      <td>{d.hospital_name || "Blood Bank"}</td>
                      <td>
                        {d.blood_group} {componentLabel(d.component)}
                      </td>
                      <td>{d.units}</td>
                      <td className="text-xs text-slate-500">{d.notes || "—"}</td>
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
