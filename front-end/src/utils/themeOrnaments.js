// The ornaments of a generated theme (glows, frame, waves, dots, leaves, peaks...) as real shape
// elements. They are used twice: to draw the theme's decoration into exported files, and to
// "adopt" the decoration onto a slide so each piece can be selected, moved or deleted.
import { buildGeneratedTheme, isGeneratedTheme } from './generatedTheme.js';
import { shapeInfo } from './shapeLibrary.js';
import { composeDecor } from './decorMotifs.js';

const uid = () => `orn-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

const piece = (shape, box, style) => {
  const info = shapeInfo(shape);
  return {
    id: uid(),
    type: 'shape',
    role: 'ornament',
    ornament: true,
    shape: info.id,
    x: Math.round(box.x),
    y: Math.round(box.y),
    width: Math.round(box.width),
    height: Math.round(box.height),
    rotation: box.rotation || 0,
    fill: style.fill ?? 'transparent',
    borderColor: style.borderColor ?? 'transparent',
    borderWidth: style.borderWidth ?? 0,
    opacity: style.opacity ?? 1,
    ...(style.path ? { path: style.path } : {}),
    // Pieces of one drawing (a circuit and its solder dots) are kept or hidden together.
    ...(style.group ? { group: style.group } : {}),
  };
};

// Outlines drawn in a 0..100 box (M, L, C, Z only, so PowerPoint can take them as custom shapes).
const BLOB = 'M54 3 C80 6 99 26 96 52 C93 80 70 99 44 96 C18 93 1 72 4 46 C7 20 30 0 54 3 Z';
const QUARTER_ARC = 'M0 0 C55.2 0 100 44.8 100 100';
const LEAF = 'M50 0 C82 22 90 62 50 100 C10 62 18 22 50 0 Z';
const GRID = [12.5, 25, 37.5, 50, 62.5, 75, 87.5]
  .map((at) => `M${at} 0 L${at} 100 M0 ${at} L100 ${at}`).join(' ');
const PEAKS_BACK = 'M0 100 L0 70 L18 42 L32 60 L52 26 L70 54 L84 38 L100 58 L100 100 Z';
const PEAKS_FRONT = 'M0 100 L0 78 L22 58 L40 76 L62 50 L80 70 L100 54 L100 100 Z';
const CIRCUIT = 'M0 22 L38 22 L52 36 L100 36 M0 62 L28 62 L42 76 L100 76 M18 100 L18 88 L64 88 L74 78';
const rays = (count = 9) => {
  const parts = [];
  for (let i = 0; i < count; i += 1) {
    // Wedges fanning up and to the left from the bottom-right corner, every other one left empty.
    const a1 = Math.PI + (i * 2 * Math.PI) / (4 * count);
    const a2 = Math.PI + ((i * 2 + 1) * Math.PI) / (4 * count);
    const point = (angle) => `${(100 + 100 * Math.cos(angle)).toFixed(1)} ${(100 + 100 * Math.sin(angle)).toFixed(1)}`;
    parts.push(`M100 100 L${point(a1)} L${point(a2)} Z`);
  }
  return parts.join(' ');
};
const SUNBURST = rays();
const CORNER_TOP_LEFT = 'M0 0 L100 0 L0 100 Z';
const CORNER_BOTTOM_RIGHT = 'M100 0 L100 100 L0 100 Z';

/** The newer ornaments, built only from catalogue shapes and outlines so every renderer draws them alike. */
function outlineOrnaments(kind, { accent, primary, dark }) {
  const soft = (light, deep) => (dark ? deep : light);
  switch (kind) {
    case 'blob':
      return [
        piece('path', { x: 690, y: -90, width: 360, height: 310 }, { path: BLOB, fill: primary, opacity: soft(0.15, 0.19) }),
        piece('path', { x: -100, y: 390, width: 300, height: 240, rotation: 24 }, { path: BLOB, fill: accent, opacity: soft(0.16, 0.19) }),
      ];
    case 'arcs':
      return [260, 190, 120].map((size, index) => piece(
        'path',
        { x: 0, y: 540 - size, width: size, height: size },
        { path: QUARTER_ARC, borderColor: index === 1 ? primary : accent, borderWidth: 1.5, opacity: soft(0.4, 0.55) - index * 0.08, group: 'arcs' },
      ));
    case 'grid':
      return [
        piece('path', { x: 690, y: 30, width: 240, height: 168 }, { path: GRID, borderColor: accent, borderWidth: 1, opacity: soft(0.22, 0.26), group: 'grid' }),
        piece('rect', { x: 690, y: 30, width: 240, height: 168 }, { borderColor: accent, borderWidth: 1, opacity: soft(0.3, 0.34), group: 'grid' }),
      ];
    case 'mountains':
      return [
        piece('path', { x: 0, y: 360, width: 960, height: 180 }, { path: PEAKS_BACK, fill: primary, opacity: soft(0.13, 0.18) }),
        piece('path', { x: 0, y: 420, width: 960, height: 120 }, { path: PEAKS_FRONT, fill: accent, opacity: soft(0.14, 0.17) }),
      ];
    case 'leaves':
      return [
        piece('path', { x: 868, y: 360, width: 86, height: 150, rotation: -38 }, { path: LEAF, fill: accent, opacity: soft(0.3, 0.34) }),
        piece('path', { x: 812, y: 418, width: 66, height: 116, rotation: 12 }, { path: LEAF, fill: primary, opacity: soft(0.22, 0.3) }),
        piece('path', { x: 900, y: 290, width: 52, height: 90, rotation: -76 }, { path: LEAF, fill: primary, opacity: soft(0.18, 0.24) }),
        piece('path', { x: 890, y: 22, width: 44, height: 76, rotation: 32 }, { path: LEAF, fill: accent, opacity: soft(0.2, 0.26) }),
      ];
    case 'confetti': {
      const bits = [
        ['ellipse', 846, 34, 16, 16, 0, accent], ['triangle', 900, 88, 20, 18, 18, primary], ['roundRect', 798, 96, 22, 10, -24, accent],
        ['star', 912, 170, 18, 18, 0, primary], ['ellipse', 884, 250, 10, 10, 0, accent], ['diamond', 40, 470, 16, 16, 0, primary],
        ['ellipse', 96, 498, 12, 12, 0, accent], ['triangle', 150, 462, 16, 14, -20, accent], ['roundRect', 900, 470, 24, 10, 30, primary],
        ['star', 830, 488, 16, 16, 12, accent],
      ];
      return bits.map(([shape, x, y, width, height, rotation, fill]) => piece(
        shape, { x, y, width, height, rotation }, { fill, opacity: soft(0.55, 0.6) },
      ));
    }
    case 'circuit':
      return [
        piece('path', { x: 600, y: 350, width: 360, height: 190 }, { path: CIRCUIT, borderColor: accent, borderWidth: 2, opacity: soft(0.5, 0.6), group: 'circuit' }),
        ...[[732, 388], [773, 490], [861, 492]].map(([x, y]) => piece(
          'ellipse', { x, y, width: 11, height: 11 }, { fill: accent, opacity: soft(0.7, 0.8), group: 'circuit' },
        )),
      ];
    case 'sunburst':
      return [
        piece('path', { x: 560, y: 140, width: 400, height: 400 }, { path: SUNBURST, fill: accent, opacity: soft(0.12, 0.15) }),
        piece('ellipse', { x: 900, y: 480, width: 120, height: 120 }, { fill: accent, opacity: soft(0.18, 0.19) }),
      ];
    // The three below sit in the slide's margins (content stays within x 64-896, y 32-500), so they are drawn
    // solid and stay on every slide instead of being cleared off the text.
    case 'band':
      return [
        piece('rect', { x: 0, y: 0, width: 960, height: 20 }, { fill: primary, opacity: 1 }),
        piece('rect', { x: 0, y: 20, width: 960, height: 4 }, { fill: accent, opacity: 1 }),
        piece('rect', { x: 0, y: 532, width: 960, height: 8 }, { fill: accent, opacity: 0.85 }),
      ];
    case 'sidebar':
      return [
        piece('rect', { x: 0, y: 0, width: 20, height: 540 }, { fill: primary, opacity: 1 }),
        piece('rect', { x: 26, y: 0, width: 4, height: 540 }, { fill: accent, opacity: 0.85 }),
        piece('rect', { x: 0, y: 470, width: 20, height: 70 }, { fill: accent, opacity: 1 }),
      ];
    case 'corners':
      return [
        piece('path', { x: 0, y: 0, width: 150, height: 150 }, { path: CORNER_TOP_LEFT, fill: primary, opacity: soft(0.12, 0.18) }),
        piece('path', { x: 0, y: 0, width: 54, height: 54 }, { path: CORNER_TOP_LEFT, fill: primary, opacity: 1 }),
        piece('path', { x: 810, y: 390, width: 150, height: 150 }, { path: CORNER_BOTTOM_RIGHT, fill: accent, opacity: soft(0.14, 0.18) }),
        piece('path', { x: 906, y: 486, width: 54, height: 54 }, { path: CORNER_BOTTOM_RIGHT, fill: accent, opacity: 1 }),
      ];
    default:
      return null;
  }
}

/** Whether a decoration kind is drawn from these shapes on screen as well (the older kinds have CSS twins). */
export const isOutlineDecor = (kind) => [
  'blob', 'arcs', 'grid', 'mountains', 'leaves', 'confetti', 'circuit', 'sunburst', 'band', 'sidebar', 'corners', 'composed',
].includes(kind);

/** Ornament elements for a theme code; empty for built-in themes and for the "none" choice. */
export function themeOrnaments(code) {
  if (!isGeneratedTheme(code)) return [];
  const { theme } = buildGeneratedTheme(code);
  const dark = !theme.isLight;
  const accent = theme.accent;
  const primary = theme.primary;

  if (theme.decorKind === 'composed') {
    return composeDecor(theme.decorRecipe, { primary, accent, dark }).map(({ path, box, fill, opacity, outline }) => piece(
      'path', box, outline
        ? { path, borderColor: fill, borderWidth: 2, opacity: Math.round(opacity * 100) / 100 }
        : { path, fill, opacity: Math.round(opacity * 100) / 100 },
    ));
  }
  const outlined = outlineOrnaments(theme.decorKind, { accent, primary, dark });
  if (outlined) return outlined;

  switch (theme.decorKind) {
    case 'frame':
      return [
        piece('rect', { x: 20, y: 20, width: 920, height: 500 }, { borderColor: accent, borderWidth: 1, opacity: dark ? 0.32 : 0.28 }),
        piece('corner', { x: 14, y: 14, width: 34, height: 34 }, { fill: accent, opacity: 0.9 }),
        piece('corner', { x: 912, y: 492, width: 34, height: 34, rotation: 180 }, { fill: accent, opacity: 0.9 }),
      ];
    case 'waves':
      return [
        piece('wave', { x: 0, y: 390, width: 960, height: 150 }, { fill: primary, opacity: dark ? 0.19 : 0.15 }),
        piece('wave2', { x: 0, y: 402, width: 960, height: 138 }, { fill: accent, opacity: dark ? 0.17 : 0.13 }),
      ];
    case 'dots':
      return [
        piece('dots', { x: 700, y: 26, width: 230, height: 130 }, { fill: accent, opacity: 0.5 }),
        piece('dots', { x: 30, y: 424, width: 150, height: 90 }, { fill: primary, opacity: 0.4 }),
      ];
    case 'rings':
      return [300, 210, 120].map((size, index) => piece(
        'ellipse',
        { x: 960 - (size * 2) / 3, y: 540 - (size * 2) / 3, width: size, height: size },
        { borderColor: accent, borderWidth: 1.5, opacity: 0.34 - index * 0.06 },
      ));
    case 'stripe':
      return [
        piece('rect', { x: 800, y: -40, width: 90, height: 640, rotation: 18 }, { fill: accent, opacity: dark ? 0.15 : 0.13 }),
        piece('rect', { x: 916, y: -40, width: 4, height: 640, rotation: 18 }, { fill: accent, opacity: 0.5 }),
      ];
    case 'none':
      return [];
    default:
      return [
        piece('glow', { x: -130, y: 290, width: 420, height: 420 }, { fill: accent, opacity: dark ? 0.32 : 0.24 }),
        piece('glow', { x: 720, y: -140, width: 340, height: 340 }, { fill: primary, opacity: dark ? 0.34 : 0.22 }),
      ];
  }
}

/** Slides whose theme ornaments are already on the slide as elements (or hidden on purpose). */
export const hasOwnOrnaments = (slide) => Boolean(slide?.richText?._noOrnaments)
  || (Array.isArray(slide?.elements) && slide.elements.some((element) => element.ornament));

// A soft wash (a faint filled shape) can sit behind text; lines and solid marks cannot, they cut through the letters.
// A glow fades out to nothing, so it is a wash at any strength.
const isWash = (piece) => !(Number(piece.borderWidth) > 0) && ((piece.opacity ?? 1) < 0.2 || piece.shape === 'glow');
const MARGIN = 6;
const overlaps = (a, b) => a.x < b.x + b.width + MARGIN && b.x < a.x + a.width + MARGIN
  && a.y < b.y + b.height + MARGIN && b.y < a.y + a.height + MARGIN;

/**
 * The theme's ornaments without the lines and marks that would run across the slide's content.
 * A decoration is meant to sit under the content: a text box is transparent, so a line under it would still
 * show through the words. Such a piece is left out (with the rest of its drawing), soft washes stay.
 */
export function ornamentsClearOf(pieces, elements) {
  const content = (elements || []).filter((element) => element && !element.ornament && element.role !== 'background'
    && !(Number(element.width) >= 900 && Number(element.height) >= 500));
  if (!content.length) return pieces;
  const blocked = (piece) => !isWash(piece) && content.some((element) => overlaps(piece, {
    x: Number(element.x) || 0, y: Number(element.y) || 0, width: Number(element.width) || 0, height: Number(element.height) || 0,
  }));
  const hiddenGroups = new Set(pieces.filter((piece) => piece.group && blocked(piece)).map((piece) => piece.group));
  return pieces.filter((piece) => (piece.group ? !hiddenGroups.has(piece.group) : !blocked(piece)));
}
