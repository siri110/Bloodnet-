"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import AppShell from "@/components/AppShell";
import { Badge, Card, SampleBanner } from "@/components/ui";
import { api } from "@/lib/api";
import { componentLabel } from "@/lib/format";

function HospitalDetailContent() {
  const params = useParams<{ id: string }>();
  const [hospital, setHospital] = useState<Record<string, unknown> | null>(null);
  const [batches, setBatches] = useState<any[]>([]);

  useEffect(() => {
    api<Record<string, unknown>>(`/api/hospitals/${params.id}`).then(setHospital);
    api<any[]>(`/api/inventory/batches?hospital_id=${params.id}`).then(setBatches);
  }, [params.id]);

  return (
    <AppShell title={(hospital?.name as string) || "Hospital"}>
      <SampleBanner />
      {hospital && (
        <Card className="mb-4">
          <p>{hospital.address as string}</p>
          <p className="text-sm text-slate-500">
            {hospital.contact_phone as string} · {hospital.contact_email as string}
          </p>
          <p className="mt-2 text-sm">
            Stored coordinates: {String(hospital.latitude)}, {String(hospital.longitude)}
          </p>
          <div className="mt-3">
            <Badge value={String(hospital.status)} />
          </div>
        </Card>
      )}
      <Card className="overflow-auto">
        <h2 className="mb-3 font-semibold">Availability</h2>
        <table>
          <thead>
            <tr>
              <th>Batch</th>
              <th>Product</th>
              <th>Usable</th>
              <th>Expiry</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((b) => (
              <tr key={b.id}>
                <td>{b.batch_code}</td>
                <td>
                  {b.blood_group} {componentLabel(b.component)}
                </td>
                <td>{b.usable_units}</td>
                <td>{b.expiry_date}</td>
                <td>
                  <Badge value={b.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </AppShell>
  );
}

export default function HospitalDetailPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading hospital…</div>}>
      <HospitalDetailContent />
    </Suspense>
  );
}
