import { createBrowserRouter, Navigate, Outlet } from "react-router";
import { StaffAuthProvider } from "./staff/StaffAuth";
import { useAuth } from "./context/AuthContext";
import { RouteError } from "./components/ErrorBoundary";
import { LandingPage } from "./pages/LandingPage";
import { LogoLoader } from "./components/Logo";

/** Code-splitting: each area is downloaded only when it is first opened, so visitors to the
 *  landing page do not download the dashboard or the staff portals. */
const page = (load, name) => () => load().then((m) => ({ Component: m[name] }));
const app = (name, file) => page(() => import(`./pages/app/${file}.jsx`), name);

/** Shown while a page's code downloads on first load (react-router's hydrate fallback). */
function PageLoader() {
  return (
    <div className="min-h-dvh flex items-center justify-center bg-page" role="status" aria-label="Loading">
      <LogoLoader />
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

/** A staff portal (Admin or Support): its own session, sign-in page and signed-in area. */
function staffPortal(portal, layout, children) {
  return {
    path: `/${portal}`,
    element: <StaffAuthProvider portal={portal}><Outlet /></StaffAuthProvider>,
    errorElement: <RouteError />,
    ...loading,
    children: [
      { path: "login", lazy: page(() => import("./staff/StaffLoginPage"), "StaffLoginPage") },
      { lazy: layout, children },
      { path: "*", element: <Navigate to={`/${portal}`} replace /> },
    ],
  };
}

/** Admin console: one page per module (Overview, Customers, Payments, Support desk, Audit, Settings). */
const admin = (file, name) => page(() => import(`./staff/admin/${file}.jsx`), name);

/** Support desk pages, shared by both portals (the API and permissions follow the signed-in portal). */
const desk = (file, name) => page(() => import(`./staff/desk/${file}.jsx`), name);
const deskRoutes = ({ home, customers, payments, activity }) => [
  home ? { path: home, lazy: desk("DeskDashboard", "DeskDashboard") } : { index: true, lazy: desk("DeskDashboard", "DeskDashboard") },
  { path: "tickets/:ticketId?", lazy: desk("DeskTickets", "DeskTickets") },          // one route: filters survive opening a ticket
  { path: "escalations", lazy: desk("DeskLists", "DeskEscalations") },
  { path: `${customers}/:userId?`, lazy: desk("DeskCustomers", "DeskCustomers") },
  { path: payments, lazy: desk("DeskPayments", "DeskPayments") },
  { path: "notifications", lazy: desk("DeskLists", "DeskNotifications") },
  { path: activity, lazy: desk("DeskLists", "DeskActivity") },
  { path: "sla", lazy: desk("DeskAdmin", "DeskSla") },
];

export const router = createBrowserRouter([
  staffPortal("admin", admin("AdminLayout", "AdminLayout"), [
    { index: true, lazy: admin("AdminOverview", "AdminOverview") },
    { path: "customers", lazy: admin("AdminCustomers", "AdminCustomers") },
    { path: "customers/:userId", lazy: admin("AdminCustomers", "AdminCustomer") },
    { path: "payments", lazy: admin("AdminPayments", "AdminPayments") },
    { path: "payments/:kind/:txnId", lazy: admin("AdminPayments", "AdminPayment") },
    ...deskRoutes({ home: "desk", customers: "assist", payments: "issues", activity: "desk-activity" }),
    { path: "team", lazy: desk("DeskAdmin", "DeskTeam") },
    { path: "revenue", lazy: admin("AdminRevenue", "AdminRevenue") },
    { path: "fees", lazy: admin("AdminFees", "AdminFees") },
    { path: "operations", lazy: admin("AdminOperations", "AdminOperations") },
    { path: "growth", lazy: admin("AdminGrowth", "AdminGrowth") },
    { path: "notices", lazy: admin("AdminGrowth", "AdminNotices") },
    { path: "catalogue", lazy: admin("AdminCatalogue", "AdminCatalogue") },
    { path: "integrations", lazy: admin("AdminCatalogue", "AdminIntegrations") },
    { path: "audit", lazy: admin("AdminAudit", "AdminAudit") },
    { path: "settings", lazy: admin("AdminSettings", "AdminSettings") },
  ]),
  staffPortal("support", admin("AdminLayout", "SupportLayout"), [
    ...deskRoutes({ home: null, customers: "customers", payments: "payments", activity: "activity" }),
  ]),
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
      { path: "cards", lazy: app("CardsPage", "CardsPage") },
      { path: "cards/pay", lazy: app("PayCardBillsPage", "PayCardBills") },
      { path: "cards/:cardId", lazy: app("CardInsightsPage", "CardInsightsPage") },       // one card: details and insights
      { path: "autopay", lazy: app("AutopayPage", "AutopayPage") },
      { path: "loans", lazy: app("LoansPage", "LoansPage") },
      { path: "tracked/:trackedId", lazy: app("TrackedLoanPage", "TrackedLoans") },
      { path: "rewards", lazy: app("RewardsPage", "RewardsPage") },
      { path: "insights", lazy: app("InsightsPage", "InsightsPage") },
      { path: "notifications", lazy: app("NotificationsPage", "NotificationsPage") },
      { path: "scanner", lazy: app("ScannerPage", "ScannerPage") },                       // heavy QR decoder
      { path: "bill-pay", lazy: app("BillPayPage", "BillPay") },                       // Bills & Payments
      { path: "bill-pay/return", lazy: app("BillReturnPage", "BillPay") },             // Cashfree return_url (bills)
      { path: "bill-pay/payments/:paymentId", lazy: app("BillPaymentPage", "BillPay") },
      { path: "self-transfer", lazy: app("SelfTransferPage", "SelfTransfer") },         // Home → Transfer to self (same service)
      { path: "bill-pay/other", lazy: app("OtherBillsPage", "OtherBills") },              // Other Bills → Pay / Transfer
      { path: "bill-pay/bank-accounts", lazy: app("BankAccountsPage", "OtherBills") },     // saved own bank accounts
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
