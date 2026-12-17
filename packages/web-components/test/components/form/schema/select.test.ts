import { describe, expect, it } from "vitest";

import { selectLabelOf, selectOptionsOf } from "../../../../src/components/form/schema/select.js";

const OPTIONS = [
  { value: "shared.consumption.total", label: "Shared consumption — all assets" },
  { value: "shared.consumption.wind", label: "Shared consumption — wind" },
];

describe("selectOptionsOf", () => {
  it("reads the backend-provided x-options of a select node", () => {
    expect(selectOptionsOf({ type: "string", format: "select", "x-options": OPTIONS })).toEqual(OPTIONS);
  });

  it("falls back to the value as the label", () => {
    expect(selectOptionsOf({ format: "select", "x-options": [{ value: "a" }] })).toEqual([{ value: "a", label: "a" }]);
  });

  it("is undefined without options, or for another format", () => {
    expect(selectOptionsOf({ type: "string", format: "select" })).toBeUndefined();
    expect(selectOptionsOf({ type: "string", format: "select", "x-options": [] })).toBeUndefined();
    expect(selectOptionsOf({ type: "string", format: "duration" })).toBeUndefined();
    expect(selectOptionsOf({ type: "string" })).toBeUndefined();
  });
});

describe("selectLabelOf", () => {
  it("shows the label of the value, or the value itself", () => {
    expect(selectLabelOf(OPTIONS, "shared.consumption.wind")).toBe("Shared consumption — wind");
    expect(selectLabelOf(OPTIONS, "something.else")).toBe("something.else");
  });
});
