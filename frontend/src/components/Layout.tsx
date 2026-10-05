import { Outlet } from "react-router";

import { BottomNav } from "./BottomNav";

export function Layout() {
  return (
    <>
      <main className="screen">
        <Outlet />
      </main>
      <BottomNav />
    </>
  );
}
