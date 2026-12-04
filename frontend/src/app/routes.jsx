import { createBrowserRouter, Navigate, Outlet } from "react-router";
import { StaffAuthProvider } from "./staff/StaffAuth";
import { useAuth } from "./context/AuthContext";
import { RouteError } from "./components/ErrorBoundary";
import { LandingPage } from "./pages/LandingPage";
import { LogoMark } from "./components/Logo";

/** Code-splitting: each area is downloaded only when it is first opened, so visitors to the
 *  landing page do not download the dashboard or the staff portals. */
const page = (load, name) => () => load().then((m) => ({ Component: m[name] }));
const app = (name, file) => page(() => import(`./pages/app/${file}.jsx`), name);

/** Shown while a page's code downloads on first load (react-router's hydrate fallback). */
function PageLoader() {
  return (
    <div className="min-h-dvh flex items-center justify-center bg-page" role="status" aria-label="Loading">
      <LogoMark className="w-12 h-12 animate-pulse" />
    </div>
  );
}
const loading = { hydrateFallbackElement: <PageLoader /> };

/** "/" is the landing page for visitors; signed-in users go to where the server says they are
 *  in the journey. */
function Home() {
  const { status, user } = useAuth();
  if (status === "signed_out") return <LandingPage />;
  if (!user) return null;                         // locked — AppLock overlays
  const ob = user.onboarding;
  return <Navigate to={ob.complete ? "/dashboard" : `/onboarding/${ob.next_step}`} replace />;
}

/** A staff portal (Admin or Support): its own session, sign-in page and dashboard. */
function staffPortal(portal, dashboard) {
  return {
    path: `/${portal}`,
    element: <StaffAuthProvider portal={portal}><Outlet /></StaffAuthProvider>,
    errorElement: <RouteError />,
    ...loading,
    children: [
      { path: "login", lazy: page(() => import("./staff/StaffLoginPage"), "StaffLoginPage") },
      {
        lazy: page(() => import("./staff/StaffShared"), "StaffLayout"),
        children: [{ index: true, lazy: dashboard }],
      },
      { path: "*", element: <Navigate to={`/${portal}`} replace /> },
    ],
  };
}

export const router = createBrowserRouter([
  staffPortal("admin", page(() => import("./staff/AdminDashboard"), "AdminDashboard")),
  staffPortal("support", page(() => import("./staff/SupportDashboard"), "SupportDashboard")),
  { path: "/", Component: Home, errorElement: <RouteError /> },
  { path: "/welcome", lazy: page(() => import("./pages/AuthPage"), "AuthPage"), errorElement: <RouteError />, ...loading },
  { path: "/forgot-password", lazy: page(() => import("./pages/ForgotPasswordPage"), "ForgotPasswordPage"), errorElement: <RouteError />, ...loading },
  // Public legal pages (required by Cashfree, Google Play and the DPDP Act)
  ...[["/privacy", "PrivacyPage"], ["/terms", "TermsPage"], ["/refunds", "RefundsPage"], ["/contact", "ContactPage"],
    ["/delete-account", "DeleteAccountInfoPage"]].map(([path, name]) => (
    { path, lazy: page(() => import("./legal/LegalPages"), name), errorElement: <RouteError />, ...loading })),
  { path: "/onboarding", element: <Navigate to="/" replace /> },
  { path: "/onboarding/:step", lazy: page(() => import("./pages/onboarding/OnboardingPage"), "OnboardingPage"), errorElement: <RouteError />, ...loading },
  {
    path: "/dashboard",
    lazy: app("AppShell", "AppShell"),
    errorElement: <RouteError />,
    ...loading,
    children: [
      { index: true, lazy: app("HomePage", "HomePage") },
      { path: "search", lazy: app("SearchPage", "SearchPage") },
      { path: "payments", element: <Navigate to="/dashboard" replace /> },
      { path: "payment-return", lazy: app("PaymentReturnPage", "PaymentReturnPage") },   // Cashfree return_url
      { path: "cards", lazy: app("CardsPage", "CardsPage") },
      { path: "scanner", lazy: app("ScannerPage", "ScannerPage") },                       // heavy QR decoder
      { path: "bills", lazy: app("BillsPage", "BillsPage") },
      { path: "emis", lazy: app("EmisPage", "EmisPage") },
      { path: "emis/:loanId", lazy: app("EmiDetailPage", "EmisPage") },
      { path: "loans", lazy: app("LoansPage", "LoansPage") },
      { path: "loans/:loanId", lazy: app("LoanDetailPage", "LoansPage") },
      { path: "tracked/:trackedId", lazy: app("TrackedLoanPage", "TrackedLoans") },   // self-tracked loans / EMIs
      { path: "bill-pay", lazy: app("BillPayPage", "BillPay") },                       // Bills & Payments
      { path: "bill-pay/return", lazy: app("BillReturnPage", "BillPay") },             // Cashfree return_url (bills)
      { path: "bill-pay/payments/:paymentId", lazy: app("BillPaymentPage", "BillPay") },
      { path: "self-transfer", lazy: app("SelfTransferPage", "SelfTransfer") },         // Home → Transfer to self (same service)
      { path: "bill-pay/other", lazy: app("OtherBillsPage", "OtherBills") },              // Other Bills → Pay / Transfer
      { path: "bill-pay/transfers/return", lazy: app("TransferReturnPage", "OtherBills") },
      { path: "bill-pay/transfers/:transferId", lazy: app("TransferReceiptPage", "OtherBills") },
      { path: "bill-pay/:category", lazy: app("BillCategoryPage", "BillForm") },
      { path: "help", lazy: app("HelpPage", "HelpPage") },                              // Help & support
      { path: "help/:ticketId", lazy: app("TicketPage", "HelpPage") },
      { path: "history", lazy: app("HistoryPage", "HistoryPage") },
      { path: "settings", lazy: app("SettingsPage", "SettingsPage") },
      { path: "profile", element: <Navigate to="/dashboard/settings" replace /> },
      { path: "*", element: <Navigate to="/dashboard" replace /> },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
