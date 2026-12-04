// SPDX-License-Identifier: MPL-2.0
import { describe, expect, it } from "vitest";
import { unlockedLevel } from "./atlasModel";

describe("Atlas reservations",()=>{
  it("counts reserved cells when opening the next ring",()=>{
    expect(unlockedLevel([], [0,1,2,3,4,5,6,7])).toBe(3);
    expect(unlockedLevel([], [0,1,2,3,4,5,6])).toBe(2);
  });
});
