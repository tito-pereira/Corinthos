// SPDX-License-Identifier: MPL-2.0
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AtlasCanvas } from "./AtlasCanvas";
import { ATLAS_CELLS, projectPoint, unlockedLevel, type AtlasProject } from "./atlasModel";

let host: HTMLDivElement, root: Root;
const environment = globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean };
const project = (slot: number): AtlasProject => ({ project_id: `project-${slot}`, root: `C:/Projects/${slot}`, workspace_format: 1, name: `Project ${slot}`, description: "", atlas_slot: slot, available: true });
const callbacks = { onSelectMain: vi.fn(), onSelectProject: vi.fn(), onSelectSlot: vi.fn() };
beforeEach(() => {
  environment.IS_REACT_ACT_ENVIRONMENT = true;
  vi.clearAllMocks();
  host = document.createElement("div"); document.body.append(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); environment.IS_REACT_ACT_ENVIRONMENT = false; });
async function render(projects: AtlasProject[] = [], disabled = false) {
  await act(async () => root.render(<AtlasCanvas projects={projects} selectedProjectId={null} disabled={disabled} {...callbacks} />));
}
function button(name: string) { return host.querySelector<HTMLButtonElement>(`button[aria-label="${name}"]`)!; }
function pointer(target: Element, type: string, x: number, y: number) {
  const event = new MouseEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0 });
  Object.defineProperties(event, { pointerId: { value: 1 }, isPrimary: { value: true } });
  target.dispatchEvent(event);
}

describe("Atlas grid and interaction", () => {
  it("keeps canvas instructions accessible without duplicate Workspace or visible guidance", async () => {
    await render();
    expect(host.textContent).not.toContain("Your workspace");
    expect(host.textContent).not.toContain("Drag to explore");
    const region = host.querySelector("[data-atlas-viewport]")!;
    const instructions = host.querySelector(`#${region.getAttribute("aria-describedby")}`)!;
    expect(instructions.classList.contains("visually-hidden")).toBe(true);
    expect(instructions.textContent).toContain("Arrow keys");
  });
  it("keeps reserved slots unavailable while other project slots remain selectable", async () => {
    await act(async () => root.render(<AtlasCanvas projects={[]} reservedSlots={[0]} selectedProjectId={null} disabled={false} {...callbacks} />));
    expect(button("Reserved slot 1").disabled).toBe(true);
    expect(button("Reserved slot 1").getAttribute("aria-description")).toBe("Project operation in progress");
    expect(host.querySelectorAll("button[data-atlas-slot]:not(:disabled)")).toHaveLength(7);
    await act(async () => { button("Reserved slot 1").click(); button("Open slot 2").click(); });
    expect(callbacks.onSelectSlot).toHaveBeenCalledExactlyOnceWith(1);
    await act(async () => root.render(<AtlasCanvas projects={[]} reservedSlots={Array.from({length:8},(_,index)=>index)} selectedProjectId={null} disabled={false} {...callbacks} />));
    expect(host.querySelectorAll("button[data-atlas-slot]:not(:disabled)")).toHaveLength(16);
  });
  it("has exactly three complete, distinct rings around the central cell", () => {
    expect(ATLAS_CELLS).toHaveLength(48);
    expect([2, 3, 4].map(level => ATLAS_CELLS.filter(cell => cell.level === level).length)).toEqual([8, 16, 24]);
    expect(new Set(ATLAS_CELLS.map(cell => `${cell.column},${cell.row}`)).size).toBe(48);
    expect(ATLAS_CELLS.every(cell => cell.column || cell.row)).toBe(true);
    expect(projectPoint(1, 0)).toEqual({ x: 82, y: 54 });
    expect(projectPoint(0, 1)).toEqual({ x: -82, y: 54 });
    expect(projectPoint(1, -1)).toEqual({ x: 164, y: 0 });
    expect(projectPoint(-1, -1)).toEqual({ x: 0, y: -108 });
  });
  it.each([[0, 8, 2], [7, 1, 2], [8, 16, 3], [23, 1, 3], [24, 24, 4], [48, 0, 4]])("exposes the next ring only after the previous ring is full (%i projects)", async (count, slots, level) => {
    const projects = Array.from({ length: count }, (_, index) => project(index));
    await render(projects);
    expect(host.querySelectorAll("button[data-atlas-slot]")).toHaveLength(slots);
    expect(unlockedLevel(projects)).toBe(level);
    expect(host.querySelectorAll("button[data-atlas-project]")).toHaveLength(count);
  });
  it("keeps occupied outer cells visible without unlocking holes in inner rings", async () => {
    await render([project(30), project(0)]);
    expect(button("Open project Project 30")).not.toBeNull();
    expect(host.querySelectorAll("button[data-atlas-slot]")).toHaveLength(7);
    expect(unlockedLevel([project(30), project(0)])).toBe(2);
  });
  it("selects Main, the exact project, and the exact available cell", async () => {
    const selected = project(0); await render([selected]);
    await act(async () => { button("Main").click(); button("Open project Project 0").click(); button("Open slot 2").click(); });
    expect(callbacks.onSelectMain).toHaveBeenCalledOnce();
    expect(callbacks.onSelectProject).toHaveBeenCalledWith(selected);
    expect(callbacks.onSelectSlot).toHaveBeenCalledWith(1);
  });
  it("keeps icon names and project state accessible without visible tile captions", async () => {
    await render([{ ...project(0), status: "failed" }]);
    expect(host.querySelector("[data-atlas-world]")!.textContent?.trim()).toBe("");
    expect(button("Main").getAttribute("aria-pressed")).toBe("true");
    expect(button("Open project Project 0").getAttribute("aria-description")).toBe("Import incomplete");
    expect(button("Open project Project 0").title).toContain("Project 0 — Import incomplete");
    expect(button("Open slot 2")).not.toBeNull();
  });
  it("keeps unavailable tiles occupied but prevents selection and signed-out project actions", async () => {
    await render([{ ...project(0), available: false }]);
    expect(button("Open project Project 0").disabled).toBe(true);
    expect(host.querySelectorAll("button[data-atlas-slot]")).toHaveLength(7);
    await render([project(0)], true);
    expect(button("Open project Project 0").disabled).toBe(true);
    expect(button("Open slot 2").disabled).toBe(true);
    expect(button("Main").disabled).toBe(false);
  });
  it("pans with the left button and suppresses tile activation after a drag", async () => {
    await render(); const viewport = host.querySelector("[data-atlas-viewport]")!;
    const tile = button("Open slot 1");
    const initial = host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform;
    await act(async () => { pointer(tile, "pointerdown", 100, 100); pointer(viewport, "pointermove", 150, 125); pointer(viewport, "pointerup", 150, 125); tile.click(); });
    expect(host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform).not.toBe(initial);
    expect(callbacks.onSelectSlot).not.toHaveBeenCalled();
    await act(async () => { pointer(tile, "pointerdown", 150, 125); pointer(viewport, "pointerup", 150, 125); tile.click(); });
    expect(callbacks.onSelectSlot).toHaveBeenCalledWith(0);
  });
  it("bounds wheel zoom and exposes keyboard-friendly zoom and recenter controls", async () => {
    await render(); const viewport = host.querySelector("[data-atlas-viewport]")!;
    await act(async () => { for (let count = 0; count < 25; count++) viewport.dispatchEvent(new WheelEvent("wheel", { deltaY: -500, bubbles: true, cancelable: true })); });
    expect(Number(viewport.getAttribute("data-zoom"))).toBeLessThanOrEqual(1.6);
    await act(async () => { for (let count = 0; count < 25; count++) viewport.dispatchEvent(new WheelEvent("wheel", { deltaY: 500, bubbles: true, cancelable: true })); });
    expect(Number(viewport.getAttribute("data-zoom"))).toBeGreaterThanOrEqual(0.45);
    expect(button("Zoom in")).not.toBeNull(); expect(button("Zoom out")).not.toBeNull();
    await act(async () => button("Recenter Atlas").click());
    expect(Number(viewport.getAttribute("data-zoom"))).toBeGreaterThanOrEqual(0.45);
  });
  it("pans and zooms from the keyboard and restores the camera through Home and recenter", async () => {
    await render(); const viewport = host.querySelector("[data-atlas-viewport]")!;
    const initial = host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform;
    const zoom = Number(viewport.getAttribute("data-zoom"));
    await act(async () => viewport.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })));
    expect(host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform).not.toBe(initial);
    await act(async () => viewport.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true })));
    expect(host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform).toBe(initial);
    await act(async () => viewport.dispatchEvent(new KeyboardEvent("keydown", { key: "+", bubbles: true })));
    expect(Number(viewport.getAttribute("data-zoom"))).toBeGreaterThan(zoom);
    await act(async () => button("Recenter Atlas").click());
    expect(host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform).toBe(initial);
  });
  it("does not retain a drag when the pointer leaves and releases before the movement threshold", async () => {
    await render();
    const viewport = host.querySelector("[data-atlas-viewport]")!;
    const tile = button("Open slot 1");
    let captured: Element | null = null;
    tile.setPointerCapture = () => { captured = tile; };
    tile.hasPointerCapture = () => captured === tile;
    tile.releasePointerCapture = () => { captured = null; };
    const before = host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform;
    await act(async () => {
      pointer(tile, "pointerdown", 100, 100);
      pointer(captured || document.body, "pointerup", 102, 102);
      pointer(viewport, "pointermove", 170, 140);
    });
    expect(host.querySelector<HTMLElement>("[data-atlas-world]")!.style.transform).toBe(before);
    expect(callbacks.onSelectSlot).not.toHaveBeenCalled();
  });
});
