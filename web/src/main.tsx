import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { AlertsProvider } from "./app/alerts";
import { AuthProvider } from "./app/auth";
import { makeQueryClient } from "./app/query";
import { router } from "./app/router";
import { ToastProvider } from "./design/components";
import "./design/global.css";

function App() {
  const [qc] = useState(makeQueryClient);
  const [r] = useState(router);
  return (
    <QueryClientProvider client={qc}>
      <ToastProvider>
        <AuthProvider>
          <AlertsProvider>
            <RouterProvider router={r} />
          </AlertsProvider>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
