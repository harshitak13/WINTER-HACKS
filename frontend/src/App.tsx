// Every route in the app (contract 11.1). Owners replace their own page file under src/pages,
// so nobody else needs to edit this file.
import { lazy, Suspense } from "react";
import { Link, Navigate, Route, Routes } from "react-router-dom";
import { RequireAuth } from "@/auth/RequireAuth";
import { Layout } from "@/components/Layout";
import { Skeleton } from "@/components/ui";
import { useLang } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";

// Each page is its own chunk: a guest opening /g/<token> on mobile data never downloads the planner.
const Login = lazy(() => import("@/auth/Login"));
const Events = lazy(() => import("@/pages/Events"));
const VenueEditor = lazy(() => import("@/pages/VenueEditor"));
const Guests = lazy(() => import("@/pages/Guests"));
const Plan = lazy(() => import("@/pages/Plan"));
const Dashboard = lazy(() => import("@/pages/Dashboard"));
const Rides = lazy(() => import("@/pages/Rides"));
const Checkin = lazy(() => import("@/pages/Checkin"));
const Kiosk = lazy(() => import("@/pages/Kiosk"));
const GuestPage = lazy(() => import("@/pages/GuestPage"));
const TablePage = lazy(() => import("@/pages/TablePage"));

function PageLoading() {
  const { t } = useLang();
  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4" role="status" aria-label={t("common.loading")}>
      <Skeleton className="h-10 w-2/3" />
      <Skeleton className="h-64" />
    </div>
  );
}

function NotFound() {
  const { t } = useLang();
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-3 p-6 text-center">
      <LanguageSwitch />
      <p aria-hidden className="text-5xl">🪔</p>
      <h1 className="text-2xl font-bold text-maroon">{t("notFound.title")}</h1>
      <p className="text-gray-700">{t("notFound.hint")}</p>
      <Link to="/" className="font-semibold text-maroon underline">{t("notFound.home")}</Link>
    </main>
  );
}

export default function App() {
  return (
    <Suspense fallback={<PageLoading />}>
      <Routes>
        <Route path="/login" element={<Login />} />

        {/* Coordinator pages: signed in, inside the layout with the tabs. */}
        <Route element={<RequireAuth><Layout /></RequireAuth>}>
          <Route path="/" element={<Navigate to="/events" replace />} />
          <Route path="/events" element={<Events />} />
          <Route path="/events/:eventId" element={<Navigate to="guests" replace />} />
          <Route path="/events/:eventId/venue" element={<VenueEditor />} />
          <Route path="/events/:eventId/guests" element={<Guests />} />
          <Route path="/events/:eventId/plan" element={<Plan />} />
          <Route path="/events/:eventId/live" element={<Dashboard />} />
          <Route path="/events/:eventId/rides" element={<Rides />} />
        </Route>

        {/* The usher's phone at the gate: signed in, full screen. */}
        <Route path="/checkin/:eventId" element={<RequireAuth><Checkin /></RequireAuth>} />

        {/* Public: the token or table in the link is all a guest needs. */}
        <Route path="/kiosk/:eventId" element={<Kiosk />} />
        <Route path="/g/:token" element={<GuestPage />} />
        <Route path="/t/:eventId/:tableId" element={<TablePage />} />

        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
