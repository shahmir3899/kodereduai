// Pure rules for the draggable Aura button, kept apart from React so they can be tested without a phone.

export const TAP_SLOP = 8; // a finger that moves this little or less is still a tap

export type FabSpot = { xFrac: number; yFrac: number }; // 0 = left / top of the allowed area, 1 = right / bottom
export type FabBounds = { width: number; height: number; boxW: number; boxH: number; margin: number; top: number; bottomReserve: number };

export const DEFAULT_SPOT: FabSpot = { xFrac: 1, yFrac: 1 };

export const isTap = (dx: number, dy: number) => Math.hypot(dx, dy) <= TAP_SLOP;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** The lowest top-left y the button may take: above the tab bar. Never below the highest. */
export function yRange(b: FabBounds): { min: number; max: number } {
  const max = Math.max(b.top, b.height - b.bottomReserve - b.boxH);
  return { min: b.top, max };
}

const xRange = (b: FabBounds) => ({ min: b.margin, max: Math.max(b.margin, b.width - b.margin - b.boxW) });
const frac = (v: number, r: { min: number; max: number }) => (r.max > r.min ? clamp((v - r.min) / (r.max - r.min), 0, 1) : 1);

/** Where (top-left) a remembered spot sits on this screen. A bad or old saved value falls back inside the screen. */
export function positionFor(spot: FabSpot | null | undefined, b: FabBounds): { x: number; y: number } {
  const s = spot && Number.isFinite(spot.xFrac) && Number.isFinite(spot.yFrac) ? spot : DEFAULT_SPOT;
  const xr = xRange(b);
  const yr = yRange(b);
  return { x: xr.min + clamp(s.xFrac, 0, 1) * (xr.max - xr.min), y: yr.min + clamp(s.yFrac, 0, 1) * (yr.max - yr.min) };
}

/** A drop at (x, y) top-left stays where it was let go; kept as fractions so it fits any screen or rotation. */
export function spotFromDrop(x: number, y: number, b: FabBounds): FabSpot {
  return { xFrac: frac(x, xRange(b)), yFrac: frac(y, yRange(b)) };
}

/** Keeps a live drag inside the screen. */
export function clampDrag(x: number, y: number, b: FabBounds): { x: number; y: number } {
  const xr = xRange(b);
  const yr = yRange(b);
  return { x: clamp(x, xr.min, xr.max), y: clamp(y, yr.min, yr.max) };
}

export function parseSpot(raw: string | null): FabSpot | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw);
    if (!v || typeof v.yFrac !== 'number') return null;
    if (typeof v.xFrac === 'number') return { xFrac: v.xFrac, yFrac: v.yFrac };
    // Saved by an app version that only kept the side of the screen.
    return v.side === 'left' || v.side === 'right' ? { xFrac: v.side === 'left' ? 0 : 1, yFrac: v.yFrac } : null;
  } catch { return null; }
}
