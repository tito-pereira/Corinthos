// SPDX-License-Identifier: MPL-2.0
import type { ProjectRef } from "./bridge";

export const ATLAS_CAPACITY = 48;
export const ATLAS_MAX_LEVEL = 4;
export interface AtlasProject extends ProjectRef { available: boolean; atlas_slot: number | null; description_truncated?: boolean }
export interface AtlasSnapshot { projects: AtlasProject[]; reserved_slots?: number[]; base: string; capacity: number }
export interface AtlasCell { slot: number; column: number; row: number; level: number }

// Clockwise rings in grid space; their projected positions are independent of recency.
export const ATLAS_CELLS: AtlasCell[] = Array.from({ length: 3 }, (_, index) => {
  const radius = index + 1;
  const coordinates: [number, number][] = [];
  for (let x = -radius; x < radius; x++) coordinates.push([x, -radius]);
  for (let y = -radius; y < radius; y++) coordinates.push([radius, y]);
  for (let x = radius; x > -radius; x--) coordinates.push([x, radius]);
  for (let y = radius; y > -radius; y--) coordinates.push([-radius, y]);
  const offset = 4 * (radius - 1) * radius;
  return coordinates.map(([column, row], position) => ({ slot: offset + position, column, row, level: radius + 1 }));
}).flat();

export function unlockedLevel(projects: readonly AtlasProject[], reservedSlots: readonly number[] = []) {
  const occupied = new Set([...projects.map(project => project.atlas_slot).filter(slot => slot !== null), ...reservedSlots]);
  for (let level = 2; level < ATLAS_MAX_LEVEL; level++) {
    if (ATLAS_CELLS.some(cell => cell.level === level && !occupied.has(cell.slot))) return level;
  }
  return ATLAS_MAX_LEVEL;
}

export function projectPoint(column: number, row: number) {
  return { x: (column - row) * 82, y: (column + row) * 54 };
}
