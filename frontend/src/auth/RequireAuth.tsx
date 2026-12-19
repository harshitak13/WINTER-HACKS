import { useEffect, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { getCurrentUser } from "aws-amplify/auth";
import { Hub } from "aws-amplify/utils";
import { USE_MOCKS } from "@/api/client";
import { Skeleton } from "@/components/ui";

type State = "checking" | "in" | "out";

/** Coordinator pages only. Sends anyone who is not signed in to /login and brings them back after. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  const [state, setState] = useState<State>(USE_MOCKS ? "in" : "checking");

  useEffect(() => {
    if (USE_MOCKS) return;
    let alive = true;
    const check = () =>
      getCurrentUser()
        .then(() => alive && setState("in"))
        .catch(() => alive && setState("out"));
    void check();
    // Signing out in another part of the app (or an expired session) lands here too.
    const stop = Hub.listen("auth", ({ payload }) => {
      if (payload.event === "signedOut" || payload.event === "tokenRefresh_failure") setState("out");
      if (payload.event === "signedIn") setState("in");
    });
    return () => {
      alive = false;
      stop();
    };
  }, []);

  if (state === "checking") {
    return (
      <div className="mx-auto max-w-3xl space-y-4 p-4" role="status" aria-label="Checking sign-in">
        <Skeleton className="h-12" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (state === "out") {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  return <>{children}</>;
}

export default RequireAuth;
