import { describe, expect, it } from "vitest";

import { actionTypeForRule, canProposeAction } from "../actionTypes";

describe("actionTypes", () => {
  it("maps stale firmware to upgrade action", () => {
    expect(actionTypeForRule("stale_firmware")).toBe("upgrade_ap_firmware");
  });

  it("allows proposing stale firmware when evidence can be resolved", () => {
    expect(
      canProposeAction({
        rule_id: "stale_firmware",
        evidence: {
          mac: "aa:bb:cc:11:22:03",
          model: "U6-Mesh",
          firmware: "6.5.55"
        }
      })
    ).toBe(true);
  });

  it("blocks proposing stale firmware without lookup hints", () => {
    expect(
      canProposeAction({
        rule_id: "stale_firmware",
        evidence: {
          mac: "aa:bb:cc:11:22:03"
        }
      })
    ).toBe(false);
  });

  it("blocks proposing unknown firmware model recommendations", () => {
    expect(
      canProposeAction({
        rule_id: "unknown_firmware_model",
        evidence: {
          mac: "aa:bb:cc:11:22:03",
          model: "Mystery-AP",
          firmware: "1.0.0"
        }
      })
    ).toBe(false);
  });
});
