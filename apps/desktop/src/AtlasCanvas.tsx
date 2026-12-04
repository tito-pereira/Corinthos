// SPDX-License-Identifier: MPL-2.0
import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { ATLAS_CELLS, projectPoint, unlockedLevel, type AtlasProject } from "./atlasModel";
import centralTile from "./assets/atlas/central-tile.png";
import openSlot from "./assets/atlas/open-slot.png";
import projectTile from "./assets/atlas/project-tile.png";
import styles from "./AtlasCanvas.module.css";

interface Props {
  projects: AtlasProject[];
  reservedSlots?: readonly number[];
  selectedProjectId: string | null;
  disabled: boolean;
  onSelectMain: () => void;
  onSelectProject: (project: AtlasProject) => void;
  onSelectSlot: (slot: number) => void;
}
interface Camera { x: number; y: number; zoom: number }
const clampZoom = (value: number) => Math.min(1.6, Math.max(0.45, value));

export function AtlasCanvas({ projects, reservedSlots = [], selectedProjectId, disabled, onSelectMain, onSelectProject, onSelectSlot }: Props) {
  const viewport = useRef<HTMLDivElement>(null);
  const [camera, setCamera] = useState<Camera>({ x: 0, y: 30, zoom: 0.9 });
  const drag = useRef<{ id: number; startX: number; startY: number; x: number; y: number; moved: boolean; captureTarget: Element } | null>(null);
  const suppressClick = useRef(false);
  const [dragging, setDragging] = useState(false);
  const level = unlockedLevel(projects, reservedSlots);
  const reserved = new Set(reservedSlots);
  const occupied = new Map(projects.filter(project => project.atlas_slot !== null).map(project => [project.atlas_slot!, project]));
  const visible = ATLAS_CELLS.filter(cell => cell.level <= level || occupied.has(cell.slot) || reserved.has(cell.slot));
  const visibleSlotSignature = visible.map(cell => cell.slot).join(",");

  function recenter() {
    const node = viewport.current;
    if (!node) return;
    const width = node.clientWidth || 900, height = node.clientHeight || 560;
    const points = visible.map(cell => projectPoint(cell.column, cell.row));
    const minX = Math.min(0, ...points.map(point => point.x)) - 130;
    const maxX = Math.max(0, ...points.map(point => point.x)) + 130;
    const minY = Math.min(0, ...points.map(point => point.y)) - 155;
    const maxY = Math.max(0, ...points.map(point => point.y)) + 80;
    const zoom = clampZoom(Math.min((width - 72) / (maxX - minX), (height - 56) / (maxY - minY), 1.1));
    setCamera({ x: -(minX + maxX) / 2 * zoom, y: -(minY + maxY) / 2 * zoom, zoom });
  }

  useEffect(() => { recenter(); }, [visibleSlotSignature]);
  useEffect(() => {
    const node = viewport.current;
    if (!node) return;
    function wheel(event: WheelEvent) {
      event.preventDefault();
      const bounds = node!.getBoundingClientRect();
      const x = event.clientX - bounds.left - bounds.width / 2;
      const y = event.clientY - bounds.top - bounds.height / 2;
      const factor = Math.exp(-Math.max(-120, Math.min(120, event.deltaY)) * 0.0025);
      setCamera(previous => {
        const zoom = clampZoom(previous.zoom * factor), ratio = zoom / previous.zoom;
        return { zoom, x: x - (x - previous.x) * ratio, y: y - (y - previous.y) * ratio };
      });
    }
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, []);

  function beginDrag(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || (event.target as Element).closest("[data-atlas-control]")) return;
    suppressClick.current = false;
    const captureTarget = event.target as Element;
    drag.current = { id: event.pointerId, startX: event.clientX, startY: event.clientY, x: camera.x, y: camera.y, moved: false, captureTarget };
    captureTarget.setPointerCapture?.(event.pointerId);
  }
  function moveDrag(event: ReactPointerEvent<HTMLDivElement>) {
    const current = drag.current;
    if (!current || current.id !== event.pointerId) return;
    const dx = event.clientX - current.startX, dy = event.clientY - current.startY;
    if (!current.moved && Math.hypot(dx, dy) < 6) return;
    if (!current.moved) { current.moved = true; setDragging(true); }
    setCamera(previous => ({ ...previous, x: current.x + dx, y: current.y + dy }));
  }
  function endDrag(event: ReactPointerEvent<HTMLDivElement>) {
    if (drag.current?.id !== event.pointerId) return;
    const current = drag.current;
    suppressClick.current = current.moved || Math.hypot(event.clientX - current.startX, event.clientY - current.startY) >= 6;
    drag.current = null; setDragging(false);
    if (current.captureTarget.hasPointerCapture?.(event.pointerId)) current.captureTarget.releasePointerCapture(event.pointerId);
  }
  function select(action: () => void) { if (!suppressClick.current) action(); }
  function zoomBy(factor: number) {
    setCamera(previous => {
      const zoom = clampZoom(previous.zoom * factor);
      return zoom === previous.zoom ? previous : { ...previous, zoom };
    });
  }

  return <div ref={viewport} className={`atlas-canvas ${styles.viewport} ${dragging ? styles.dragging : ""}`} data-atlas-viewport data-zoom={camera.zoom}
    role="region" aria-label="Atlas project world" aria-describedby="atlas-instructions" tabIndex={0}
    onPointerDown={beginDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag} onLostPointerCapture={endDrag}
    onKeyDown={event => {
      if (event.key === "Enter" || event.key === " ") suppressClick.current = false;
      if (event.target !== event.currentTarget) return;
      if (event.key === "+" || event.key === "=") { event.preventDefault(); zoomBy(1.2); }
      else if (event.key === "-") { event.preventDefault(); zoomBy(1 / 1.2); }
      else if (event.key === "Home") { event.preventDefault(); recenter(); }
      else if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
        event.preventDefault(); const key = event.key;
        setCamera(previous => ({ ...previous, x: previous.x + (key === "ArrowLeft" ? 40 : key === "ArrowRight" ? -40 : 0), y: previous.y + (key === "ArrowUp" ? 40 : key === "ArrowDown" ? -40 : 0) }));
      }
    }}>
    <div className={styles.worldClip}>
    <div className={styles.world} data-atlas-world style={{ transform: `translate3d(${camera.x}px, ${camera.y}px, 0) scale(${camera.zoom})` }}>
      <div className={`${styles.tile} ${styles.central} ${selectedProjectId === null ? styles.selected : ""}`} style={{ left: 0, top: 0, zIndex: 50 }}>
        <button type="button" className={styles.hit} aria-label="Main" aria-pressed={selectedProjectId === null} onClick={() => select(onSelectMain)} />
        <span className={styles.artwork}><img src={centralTile} alt="" draggable={false} /></span>
      </div>
      {visible.map(cell => {
        const project = occupied.get(cell.slot), point = projectPoint(cell.column, cell.row);
        const selected = project?.project_id === selectedProjectId;
        const inProgress = !project && reserved.has(cell.slot);
        const status = project ? !project.available ? "Project unavailable" : project.status === "failed" ? "Import incomplete" : selected ? "Selected" : "Project" : inProgress ? "Project operation in progress" : "";
        return <div key={cell.slot} className={`${styles.tile} ${project ? styles.project : styles.open} ${selected ? styles.selected : ""}`} style={{ left: point.x, top: point.y, zIndex: 50 + cell.column + cell.row }}>
          <button type="button" className={styles.hit}
          data-atlas-slot={project ? undefined : cell.slot} data-atlas-project={project?.project_id}
          aria-label={project ? `Open project ${project.name}` : `${inProgress ? "Reserved" : "Open"} slot ${cell.slot + 1}`}
          aria-pressed={project ? selected : undefined} disabled={disabled || inProgress || (project !== undefined && !project.available)}
          aria-description={status || undefined}
          title={project ? `${project.name} — ${status}${project.description ? `: ${project.description}${project.description_truncated ? "…" : ""}` : ""}` : inProgress ? "Project operation in progress" : "Create or import a project"}
          onClick={() => select(() => project ? onSelectProject(project) : onSelectSlot(cell.slot))} />
          <span className={styles.artwork}><img src={project ? projectTile : openSlot} alt="" draggable={false} /></span>
        </div>;
      })}
    </div>
    </div>
    <div className={styles.viewTools}>
      <p className="visually-hidden" id="atlas-instructions">Drag to pan. Scroll or use plus and minus to zoom. Arrow keys pan; Home recenters. Select a project or available slot to continue.</p>
      <div className={styles.controls} data-atlas-control aria-label="Atlas view controls">
        <button type="button" aria-label="Zoom out" disabled={camera.zoom <= 0.45} onClick={() => zoomBy(1 / 1.2)}>−</button>
        <output aria-label="Zoom level">{Math.round(camera.zoom * 100)}%</output>
        <button type="button" aria-label="Zoom in" disabled={camera.zoom >= 1.6} onClick={() => zoomBy(1.2)}>+</button>
        <button type="button" aria-label="Recenter Atlas" title="Recenter Atlas" onClick={recenter}>⌖</button>
      </div>
    </div>
  </div>;
}
