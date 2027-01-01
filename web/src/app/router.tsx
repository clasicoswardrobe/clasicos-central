import type { ReactNode } from "react";
import { createBrowserRouter, Navigate, Outlet, useLocation, useRouteError, type RouteObject } from "react-router";
import { ApiError } from "../api/client";
import { t } from "../i18n";
import { useAuth } from "./auth";
import { Layout, MoreScreen, PageSkeleton } from "./Layout";
import { ErrorPanel, Forbidden, NotFound } from "./states";
import { reportError } from "./telemetry";

/** Each screen is its own chunk, loaded when first opened (Phase 2, 11: initial JS under 250 KB). */
type Mod = { default: () => ReactNode };
const screen = (load: () => Promise<Mod>) => async () => {
  const m = await load();
  return { Component: m.default };
};

function RequireAuth() {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <PageSkeleton />;
  if (!user) {
    const next = loc.pathname + loc.search;
    return <Navigate to={`/sign-in${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`} replace />;
  }
  if (user.must_change_password && loc.pathname !== "/profile/password") return <Navigate to="/profile/password" replace />;
  return <Layout />;
}

/** Owner-only screens are not in the staff navigation, and the route says so if opened directly. */
function OwnerOnly() {
  const { isOwner } = useAuth();
  return isOwner ? <Outlet /> : <Forbidden />;
}

function RouteError() {
  const err = useRouteError();
  const loc = useLocation();
  const code = err instanceof ApiError ? err.code : "render_error";
  reportError(loc.pathname, code);
  if (err instanceof Error && /dynamically imported module|Importing a module script failed/i.test(err.message)) {
    // A new version was deployed and an old chunk is gone: reloading fetches the new app.
    return <ErrorPanel error={new ApiError("server", t("update.chunk_missing"), 0)} retry={() => window.location.reload()} />;
  }
  return <ErrorPanel error={err} retry={() => window.location.reload()} />;
}

const owner: RouteObject[] = [
  { path: "alerts", lazy: screen(() => import("../screens/alerts/AlertsScreen")) },
  { path: "settings/categories", lazy: screen(() => import("../screens/settings/CategoriesScreen")) },
  { path: "settings/locations", lazy: screen(() => import("../screens/settings/LocationsScreen")) },
  { path: "settings/users", lazy: screen(() => import("../screens/settings/UsersScreen")) },
  { path: "settings/product-page", lazy: screen(() => import("../screens/settings/ShopTextsScreen")) },
  { path: "settings/expense-categories", lazy: screen(() => import("../screens/settings/ExpenseCategoriesScreen")) },
  { path: "settings/device", lazy: screen(() => import("../screens/settings/DeviceScreen")) },
  { path: "catalogue/import", lazy: screen(() => import("../screens/catalogue/ImportScreen")) },
  { path: "catalogue/products/new", lazy: screen(() => import("../screens/catalogue/ProductFormScreen")) },
  { path: "purchases/new", lazy: screen(() => import("../screens/purchases/PurchaseNewScreen")) },
  { path: "expenses", lazy: screen(() => import("../screens/expenses/ExpenseListScreen")) },
  { path: "expenses/new", lazy: screen(() => import("../screens/expenses/ExpenseFormScreen")) },
  { path: "expenses/:id", lazy: screen(() => import("../screens/expenses/ExpenseFormScreen")) },
  // Phase 1b, screens batch 1
  { path: "catalogue/gst-rates", lazy: screen(() => import("../screens/catalogue/GstRatesScreen")) },
  { path: "sales-ledger", lazy: screen(() => import("../screens/ledger/SalesLedgerScreen")) },
  { path: "sales-ledger/:id", lazy: screen(() => import("../screens/ledger/LedgerRowScreen")) },
  { path: "shopify-imports", lazy: screen(() => import("../screens/ledger/ShopifyImportScreen")) },
  { path: "shopify-imports/:id", lazy: screen(() => import("../screens/ledger/ImportDetailScreen")) },
  { path: "held-items", lazy: screen(() => import("../screens/ledger/HeldItemsScreen")) },
  { path: "refund-reminders", lazy: screen(() => import("../screens/ledger/RefundRemindersScreen")) },
  // Product costs (docs/phase-1b-screens-product-costs-design.md)
  { path: "product-costs", lazy: screen(() => import("../screens/costs/ProductCostsScreen")) },
  { path: "product-costs/:id", lazy: screen(() => import("../screens/costs/ProductCostScreen")) },
  // GST filings (docs/gst-filings-design.md)
  { path: "gst-filings", lazy: screen(() => import("../screens/gst/GstFilingsScreen")) },
  { path: "gst-filings/:period", lazy: screen(() => import("../screens/gst/GstFilingScreen")) },
];

export const routes: RouteObject[] = [
  { path: "/sign-in", lazy: screen(() => import("../screens/auth/SignInScreen")), errorElement: <RouteError /> },
  {
    path: "/",
    element: <RequireAuth />,
    errorElement: <RouteError />,
    children: [
      {
        errorElement: <RouteError />,
        children: [
          { index: true, lazy: screen(() => import("../screens/home/HomeScreen")) },
          { path: "invoices", lazy: screen(() => import("../screens/invoices/InvoiceListScreen")) },
          { path: "invoices/new", lazy: screen(() => import("../screens/invoices/InvoiceNewScreen")) },
          { path: "invoices/:id", lazy: screen(() => import("../screens/invoices/InvoiceDetailScreen")) },
          { path: "customers", lazy: screen(() => import("../screens/customers/CustomerListScreen")) },
          { path: "customers/new", lazy: screen(() => import("../screens/customers/CustomerFormScreen")) },
          { path: "customers/:id", lazy: screen(() => import("../screens/customers/CustomerDetailScreen")) },
          { path: "catalogue", lazy: screen(() => import("../screens/catalogue/ProductListScreen")) },
          { path: "catalogue/products/:id", lazy: screen(() => import("../screens/catalogue/ProductDetailScreen")) },
          { path: "catalogue/variants/:id", lazy: screen(() => import("../screens/catalogue/VariantDetailScreen")) },
          { path: "purchases", lazy: screen(() => import("../screens/purchases/PurchaseListScreen")) },
          { path: "purchases/:id", lazy: screen(() => import("../screens/purchases/PurchaseDetailScreen")) },
          { path: "suppliers", lazy: screen(() => import("../screens/purchases/SuppliersScreen")) },
          { path: "stock", lazy: screen(() => import("../screens/stock/StockScreen")) },
          { path: "stock/movements", lazy: screen(() => import("../screens/stock/MovementsScreen")) },
          { path: "write-offs", lazy: screen(() => import("../screens/writeoffs/WriteOffListScreen")) },
          { path: "write-offs/:id", lazy: screen(() => import("../screens/writeoffs/WriteOffDetailScreen")) },
          { path: "counts", lazy: screen(() => import("../screens/counts/CountListScreen")) },
          { path: "counts/:id", lazy: screen(() => import("../screens/counts/CountEntryScreen")) },
          { path: "profile", lazy: screen(() => import("../screens/profile/ProfileScreen")) },
          { path: "profile/password", lazy: screen(() => import("../screens/profile/PasswordScreen")) },
          { path: "me/today", lazy: screen(() => import("../screens/profile/MyDayScreen")) },
          { path: "more", element: <MoreScreen /> },
          { element: <OwnerOnly />, children: owner },
          { path: "*", element: <NotFound /> },
        ],
      },
    ],
  },
];

export const router = () => createBrowserRouter(routes);
