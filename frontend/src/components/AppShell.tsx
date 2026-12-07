"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  BarChart3,
  Bell,
  Building2,
  ClipboardList,
  Droplets,
  HeartHandshake,
  LayoutDashboard,
  LineChart,
  LogOut,
  Menu,
  Search,
  Settings,
  Shuffle,
  X,
} from "lucide-react";
import { API_URL, api, clearToken, getToken, isDonor, type User } from "@/lib/api";

const ALL_NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "donor", "read_only"] },
  { href: "/donor", label: "Donor Portal", donorLabel: "My Donor Portal", staffLabel: "Donor Directory", icon: HeartHandshake, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "donor", "read_only"] },
  { href: "/inventory", label: "Blood Inventory", icon: Droplets, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/requests", label: "Blood Requests", icon: ClipboardList, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/transfers", label: "Transfers", icon: ArrowLeftRight, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/forecasting", label: "Demand Forecasting", icon: LineChart, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/alerts", label: "Shortage Alerts", icon: AlertTriangle, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/optimization", label: "Optimization", icon: Shuffle, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/network", label: "Network & Banks", icon: Building2, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "donor", "read_only"] },
  { href: "/reports", label: "Reports & Analytics", icon: BarChart3, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "read_only"] },
  { href: "/settings", label: "Settings", icon: Settings, roles: ["central_admin", "hospital_admin", "blood_bank_admin", "donor", "read_only"] },
];

type Note = { id: number; title: string; message: string; is_read: boolean };

export default function AppShell({ children, title }: { children: React.ReactNode; title: string }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [openNotes, setOpenNotes] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [dateLabel, setDateLabel] = useState("");

  const loadNotifications = useCallback(() => {
    api<Note[]>("/api/notifications").then(setNotes).catch(() => undefined);
  }, []);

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
    loadNotifications();

    const wsUrl = API_URL.replace(/^http/, "ws") + "/ws/inventory";
    const ws = new WebSocket(wsUrl);
    ws.onmessage = () => loadNotifications();
    return () => ws.close();
  }, [router, loadNotifications]);

  const navItems = ALL_NAV.filter((item) => !user || item.roles.includes(user.role));

  function handleSearch(e: FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    router.push(trimmed ? `/network?q=${encodeURIComponent(trimmed)}` : "/network");
  }

  async function markRead(id: number) {
    await api(`/api/notifications/${id}/read`, { method: "POST" }).catch(() => undefined);
    setNotes((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
  }

  async function markAllRead() {
    await api("/api/notifications/read-all", { method: "POST" }).catch(() => undefined);
    setNotes((prev) => prev.map((n) => ({ ...n, is_read: true })));
  }

  const sidebarContent = (
    <>
      <div className="flex items-center justify-between px-5 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#7a1f2b] text-white">
            <Activity size={20} />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-wide text-[#7a1f2b]">BLOODNET</p>
            <p className="text-[11px] text-slate-500">Unified blood network</p>
          </div>
        </div>
        <button className="rounded-lg p-1 text-slate-500 md:hidden" onClick={() => setMobileOpen(false)} aria-label="Close menu">
          <X size={18} />
        </button>
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto px-3">
        {navItems.map((item) => {
          const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
          const Icon = item.icon;
          const label =
            item.href === "/donor"
              ? isDonor(user?.role)
                ? item.donorLabel
                : item.staffLabel
              : item.label;
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition ${
                active ? "bg-[#7a1f2b] text-white shadow-sm" : "text-slate-600 hover:bg-[#f8f1f2]"
              }`}
            >
              <Icon size={17} />
              {label}
            </Link>
          );
        })}
      </nav>
      <p className="px-5 py-4 text-[11px] leading-relaxed text-slate-400">
        All hospitals, blood banks, donors and forecasts in this build include labelled sample data for operations-management demonstration.
      </p>
    </>
  );

  return (
    <div className="min-h-screen bg-[#f4f2f1] text-slate-800">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-[#eadfdf] bg-white md:flex">
        {sidebarContent}
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <div className="fixed inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-50 flex w-64 flex-col bg-white shadow-xl">{sidebarContent}</aside>
        </div>
      )}

      <div className="md:pl-64">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-[#eadfdf] bg-white/90 px-4 py-3 backdrop-blur md:px-8">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-200 p-2 md:hidden"
              aria-label="Open menu"
            >
              <Menu size={16} />
            </button>
            <div>
              <p className="text-xs uppercase tracking-[0.18em] text-[#9a4a55]">
                {user?.role ? `${user.role.replaceAll("_", " ")} portal` : "Operations console"}
              </p>
              <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <form onSubmit={handleSearch} className="hidden items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-sm lg:flex">
              <Search size={14} className="text-slate-400" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search hospitals, blood banks..."
                className="w-52 bg-transparent outline-none"
              />
            </form>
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
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Notifications</p>
                    {notes.some((n) => !n.is_read) && (
                      <button onClick={markAllRead} className="text-xs font-medium text-[#7a1f2b] hover:underline">
                        Mark all read
                      </button>
                    )}
                  </div>
                  <div className="max-h-72 space-y-2 overflow-auto">
                    {notes.length === 0 && <p className="text-sm text-slate-500">No notifications yet.</p>}
                    {notes.slice(0, 10).map((n) => (
                      <button
                        key={n.id}
                        type="button"
                        onClick={() => markRead(n.id)}
                        className={`w-full rounded-xl p-2 text-left transition ${n.is_read ? "bg-slate-50 opacity-70" : "border border-[#eadfdf] bg-[#fdf7f7]"}`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-medium">{n.title}</p>
                          {!n.is_read && <span className="h-1.5 w-1.5 rounded-full bg-[#7a1f2b]" />}
                        </div>
                        <p className="text-xs text-slate-500">{n.message}</p>
                      </button>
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
