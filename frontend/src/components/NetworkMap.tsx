"use client";

import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";

export type MapFacility = {
  id: number;
  code: string;
  name: string;
  address: string;
  city: string;
  latitude: number | null;
  longitude: number | null;
  total_units: number;
  status: string;
  facility_type: string;
};

function markerColor(facility: MapFacility): string {
  if (facility.status === "shortage") return "#dc2626";
  if (facility.status === "surplus") return "#059669";
  return facility.facility_type === "blood_bank" ? "#7a1f2b" : "#2563eb";
}

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export default function NetworkMap({ facilities }: { facilities: MapFacility[] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<import("leaflet").Map | null>(null);
  const layerRef = useRef<import("leaflet").LayerGroup | null>(null);

  useEffect(() => {
    let cancelled = false;
    const mapped = facilities.filter(
      (f) => f.latitude != null && f.longitude != null && Number.isFinite(f.latitude) && Number.isFinite(f.longitude)
    );

    async function render() {
      if (!containerRef.current) return;
      const L = (await import("leaflet")).default;
      if (cancelled || !containerRef.current) return;

      if (!mapRef.current) {
        const map = L.map(containerRef.current, {
          center: [12.9352, 77.588],
          zoom: 12,
          scrollWheelZoom: true,
        });
        L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "&copy; OpenStreetMap contributors",
          maxZoom: 19,
        }).addTo(map);
        mapRef.current = map;
        layerRef.current = L.layerGroup().addTo(map);
      }

      const map = mapRef.current;
      const layer = layerRef.current!;
      layer.clearLayers();

      const bounds: [number, number][] = [];
      for (const f of mapped) {
        const lat = f.latitude!;
        const lon = f.longitude!;
        bounds.push([lat, lon]);
        const isBank = f.facility_type === "blood_bank";
        const color = markerColor(f);

        const marker = L.circleMarker([lat, lon], {
          radius: isBank ? 10 : 8,
          fillColor: color,
          color: "#ffffff",
          weight: 2,
          opacity: 1,
          fillOpacity: 0.92,
        });

        marker.bindTooltip(escapeHtml(f.name), { direction: "top", offset: [0, -8] });
        marker.bindPopup(
          `<div style="min-width:190px;font-family:Segoe UI,sans-serif;">
            <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.06em;color:#64748b;margin-bottom:2px;">
              ${isBank ? "Blood Bank" : "Hospital"} · ${escapeHtml(f.code)}
            </div>
            <div style="font-weight:600;font-size:13px;color:#0f172a;margin-bottom:4px;">
              ${escapeHtml(f.name)}
            </div>
            <div style="font-size:12px;color:#475569;margin-bottom:6px;">
              ${escapeHtml(f.address)}
            </div>
            <div style="font-size:12px;color:#0f172a;margin-bottom:6px;">
              <strong>${f.total_units}</strong> usable units · <span style="text-transform:capitalize;">${escapeHtml(f.status)}</span>
            </div>
            <a href="/network/${f.id}" style="font-size:12px;font-weight:600;color:#7a1f2b;text-decoration:none;">
              View inventory details →
            </a>
          </div>`
        );
        marker.addTo(layer);
      }

      if (bounds.length === 1) {
        map.setView(bounds[0], 14);
      } else if (bounds.length > 1) {
        map.fitBounds(bounds, { padding: [32, 32], maxZoom: 14 });
      }
      setTimeout(() => map.invalidateSize(), 100);
    }

    render();
    return () => {
      cancelled = true;
    };
  }, [facilities]);

  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        layerRef.current = null;
      }
    };
  }, []);

  return (
    <div>
      <div
        ref={containerRef}
        className="h-96 w-full overflow-hidden rounded-xl border border-[#eadfdf] bg-slate-100"
      />
      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#dc2626]" /> Shortage
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#059669]" /> Surplus
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#7a1f2b]" /> Blood Bank (adequate)
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#2563eb]" /> Hospital (adequate)
        </span>
      </div>
    </div>
  );
}
