import { contrastRatio } from '../utils/generatedTheme';

const hexToRgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const toHex = (rgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;

// Brand colours such as amber or emerald are picked for the dark interface; used as text on a
// white surface they almost vanish. In the light theme the colour is darkened (same hue) until
// it reads on white; in the dark theme it is returned unchanged.
export function readableInk(color, theme, minRatio = 4.5) {
  if (theme !== 'light' || !/^#[0-9a-f]{6}$/i.test(String(color || ''))) return color;
  const white = [255, 255, 255];
  let rgb = hexToRgb(color);
  for (let i = 0; i < 30 && contrastRatio(rgb, white) < minRatio; i += 1) {
    rgb = rgb.map((v) => v * 0.9);
  }
  return toHex(rgb);
}
