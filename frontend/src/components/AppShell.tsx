"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ClipboardList,
  Droplets,
  LayoutDashboard,
  LineChart,
  LogOut,
  Search,
  Settings,
  Shuffle,
} from "lucide-react";
import { api, clearToken, getToken, type User } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/inventory", label: "Blood Inventory", icon: Droplets },
  { href: "/forecasting", label: "Demand Forecasting", icon: LineChart },
  { href: "/alerts", label: "Shortage Alerts", icon: AlertTriangle },
  { href: "/optimization", label: "Inventory Optimization", icon: Shuffle },
  { href: "/network", label: "Hospital Network", icon: Building2 },
  { href: "/requests", label: "Blood Requests", icon: ClipboardList },
  { href: "/reports", label: "Reports & Analytics", icon: BarChart3 },
  { href: "/settings", label: "Settings", icon: Settings },
];

export default function AppShell({ children, title }: { children: React.ReactNode; title: string }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [notes, setNotes] = useState<{ id: number; title: string; message: string; is_read: boolean }[]>([]);
  const [openNotes, setOpenNotes] = useState(false);
  const [query, setQuery] = useState("");
  const [dateLabel, setDateLabel] = useState("");

  useEffect(() => {
    setDateLabel(
      new Date().toLocaleDateString("en-IN", {
        weekday: "long",
        year: "numeric",
        month: "long",
        day: "numeric",
      })
    );
    if (!getToken()) {
      router.replace("/login");
      return;
    }
    api<User>("/api/auth/me").then(setUser).catch(() => router.replace("/login"));
    api<typeof notes>("/api/notifications").then(setNotes).catch(() => undefined);
  }, [router]);

  return (
    <div className="min-h-screen bg-[#f4f2f1] text-slate-800">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-[#eadfdf] bg-white md:flex">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#7a1f2b] text-white">
            <Activity size={20} />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-wide text-[#7a1f2b]">BLOODNET</p>
            <p className="text-[11px] text-slate-500">Sample city network</p>
          </div>
        </div>
        <nav className="flex-1 space-y-1 px-3">
          {NAV.map((item) => {
            const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition ${
                  active ? "bg-[#7a1f2b] text-white shadow-sm" : "text-slate-600 hover:bg-[#f8f1f2]"
                }`}
              >
                <Icon size={17} />
                {item.label}
              </Link>
            );
          })}
        </nav>
        <p className="px-5 py-4 text-[11px] leading-relaxed text-slate-400">
          All hospitals, forecasts and transfers in this build are labelled sample data for an academic operations-management project.
        </p>
      </aside>

      <div className="md:pl-64">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-[#eadfdf] bg-white/90 px-4 py-3 backdrop-blur md:px-8">
          <div>
            <p className="text-xs uppercase tracking-[0.18em] text-[#9a4a55]">Operations console</p>
            <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
          </div>
          <div className="flex items-center gap-3">
            <label className="hidden items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm lg:flex">
              <Search size={14} className="text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search hospitals, groups..."
                className="w-52 bg-transparent outline-none"
              />
            </label>
            <div className="relative">
              <button
                onClick={() => setOpenNotes((v) => !v)}
                className="relative rounded-full border border-slate-200 p-2 hover:bg-slate-50"
                aria-label="Notifications"
              >
                <Bell size={16} />
                {notes.some((n) => !n.is_read) && (
                  <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-[#7a1f2b]" />
                )}
              </button>
              {openNotes && (
                <div className="absolute right-0 mt-2 w-80 rounded-2xl border border-slate-200 bg-white p-3 shadow-xl">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Notifications</p>
                  <div className="max-h-72 space-y-2 overflow-auto">
                    {notes.length === 0 && <p className="text-sm text-slate-500">No notifications yet.</p>}
                    {notes.slice(0, 8).map((n) => (
                      <div key={n.id} className="rounded-xl bg-slate-50 p-2">
                        <p className="text-sm font-medium">{n.title}</p>
                        <p className="text-xs text-slate-500">{n.message}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium">{user?.full_name || "Loading"}</p>
              <p className="text-[11px] capitalize text-slate-500">{user?.role?.replaceAll("_", " ")}</p>
            </div>
            <button
              onClick={() => {
                clearToken();
                router.push("/login");
              }}
              className="rounded-full border border-slate-200 p-2 hover:bg-slate-50"
              aria-label="Sign out"
            >
              <LogOut size={16} />
            </button>
          </div>
        </header>
        <div className="px-4 pt-3 text-xs text-slate-500 md:px-8">{dateLabel}</div>
        <main className="px-4 py-4 md:px-8 md:py-6">{children}</main>
      </div>
    </div>
  );
}
