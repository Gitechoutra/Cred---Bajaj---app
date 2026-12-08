import { describe, expect, it } from "vitest";
import { detailsFrom, dueText, fieldVisible, normalizeField, validateBillAmount, validateField, validateForm } from "./bills";

const RENT = {
  code: "RENT", min_amount: 500, max_amount: 1000000,
  fields: [
    { key: "landlord_name", label: "Landlord's name", type: "name", required: true },
    { key: "payee_type", label: "Pay to", type: "select", required: true, options: [["UPI", "UPI ID"], ["BANK", "Bank account"]] },
    { key: "payee_upi", label: "UPI ID", type: "upi", required_if: ["payee_type", "UPI"] },
    { key: "payee_account", label: "Bank account number", type: "bank_account", required_if: ["payee_type", "BANK"] },
    { key: "payee_ifsc", label: "IFSC", type: "ifsc", required_if: ["payee_type", "BANK"] },
    { key: "landlord_pan", label: "Landlord's PAN", type: "pan", required_over: 50000 },
    { key: "due_day", label: "Rent due on (day of month)", type: "day", required: true },
  ],
};
const ELEC = {
  code: "ELECTRICITY", min_amount: 1, max_amount: 500000,
  fields: [{ key: "state", label: "State", type: "state", required: true }, { key: "biller", label: "Electricity board", type: "biller", required: true },
    { key: "account", label: "Account number", type: "account", required: true }],
};
const MSEDCL = { code: "ELECTRICITY:MSEDCL", account_label: "Consumer number", account_pattern: "\\d{12}", account_hint: "12 digits" };

describe("bill forms", () => {
  it("normalises input like the server", () => {
    expect(normalizeField("mobile", "+91 98765 43210")).toBe("9876543210");
    expect(normalizeField("vehicle", "mh 12-ab 1234")).toBe("MH12AB1234");
    expect(normalizeField("upi", " RK@OKHDFC ")).toBe("rk@okhdfc");
  });

  it("validates each field type", () => {
    expect(validateField({ key: "m", label: "Mobile number", type: "mobile", required: true }, "12345")).toMatch(/10-digit/);
    expect(validateField({ key: "v", label: "Vehicle", type: "vehicle", required: true }, "KA01MX4321")).toBe("");
    expect(validateField({ key: "v", label: "Vehicle", type: "vehicle", required: true }, "22BH1234AA")).toBe("");
    expect(validateField({ key: "i", label: "IFSC", type: "ifsc", required: true }, "HDFC0001234")).toBe("");
    expect(validateField({ key: "a", label: "Account", type: "account", required: true }, "1234", { biller: MSEDCL })).toMatch(/consumer number.*12 digits/);
    expect(validateField({ key: "a", label: "Account", type: "account", required: true }, "123456789012", { biller: MSEDCL })).toBe("");
  });

  it("E-Challan requires a valid vehicle registration number; the challan number is optional", () => {
    const ECHALLAN = { code: "ECHALLAN", fields: [
      { key: "biller", label: "Traffic authority", type: "biller", required: true },
      { key: "vehicle_number", label: "Vehicle registration number", type: "vehicle", required: true },
      { key: "challan_number", label: "Challan number", type: "ref" },
    ] };
    expect(validateForm(ECHALLAN, { biller: "ECHALLAN:BLRTP" })).toEqual({ vehicle_number: "Enter the vehicle registration number." });
    expect(validateForm(ECHALLAN, { biller: "ECHALLAN:BLRTP", vehicle_number: "BIKE123" })).toHaveProperty("vehicle_number");
    expect(validateForm(ECHALLAN, { biller: "ECHALLAN:BLRTP", vehicle_number: "ka 05 hx 4321" })).toEqual({});
    expect(detailsFrom(ECHALLAN, { biller: "ECHALLAN:BLRTP", vehicle_number: "ka 05 hx 4321", challan_number: "" }))
      .toEqual({ vehicle_number: "KA05HX4321" });
  });

  it("shows payee fields only for the chosen method and requires PAN above ₹50,000", () => {
    const upi = { landlord_name: "R Kumar", payee_type: "UPI", payee_upi: "rk@okhdfc", due_day: "5" };
    expect(fieldVisible(RENT.fields[3], upi)).toBe(false);
    expect(validateForm(RENT, upi, { amount: 20000 })).toEqual({});
    expect(validateForm(RENT, upi, { amount: 60000 })).toHaveProperty("landlord_pan");
    expect(validateForm(RENT, { ...upi, payee_type: "BANK" })).toHaveProperty("payee_account");
    expect(detailsFrom(RENT, { ...upi, payee_account: "123" })).toEqual({ landlord_name: "R Kumar", payee_type: "UPI", payee_upi: "rk@okhdfc", due_day: 5 });
  });

  it("requires the biller", () => {
    expect(validateForm(ELEC, { state: "Maharashtra", account: "123456789012" }, { biller: MSEDCL })).toHaveProperty("biller");
  });

  it("checks amounts against limits and the fetched bill", () => {
    expect(validateBillAmount("", ELEC)).toMatch(/Enter/);
    expect(validateBillAmount("10.555", ELEC)).toMatch(/2 decimals/);
    expect(validateBillAmount("600000", ELEC)).toMatch(/between/);
    expect(validateBillAmount("100", ELEC, { amount: "1450.00", partial_allowed: false })).toMatch(/full amount/);
    expect(validateBillAmount("1450", ELEC, { amount: "1450.00", partial_allowed: false })).toBe("");
    expect(validateBillAmount("500", ELEC, { amount: "25400.00", partial_allowed: true, min_amount: "1270.00" })).toMatch(/at least/);
  });

  it("describes due dates", () => {
    const today = new Date(2026, 11, 3);
    expect(dueText("2026-12-01", today)).toBe("2 days overdue");
    expect(dueText("2026-12-03", today)).toBe("Due today");
    expect(dueText("2026-12-04", today)).toBe("Due in 1 day");
  });
});
