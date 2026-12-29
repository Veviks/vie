import { Outlet, ScrollRestoration, useLocation } from "react-router";

import { BottomNav } from "./BottomNav";

// The tab screens: on a computer their cards spread into columns.
const DASHBOARDS = new Set(["/", "/money", "/body", "/manifesto", "/year"]);

export function Layout() {
  const { pathname } = useLocation();
  return (
    <>
      {/* Keyed by path, so each screen mounts fresh and fades in. */}
      <main key={pathname} className={"screen page" + (DASHBOARDS.has(pathname) ? " screen--wide" : "")}>
        <Outlet />
      </main>
      <BottomNav />
      <ScrollRestoration />
    </>
  );
}
