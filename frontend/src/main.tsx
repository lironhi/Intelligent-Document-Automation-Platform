import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode, Suspense, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Spinner } from "./components/ui";
import "./index.css";

// Each page is its own chunk; the chart library only loads with the dashboard.
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const DocumentsPage = lazy(() => import("./pages/DocumentsPage").then((m) => ({ default: m.DocumentsPage })));
const DocumentDetailPage = lazy(() => import("./pages/DocumentDetailPage").then((m) => ({ default: m.DocumentDetailPage })));
const EmailSimulatorPage = lazy(() => import("./pages/EmailSimulatorPage").then((m) => ({ default: m.EmailSimulatorPage })));
const PromptsPage = lazy(() => import("./pages/PromptsPage").then((m) => ({ default: m.PromptsPage })));
const PlaygroundPage = lazy(() => import("./pages/PlaygroundPage").then((m) => ({ default: m.PlaygroundPage })));
const RegressionPage = lazy(() => import("./pages/RegressionPage").then((m) => ({ default: m.RegressionPage })));
const NotFoundPage = lazy(() => import("./pages/NotFoundPage").then((m) => ({ default: m.NotFoundPage })));

function page(Component: ComponentType) {
  return (
    <Suspense fallback={<Spinner />}>
      <Component />
    </Suspense>
  );
}

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: false } },
});

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: page(DashboardPage) },
      { path: "/documents", element: page(DocumentsPage) },
      { path: "/documents/:id", element: page(DocumentDetailPage) },
      { path: "/emails", element: page(EmailSimulatorPage) },
      { path: "/prompts", element: page(PromptsPage) },
      { path: "/playground", element: page(PlaygroundPage) },
      { path: "/regression", element: page(RegressionPage) },
      { path: "*", element: page(NotFoundPage) },
    ],
  },
]);

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
