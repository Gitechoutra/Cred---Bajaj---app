/**
 * Business details shown on the legal pages (Privacy, Terms, Refunds, Contact, Delete account).
 * FILL THESE IN before going live — while any are empty the pages show a visible "draft" notice.
 * Have the legal pages reviewed by a lawyer.
 */
export const COMPANY = {
  brand: "LendEase",
  legalName: "",              // registered business name, e.g. "LendEase Technologies Private Limited"
  address: "",                // registered office address
  supportEmail: "",           // e.g. "support@yourdomain.com"
  supportPhone: "",           // e.g. "+91 98765 43210"
  supportHours: "Monday to Saturday, 10:00–18:00 IST",
  grievanceOfficer: {         // required under the IT Rules 2021 and the DPDP Act 2023
    name: "",
    email: "",
  },
  jurisdiction: "",           // city whose courts have jurisdiction, e.g. "Hyderabad"
  lastUpdated: "2 December 2026",
};

const REQUIRED = [
  ["legalName", COMPANY.legalName], ["address", COMPANY.address], ["supportEmail", COMPANY.supportEmail],
  ["supportPhone", COMPANY.supportPhone], ["grievanceOfficer.name", COMPANY.grievanceOfficer.name],
  ["grievanceOfficer.email", COMPANY.grievanceOfficer.email], ["jurisdiction", COMPANY.jurisdiction],
];

/** Names of the details still missing (empty = ready). */
export const missingCompanyDetails = () => REQUIRED.filter(([, v]) => !String(v || "").trim()).map(([k]) => k);

/** A detail, or a visible placeholder while it is missing. */
export const detail = (value, label) => (String(value || "").trim() ? value : `[${label} — to be added]`);
