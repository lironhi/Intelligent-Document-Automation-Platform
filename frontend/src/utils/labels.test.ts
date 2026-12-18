import { describe, expect, it } from "vitest";
import { ERROR_EXPLANATIONS, providerLabel } from "./labels";

describe("providerLabel", () => {
  it("names known providers and keeps unknown identifiers", () => {
    expect(providerLabel("gemini")).toBe("Google Gemini");
    expect(providerLabel("anthropic")).toBe("Anthropic Claude");
    expect(providerLabel("other-vendor")).toBe("other-vendor");
    expect(providerLabel(null)).toBe("—");
  });

  it("explains quota and rate-limit errors in Hebrew", () => {
    expect(ERROR_EXPLANATIONS.ai_quota_exhausted).toContain("המכסה היומית");
    expect(ERROR_EXPLANATIONS.ai_rate_limited).toContain("קצב הבקשות");
    expect(ERROR_EXPLANATIONS.missing_api_key).toContain("GEMINI_API_KEY");
  });
});
