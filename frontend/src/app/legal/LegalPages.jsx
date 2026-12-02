import { Link } from "react-router";
import { AlertTriangle, ArrowLeft } from "lucide-react";
import { Logo } from "../components/Logo";
import { COMPANY, detail, missingCompanyDetails } from "./company";

/* Draft legal pages, written to match what the app actually does with data.
   Business details come from ./company.js. Have these reviewed by a lawyer before going live. */

const C = COMPANY;
const legalName = () => detail(C.legalName, "Registered business name");
const supportEmail = () => detail(C.supportEmail, "Support email");
const grievance = () => `${detail(C.grievanceOfficer.name, "Grievance Officer name")}, ${detail(C.grievanceOfficer.email, "Grievance Officer email")}`;

export const LEGAL_LINKS = [
  ["Privacy Policy", "/privacy"],
  ["Terms of Service", "/terms"],
  ["Refunds & Cancellations", "/refunds"],
  ["Contact us", "/contact"],
  ["Delete your account", "/delete-account"],
];

function LegalLayout({ title, intro, children }) {
  const missing = missingCompanyDetails();
  return (
    <div className="min-h-dvh bg-page text-fg flex flex-col">
      <header className="border-b border-line bg-surface">
        <div className="max-w-3xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <Link to="/" aria-label="LendEase home"><Logo size="sm" /></Link>
          <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg">
            <ArrowLeft className="w-4 h-4" aria-hidden /> Home
          </Link>
        </div>
      </header>
      <main className="flex-1 max-w-3xl w-full mx-auto px-4 sm:px-6 py-10 sm:py-14">
        {missing.length > 0 && (
          <div className="mb-8 flex gap-3 rounded-2xl border border-warning/40 bg-warning-soft px-4 py-3 text-sm text-fg" role="note">
            <AlertTriangle className="w-4 h-4 mt-0.5 text-warning shrink-0" aria-hidden />
            <span>
              <strong>Draft.</strong> Business details still to be added in <span className="font-mono">src/app/legal/company.js</span>:
              {" "}{missing.join(", ")}. Review this page with a legal advisor before going live.
            </span>
          </div>
        )}
        <h1 className="text-[30px] sm:text-4xl font-extrabold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-muted">Last updated: {C.lastUpdated}</p>
        {intro && <p className="mt-5 text-[15px] leading-relaxed text-muted">{intro}</p>}
        <div className="mt-8 space-y-8 text-[15px] leading-relaxed text-muted [&_h2]:text-lg [&_h2]:font-bold [&_h2]:text-fg [&_h2]:mb-2 [&_ul]:list-disc [&_ul]:pl-5 [&_ul]:space-y-1.5 [&_strong]:text-fg [&_a]:text-accent [&_a]:font-semibold [&_a:hover]:underline">
          {children}
        </div>
      </main>
      <footer className="border-t border-line bg-surface">
        <nav aria-label="Legal" className="max-w-3xl mx-auto px-4 sm:px-6 py-6 flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {LEGAL_LINKS.map(([label, to]) => <Link key={to} to={to} className="text-muted hover:text-fg">{label}</Link>)}
        </nav>
      </footer>
    </div>
  );
}

const Section = ({ title, children }) => <section><h2>{title}</h2>{children}</section>;

export function PrivacyPage() {
  return (
    <LegalLayout title="Privacy Policy"
      intro={`This policy explains what personal data ${legalName()} ("${C.brand}", "we") collects when you use the ${C.brand} website and app, why, who we share it with, and the rights you have under India's Digital Personal Data Protection Act, 2023 and the Information Technology Act, 2000.`}>
      <Section title="1. Data we collect">
        <ul>
          <li><strong>Account details:</strong> your name, mobile number and email address.</li>
          <li><strong>Security data:</strong> your password and 4-digit MPIN, stored only as salted one-way hashes (we cannot read them); if you enable fingerprint or face unlock, a public key from your device — your biometric data never leaves your device.</li>
          <li><strong>Linked cards:</strong> the bank and the last 4 digits of each credit card you link. We never ask for or store your full card number, CVV or expiry date.</li>
          <li><strong>Loans:</strong> loan account numbers and customer IDs you link, stored encrypted, and the loan figures your lender shares with us.</li>
          <li><strong>Payments:</strong> amount, fee, status, receipt number, the card used (last 4 digits) and the payment reference from our payment gateway.</li>
          <li><strong>Scan & pay history:</strong> UPI IDs and amounts from QR codes you scan in the app.</li>
          <li><strong>Device and security logs:</strong> IP address, browser/device type, sign-in times and a record of security-relevant actions (for example sign-ins and payments).</li>
        </ul>
      </Section>
      <Section title="2. Why we use it">
        <ul>
          <li>To create and secure your account, verify your email and mobile number, and keep you signed in.</li>
          <li>To link your cards and loans and to process the payments you ask us to make.</li>
          <li>To send you codes, payment receipts and the alerts you choose in Settings.</li>
          <li>To prevent fraud and misuse, and to meet our legal, tax and regulatory obligations.</li>
        </ul>
        <p className="mt-2">We do not sell your personal data and we do not use it for advertising.</p>
      </Section>
      <Section title="3. Who we share it with">
        <ul>
          <li><strong>Cashfree Payments</strong>, our payment gateway, to process your card payments. Card details are entered on Cashfree's secure page, not in {C.brand}.</li>
          <li><strong>Your lender</strong>, to confirm that a loan belongs to you and to credit your payments.</li>
          <li><strong>Service providers</strong> that send our emails and SMS and host our servers, only for those purposes and under confidentiality obligations.</li>
          <li><strong>Authorities</strong>, when the law requires it.</li>
        </ul>
      </Section>
      <Section title="4. How we protect it">
        <p>All traffic is encrypted with HTTPS. Passwords and MPINs are hashed, loan numbers are encrypted, sessions expire and the app locks itself when idle. Access to customer data by our staff is limited by role and recorded.</p>
      </Section>
      <Section title="5. How long we keep it">
        <p>We keep your account data while your account is open. When you delete your account we erase your name, email, mobile number, password, MPIN, biometric keys, linked cards and scan history. Records of payments are kept, without your contact details, for as long as the law requires (for example under tax and anti-money-laundering rules), and security logs for a limited period.</p>
      </Section>
      <Section title="6. Your rights">
        <ul>
          <li>Access and correct your data (Settings → Profile, or contact us).</li>
          <li>Erase your data by deleting your account — see <Link to="/delete-account">Delete your account</Link>.</li>
          <li>Withdraw consent, nominate a person to exercise your rights, and raise a grievance with us or, after that, with the Data Protection Board of India.</li>
        </ul>
      </Section>
      <Section title="7. Cookies and local storage">
        <p>We use one essential, secure cookie to keep you signed in, and your browser's local storage to remember your light/dark theme. We do not use advertising or tracking cookies.</p>
      </Section>
      <Section title="8. Children">
        <p>{C.brand} is for adults aged 18 and over. We do not knowingly collect data from children.</p>
      </Section>
      <Section title="9. Contact and Grievance Officer">
        <p>Questions or complaints: {supportEmail()}. Grievance Officer: {grievance()}. We acknowledge grievances within 48 hours and aim to resolve them within 30 days. We will update this page when the policy changes.</p>
      </Section>
    </LegalLayout>
  );
}

export function TermsPage() {
  return (
    <LegalLayout title="Terms of Service"
      intro={`These terms govern your use of ${C.brand}, provided by ${legalName()}. By creating an account you agree to them.`}>
      <Section title="1. The service">
        <p>{C.brand} lets you link your credit cards and loans, see what you owe, and pay loan EMIs with a linked credit card. {C.brand} is not a bank or a lender: your loan remains with your lender and your card with your bank. Card payments are processed by Cashfree Payments.</p>
      </Section>
      <Section title="2. Eligibility and your account">
        <ul>
          <li>You must be at least 18 and resident in India, and give accurate details.</li>
          <li>Keep your password and MPIN secret. You are responsible for activity on your account; tell us at once if you suspect misuse.</li>
          <li>Linking a card is verified with an OTP to your registered mobile number; this confirms you control that number, not that your bank has approved the link.</li>
        </ul>
      </Section>
      <Section title="3. Payments">
        <ul>
          <li>The amount, any convenience fee and the total are shown before you pay. A payment is complete only once our payment gateway confirms it.</li>
          <li>Your lender is credited after the payment is confirmed; the time this takes depends on the lender. Until your lender updates its records, the app shows payments made here separately.</li>
          <li>Your card issuer's terms, interest and charges apply to card payments.</li>
          <li>Refunds and cancellations are covered by our <Link to="/refunds">Refunds & Cancellations policy</Link>.</li>
        </ul>
      </Section>
      <Section title="4. Acceptable use">
        <p>Do not misuse the service: no fraud, no payments for loans that are not yours, no attempts to break, overload or reverse-engineer the service, and no use that breaks the law. We may suspend accounts that do.</p>
      </Section>
      <Section title="5. Availability and liability">
        <p>We work to keep {C.brand} available and accurate but cannot guarantee uninterrupted service or the accuracy of figures supplied by lenders. To the extent the law allows, we are not liable for indirect losses, and our total liability for a payment is limited to the amount of that payment.</p>
      </Section>
      <Section title="6. Closing your account">
        <p>You can delete your account at any time (Settings → Account → Delete my account). We may suspend or close accounts that breach these terms, with notice where the law requires.</p>
      </Section>
      <Section title="7. Changes and governing law">
        <p>We will notify you of material changes to these terms. These terms are governed by the laws of India; courts at {detail(C.jurisdiction, "City")} have jurisdiction.</p>
      </Section>
      <Section title="8. Contact">
        <p>{supportEmail()} · {detail(C.supportPhone, "Support phone")} · {detail(C.address, "Registered address")}</p>
      </Section>
    </LegalLayout>
  );
}

export function RefundsPage() {
  return (
    <LegalLayout title="Refunds & Cancellations"
      intro={`How cancellations and refunds work for EMI and loan payments made through ${C.brand}.`}>
      <Section title="1. Cancelling a payment">
        <p>You can cancel a payment any time before you complete it — simply close the payment window. No money is taken for a payment that was not completed.</p>
      </Section>
      <Section title="2. Failed payments">
        <p>If money left your account but the payment failed, the amount is reversed automatically to the same card by your bank and our payment gateway, usually within 5–7 working days. The payment shows as "Failed" in your History.</p>
      </Section>
      <Section title="3. Successful payments">
        <p>A successful EMI or loan payment is passed on to your lender and generally cannot be reversed by {C.brand}. If you paid more than you owed, or paid the wrong loan, contact us with the receipt number; where the lender agrees, we will arrange a refund or adjustment.</p>
      </Section>
      <Section title="4. Duplicate payments and fees">
        <p>If the same amount was charged twice for one payment, the duplicate is refunded in full. A convenience fee, where charged, is refunded only when the payment itself failed or is refunded.</p>
      </Section>
      <Section title="5. How to request a refund">
        <p>Email {supportEmail()} within 30 days of the payment with the receipt number shown in the app (History → payment). We reply within 2 working days; approved refunds go back to the original card within 5–7 working days.</p>
      </Section>
    </LegalLayout>
  );
}

export function ContactPage() {
  return (
    <LegalLayout title="Contact us" intro="We're here to help with your account, cards, loans and payments.">
      <Section title="Customer support">
        <ul>
          <li>Email: {C.supportEmail ? <a href={`mailto:${C.supportEmail}`}>{C.supportEmail}</a> : supportEmail()}</li>
          <li>Phone: {C.supportPhone ? <a href={`tel:${C.supportPhone.replace(/\s/g, "")}`}>{C.supportPhone}</a> : detail("", "Support phone")}</li>
          <li>Hours: {C.supportHours}</li>
        </ul>
        <p className="mt-2">For a payment, include the receipt number from the app. We will never ask for your password, MPIN, OTP, full card number or CVV.</p>
      </Section>
      <Section title="Grievance Officer">
        <p>{grievance()}. We acknowledge grievances within 48 hours and aim to resolve them within 30 days.</p>
      </Section>
      <Section title="Registered office">
        <p>{legalName()}<br />{detail(C.address, "Registered address")}</p>
      </Section>
    </LegalLayout>
  );
}

export function DeleteAccountInfoPage() {
  return (
    <LegalLayout title="Delete your account"
      intro={`How to delete your ${C.brand} account and what happens to your data.`}>
      <Section title="Delete it in the app">
        <ul>
          <li>Sign in to {C.brand} (<Link to="/welcome?mode=signin">sign in here</Link>).</li>
          <li>Open <strong>Settings → Account</strong> and choose <strong>Delete my account</strong>.</li>
          <li>Enter your password and type <strong>DELETE</strong> to confirm. Your account is closed immediately.</li>
        </ul>
        <p className="mt-2">Can't sign in? <Link to="/forgot-password">Reset your password</Link> first, or email {supportEmail()} from your registered email address and we will delete the account for you within 7 days.</p>
      </Section>
      <Section title="What is deleted">
        <p>Your name, email address, mobile number, password, MPIN, biometric keys, linked cards, loan links and scan history.</p>
      </Section>
      <Section title="What is kept">
        <p>Records of payments you made (amount, date, receipt number and the last 4 digits of the card), without your contact details, for as long as the law requires (for example under tax and anti-money-laundering rules), and security logs for a limited period. A payment that is still being processed must finish before the account can be deleted.</p>
      </Section>
    </LegalLayout>
  );
}
