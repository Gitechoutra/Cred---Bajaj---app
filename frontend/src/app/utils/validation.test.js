import { describe, expect, it } from "vitest";
import {
  validateEmail, validateIdentifier, validateLoginOtp, validateMobile, validateMpin, validatePassword,
  validatePaymentAmount,
} from "./validation";

describe("validation mirrors the server rules", () => {
  it("mobile", () => {
    expect(validateMobile("9876543210")).toBe("");
    expect(validateMobile("+91 98765 43210")).toBe("");
    expect(validateMobile("5876543210")).not.toBe("");
  });

  it("mpin: exactly 4 digits, not trivial", () => {
    expect(validateMpin("4826")).toBe("");
    expect(validateMpin("1111")).not.toBe("");
    expect(validateMpin("1234")).not.toBe("");
    expect(validateMpin("48261")).not.toBe("");
  });

  it("email", () => {
    expect(validateEmail("a@b.co")).toBe("");
    expect(validateEmail("nope")).not.toBe("");
  });

  it("password: 8–128 characters with a letter and a number", () => {
    expect(validatePassword("secret123")).toBe("");
    expect(validatePassword("short1")).not.toBe("");
    expect(validatePassword("onlyletters")).not.toBe("");
    expect(validatePassword("12345678")).not.toBe("");
    expect(validatePassword("a1".repeat(65))).not.toBe("");
    expect(validatePassword("")).not.toBe("");
  });

  it("sign-up code: exactly 6 digits", () => {
    expect(validateLoginOtp("048213")).toBe("");
    expect(validateLoginOtp("04821")).not.toBe("");
    expect(validateLoginOtp("0482130")).not.toBe("");
    expect(validateLoginOtp("abcdef")).not.toBe("");
  });

  it("loan identifier uses the provider's pattern", () => {
    expect(validateIdentifier("ln 1234-5678", "LN\\d{8}", "Loan account number")).toBe("");
    expect(validateIdentifier("LN1", "LN\\d{8}", "Loan account number")).not.toBe("");
  });

  it("card identifier: last 4 digits only", () => {
    expect(validateIdentifier("4321", "\\d{4}", "Last 4 digits of your card")).toBe("");
    expect(validateIdentifier("4111111111111111", "\\d{4}", "Last 4 digits of your card")).not.toBe("");
  });

  it("payment amount", () => {
    expect(validatePaymentAmount("100", "500")).toBe("");
    expect(validatePaymentAmount("600", "500")).not.toBe("");
    expect(validatePaymentAmount("1.234", null)).not.toBe("");
    expect(validatePaymentAmount("0.5", null)).not.toBe("");
  });
});
