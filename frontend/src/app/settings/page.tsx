"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Card, SampleBanner } from "@/components/ui";
import { api, type User } from "@/lib/api";

export default function SettingsPage() {
  const [user, setUser] = useState<User | null>(null);
  useEffect(() => {
    api<User>("/api/auth/me").then(setUser);
  }, []);

  return (
    <AppShell title="Settings">
      <SampleBanner />
      <Card>
        <h2 className="font-semibold">Signed-in profile</h2>
        <dl className="mt-4 grid gap-3 text-sm md:grid-cols-2">
          <div>
            <dt className="text-slate-500">Name</dt>
            <dd>{user?.full_name}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Email</dt>
            <dd>{user?.email}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Role</dt>
            <dd className="capitalize">{user?.role.replaceAll("_", " ")}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Hospital scope</dt>
            <dd>{user?.hospital_name || "All sample hospitals"}</dd>
          </div>
        </dl>
      </Card>
      <Card className="mt-4">
        <h2 className="font-semibold">Component handling notes</h2>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-600">
          <li>Whole blood: typically 35 days at 2–6°C.</li>
          <li>PRBC: typically 42 days at 2–6°C.</li>
          <li>Platelets: typically 5 days at 20–24°C with agitation.</li>
          <li>Plasma: typically 365 days frozen at ≤ −18°C.</li>
        </ul>
      </Card>
    </AppShell>
  );
}
