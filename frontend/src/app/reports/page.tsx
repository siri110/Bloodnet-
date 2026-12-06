"use client";

import AppShell from "@/components/AppShell";
import { Card, SampleBanner } from "@/components/ui";
import { API_URL, getToken } from "@/lib/api";

const REPORTS = [
  ["daily-consumption", "Daily blood consumption"],
  ["weekly-demand", "Weekly demand"],
  ["monthly-demand", "Monthly demand"],
  ["group-inventory", "Blood group-wise inventory"],
  ["component-inventory", "Component-wise inventory"],
  ["hospital-stock", "Hospital-wise stock"],
  ["predicted-vs-actual", "Predicted versus actual demand"],
  ["shortage-incidents", "Shortage incidents"],
  ["expired-discarded", "Expired and discarded units"],
  ["transfer-history", "Transfer history"],
  ["optimization-results", "Optimization results"],
];

export default function ReportsPage() {
  async function download(type: string) {
    const res = await fetch(`${API_URL}/api/reports/${type}`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${type}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <AppShell title="Reports & Analytics">
      <SampleBanner />
      <div className="grid gap-4 md:grid-cols-2">
        {REPORTS.map(([type, label]) => (
          <Card key={type}>
            <p className="font-medium">{label}</p>
            <p className="mt-1 text-sm text-slate-500">CSV export of current sample-database records.</p>
            <button className="mt-4 text-sm font-medium text-[#7a1f2b]" onClick={() => download(type)}>
              Download CSV
            </button>
          </Card>
        ))}
      </div>
    </AppShell>
  );
}
