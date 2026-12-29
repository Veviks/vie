import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router";
import { registerSW } from "virtual:pwa-register";

import { AuthProvider } from "./auth";
import { Layout } from "./components/Layout";
import { RequireAuth } from "./components/RequireAuth";
import { Account } from "./screens/Account";
import { Alerts } from "./screens/Alerts";
import { AuthCallback } from "./screens/AuthCallback";
import { Calendar } from "./screens/Calendar";
import { Body } from "./screens/Body";
import { Demo } from "./screens/Demo";
import { EditBudgets } from "./screens/EditBudgets";
import { EditRoutine } from "./screens/EditRoutine";
import { ErrorPage } from "./screens/ErrorPage";
import { History } from "./screens/History";
import { Expenses } from "./screens/Expenses";
import { Home } from "./screens/Home";
import { Login } from "./screens/Login";
import { Manifesto } from "./screens/Manifesto";
import { Money } from "./screens/Money";
import { NotInvited } from "./screens/NotInvited";
import { Onboarding } from "./screens/Onboarding";
import { Goodnight } from "./screens/Goodnight";
import { SitOnIt } from "./screens/SitOnIt";
import { Welcome } from "./screens/Welcome";
import { Year } from "./screens/Year";
import "./styles/global.css";
import "./styles/life.css";

const router = createBrowserRouter([
  {
    errorElement: <ErrorPage />,
    children: [
      { path: "/login", element: <Login /> },
      { path: "/demo", element: <Demo /> },
      { path: "/not-invited", element: <NotInvited /> },
      { path: "/auth", element: <AuthCallback /> },
      {
        element: <RequireAuth />,
        children: [
          { path: "/welcome", element: <Welcome /> },
          { path: "/onboarding", element: <Onboarding /> },
          { path: "/goodnight", element: <Goodnight /> },
          { path: "/sit/:id", element: <SitOnIt /> },
          {
            element: <Layout />,
            children: [
              { path: "/", element: <Home /> },
              { path: "/money", element: <Money /> },
              { path: "/money/expenses", element: <Expenses /> },
              { path: "/money/budgets", element: <EditBudgets /> },
              { path: "/money/history", element: <History /> },
              { path: "/account", element: <Account /> },
              { path: "/alerts", element: <Alerts /> },
              { path: "/calendar", element: <Calendar /> },
              { path: "/body", element: <Body /> },
              { path: "/body/routine", element: <EditRoutine /> },
              { path: "/manifesto", element: <Manifesto /> },
              { path: "/year", element: <Year /> },
            ],
          },
        ],
      },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  </StrictMode>,
);

// A new deploy activates its service worker and reloads the page, so the phone never
// sits on an old version. Home Screen apps rarely do a full launch, so also check for
// an update every time the app comes back to the foreground.
registerSW({
  immediate: true,
  onRegisteredSW(_url, registration) {
    if (!registration) return;
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") void registration.update();
    });
  },
});
