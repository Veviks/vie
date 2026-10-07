import { Outlet, ScrollRestoration, useLocation } from "react-router";

import { BottomNav } from "./BottomNav";

export function Layout() {
  const { pathname } = useLocation();
  return (
    <>
      {/* Keyed by path, so each screen mounts fresh and fades in. */}
      <main key={pathname} className="screen page">
        <Outlet />
      </main>
      <BottomNav />
      <ScrollRestoration />
    </>
  );
}
