import { describe, expect, it } from "vitest";
import {
  validateEmail, validateIdentifier, validateLoginOtp, validateMobile, validateMpin, validatePassword,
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

  it("identifier ignores spaces / dashes and uses the provider's pattern", () => {
    expect(validateIdentifier("ab 1234-5678", "AB\\d{8}", "Reference number")).toBe("");
    expect(validateIdentifier("AB1", "AB\\d{8}", "Reference number")).not.toBe("");
  });

  it("card identifier: last 4 digits only", () => {
    expect(validateIdentifier("4321", "\\d{4}", "Last 4 digits of your card")).toBe("");
    expect(validateIdentifier("4111111111111111", "\\d{4}", "Last 4 digits of your card")).not.toBe("");
  });

});
