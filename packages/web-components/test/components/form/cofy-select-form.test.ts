import { describe, expect, it } from "vitest";
import type { JsonSchema } from "@cofy/frontend-sdk";

import { CofySelectForm } from "../../../src/components/form/cofy-select-form.js";

const SCHEMA: JsonSchema = {
  type: "string",
  format: "select",
  "x-options": [
    { value: "shared.consumption.total", label: "Shared consumption — all assets" },
    { value: "shared.consumption.wind", label: "Shared consumption — wind" },
  ],
  enum: ["shared.consumption.total", "shared.consumption.wind"],
};

async function mount(value: string): Promise<{ form: CofySelectForm; select: HTMLElement }> {
  const form = new CofySelectForm();
  form.schema = SCHEMA;
  form.root = SCHEMA;
  form.pointer = "/tariffs";
  form.value = value;
  document.body.append(form);
  await form.updateComplete;
  return { form, select: form.shadowRoot!.querySelector<HTMLElement>("wa-select")! };
}

describe("cofy-select-form", () => {
  it("offers each backend-provided option under its label", async () => {
    const { select } = await mount("shared.consumption.wind");

    const options = [...select.querySelectorAll("wa-option")] as HTMLElement[];
    expect(options.map((option) => [option.getAttribute("value"), option.textContent])).toEqual([
      ["shared.consumption.total", "Shared consumption — all assets"],
      ["shared.consumption.wind", "Shared consumption — wind"],
    ]);
    expect((select as unknown as { value: string }).value).toBe("shared.consumption.wind");
  });

  it("emits the chosen value, not its label", async () => {
    const { form, select } = await mount("shared.consumption.total");
    const changes: unknown[] = [];
    form.addEventListener("field-change", (event) => changes.push((event as CustomEvent).detail));

    (select as unknown as { value: string }).value = "shared.consumption.wind";
    select.dispatchEvent(new Event("change"));

    expect(changes).toEqual([{ pointer: "/tariffs", value: "shared.consumption.wind" }]);
  });
});
