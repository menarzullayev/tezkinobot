import { describe, expect, it } from "vitest";
import { downloadStartCode, internalBridgeId, reelCode } from "./contentCode";

describe("contentCode — ADR-024 display split", () => {
  it("reelCode prefers direct_code over custom_code and numeric_id", () => {
    expect(
      reelCode({
        direct_code: "519",
        custom_code: "as-18427",
        numeric_id: 18427,
      }),
    ).toBe("519");
  });

  it("reelCode falls back to numeric_id when direct_code is missing", () => {
    expect(reelCode({ custom_code: "as-18427", numeric_id: 18427 })).toBe(
      "18427",
    );
  });

  it("reelCode does not use custom_code as reel fallback", () => {
    expect(reelCode({ custom_code: "as-18427" })).toBe("—");
  });

  it("internalBridgeId exposes custom_code only", () => {
    expect(
      internalBridgeId({ custom_code: "as-18427", direct_code: "519" }),
    ).toBe("as-18427");
    expect(internalBridgeId({ direct_code: "519", numeric_id: 1 })).toBeNull();
  });

  it("downloadStartCode matches reel precedence without em dash", () => {
    expect(downloadStartCode({ direct_code: "519", numeric_id: 18427 })).toBe(
      "519",
    );
    expect(downloadStartCode({ numeric_id: 18427 })).toBe("18427");
    expect(downloadStartCode({})).toBe("");
  });
});
