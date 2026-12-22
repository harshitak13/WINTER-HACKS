import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useParams } from "react-router-dom";
import { signOut } from "aws-amplify/auth";
import { ChevronDown, ExternalLink, LogOut, Mic, ScanLine } from "lucide-react";
import { toast } from "sonner";
import { USE_MOCKS } from "@/api/client";
import { useEvent } from "@/api/venue";
import { cn } from "@/components/ui";
import { useLang, type Key } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";

const TABS: { to: string; label: Key }[] = [
  { to: "venue", label: "nav.venue" },
  { to: "guests", label: "nav.guests" },
  { to: "plan", label: "nav.plan" },
  { to: "live", label: "nav.live" },
  { to: "rides", label: "nav.rides" },
];

function UserMenu() {
  const [open, setOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { t } = useLang();

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !menu.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const leave = async () => {
    setOpen(false);
    if (USE_MOCKS) {
      toast.info(t("nav.mockSignOut"));
      return;
    }
    try {
      await signOut();
      navigate("/login", { replace: true });
    } catch {
      toast.error(t("nav.signOutFailed"));
    }
  };

  return (
    <div ref={menu} className="relative">
      <button
        type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="flex min-h-10 items-center gap-1 rounded-lg px-2 text-sm font-semibold text-white/90 hover:bg-white/10"
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-marigold text-xs font-bold text-gray-900">{USE_MOCKS ? "M" : "C"}</span>
        <span className="hidden lg:inline">{USE_MOCKS ? t("nav.mockMode") : t("nav.coordinator")}</span>
        <ChevronDown className="h-4 w-4" aria-hidden />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-40 mt-1 w-44 rounded-xl bg-white p-1 text-gray-900 shadow-lg ring-1 ring-black/10">
          <Link role="menuitem" to="/events" onClick={() => setOpen(false)} className="block rounded-lg px-3 py-2 text-sm hover:bg-cream">{t("nav.allWeddings")}</Link>
          <button role="menuitem" type="button" onClick={() => void leave()} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-cream">
            <LogOut className="h-4 w-4" aria-hidden /> {t("nav.signOut")}
          </button>
        </div>
      )}
    </div>
  );
}

/** The frame around every coordinator page: logo, wedding name, tabs, check-in and kiosk links. */
export function Layout() {
  const { eventId } = useParams();
  const { data: event } = useEvent(eventId ?? "");
  const { t } = useLang();

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 bg-maroon text-white shadow-md print:hidden">
        <div className="mx-auto flex max-w-[1500px] items-center gap-3 px-3 py-2 sm:px-4">
          <Link to="/events" className="flex shrink-0 items-center gap-2 font-display text-lg font-bold">
            <span aria-hidden>🪔</span>
            <span className="hidden sm:inline">Shaadi Sorted</span>
          </Link>
          {eventId && (
            <p className="min-w-0 flex-1 truncate border-l border-white/25 pl-3 text-sm text-white/90" title={event?.name}>
              {event?.name ?? "…"}
              {event?.demoMode && <span className="ml-2 rounded-full bg-marigold px-2 py-0.5 text-xs font-semibold text-gray-900">{t("nav.demo")}</span>}
            </p>
          )}
          {!eventId && <span className="flex-1" />}
          {eventId && (
            <div className="flex shrink-0 items-center gap-1">
              <a
                href={`/checkin/${eventId}`} target="_blank" rel="noreferrer"
                className="flex min-h-10 items-center gap-1.5 rounded-lg bg-white/10 px-3 text-sm font-semibold hover:bg-white/20"
              >
                <ScanLine className="h-4 w-4" aria-hidden /> <span aria-hidden className="hidden md:inline">{t("nav.checkin")}</span>
                <ExternalLink className="hidden h-3 w-3 opacity-70 md:inline" aria-hidden />
                <span className="sr-only">{t("nav.checkin")} ({t("nav.newTab")})</span>
              </a>
              <a
                href={`/kiosk/${eventId}`} target="_blank" rel="noreferrer"
                className="flex min-h-10 items-center gap-1.5 rounded-lg bg-white/10 px-3 text-sm font-semibold hover:bg-white/20"
              >
                <Mic className="h-4 w-4" aria-hidden /> <span aria-hidden className="hidden md:inline">{t("nav.kiosk")}</span>
                <ExternalLink className="hidden h-3 w-3 opacity-70 md:inline" aria-hidden />
                <span className="sr-only">{t("nav.kiosk")} ({t("nav.newTab")})</span>
              </a>
            </div>
          )}
          <LanguageSwitch variant="menu" />
          <UserMenu />
        </div>
        {eventId && (
          <nav aria-label={t("nav.sections")} className="mx-auto flex max-w-[1500px] gap-1 overflow-x-auto px-2 sm:px-3">
            {TABS.map((tab) => (
              <NavLink
                key={tab.to} to={`/events/${eventId}/${tab.to}`}
                className={({ isActive }) => cn(
                  "whitespace-nowrap rounded-t-lg px-4 py-2 text-sm font-semibold",
                  isActive ? "bg-cream text-maroon" : "text-white/85 hover:bg-white/10 hover:text-white",
                )}
              >
                {t(tab.label)}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="mx-auto w-full max-w-[1500px] flex-1">
        <Outlet />
      </main>
    </div>
  );
}

export default Layout;
