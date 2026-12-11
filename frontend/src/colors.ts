// Okabe–Ito palette: colorblind-safe. Black and yellow are left out because
// they vanish on the dark (black) and light (white) backgrounds respectively.
const PALETTE = [
  "#0072B2", // blue
  "#E69F00", // orange
  "#009E73", // green
  "#CC79A7", // reddish purple
  "#56B4E9", // sky blue
  "#D55E00", // vermillion
];

function hash(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i += 1) {
    h = (h * 31 + s.charCodeAt(i)) | 0;
  }
  return Math.abs(h);
}

export function colorFor(key: string): string {
  return PALETTE[hash(key) % PALETTE.length];
}

function hexToRgba(hex: string, alpha: number): string {
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

// Light enough that the avg line and other sensors show through a min/max band.
const BAND_ALPHA = 0.15;

export function bandColorFor(key: string): string {
  return hexToRgba(colorFor(key), BAND_ALPHA);
}
