// Decoration the AI composes for a generated template: it picks motifs from this library (a coffee bean, a
// gear, a book...), where they go, how many and how big; `composeDecor` lays them out. Every motif is one solid
// outline in a 0..100 box, written with M, L, C and Z only and without holes, so the editor, the PPTX export
// and "adopt the decoration" all draw it the same way.
//
// Small motifs only go in the slide margins (every layout keeps its content within x 64-896, y 32-500), so
// they are drawn solid and are never cleared off the text; the large background motifs are faint washes,
// which may sit behind text.

const fmt = (value) => Number(value.toFixed(1));
const polygon = (points) => `M${points.map(([x, y]) => `${fmt(x)} ${fmt(y)}`).join(' L')} Z`;
// A closed outline around the centre, the radius given per angle (0..1 of the half-size).
const radial = (count, radius, turn = -Math.PI / 2) => polygon(Array.from({ length: count }, (_, i) => {
  const angle = turn + (i * 2 * Math.PI) / count;
  const r = 50 * radius(i, angle);
  return [50 + r * Math.cos(angle), 50 + r * Math.sin(angle)];
}));
// A straight bar of width `w` between two points, `trim` short of each end (so it never overlaps a node).
const bar = (x1, y1, x2, y2, w, trim) => {
  const length = Math.hypot(x2 - x1, y2 - y1);
  const [ux, uy] = [(x2 - x1) / length, (y2 - y1) / length];
  const [nx, ny] = [-uy * (w / 2), ux * (w / 2)];
  const [ax, ay, bx, by] = [x1 + ux * trim, y1 + uy * trim, x2 - ux * trim, y2 - uy * trim];
  return polygon([[ax + nx, ay + ny], [bx + nx, by + ny], [bx - nx, by - ny], [ax - nx, ay - ny]]);
};
// A ruler: a bar with notches along its top edge.
const ruler = () => {
  const top = [];
  for (let x = 0; x <= 100; x += 10) top.push([x, 30], [x, x % 20 ? 40 : 48], [Math.min(100, x + 2), x % 20 ? 40 : 48], [Math.min(100, x + 2), 30]);
  return polygon([[0, 70], ...top.slice(0, -2), [100, 30], [100, 70]]);
};
const circle = (cx, cy, r) => {
  const k = 0.5523 * r;
  return `M${fmt(cx)} ${fmt(cy - r)} C${fmt(cx + k)} ${fmt(cy - r)} ${fmt(cx + r)} ${fmt(cy - k)} ${fmt(cx + r)} ${fmt(cy)} `
    + `C${fmt(cx + r)} ${fmt(cy + k)} ${fmt(cx + k)} ${fmt(cy + r)} ${fmt(cx)} ${fmt(cy + r)} `
    + `C${fmt(cx - k)} ${fmt(cy + r)} ${fmt(cx - r)} ${fmt(cy + k)} ${fmt(cx - r)} ${fmt(cy)} `
    + `C${fmt(cx - r)} ${fmt(cy - k)} ${fmt(cx - k)} ${fmt(cy - r)} ${fmt(cx)} ${fmt(cy - r)} Z`;
};

// Indices are stored in theme codes (one base-62 character each: 0-9, a-z, A-Z): new motifs only ever go at the end,
// 62 at most. A third entry { outline: true } marks a motif drawn as lines rather than filled.
export const MOTIFS = [
  ['circle', circle(50, 50, 50)],
  ['star', radial(10, (i) => (i % 2 ? 0.42 : 1))],
  ['sparkle', radial(8, (i) => (i % 2 ? 0.24 : 1))],
  ['hexagon', radial(6, () => 1, 0)],
  ['diamond', radial(4, () => 1)],
  ['triangle', radial(3, () => 1)],
  ['plus', 'M36 0 L64 0 L64 36 L100 36 L100 64 L64 64 L64 100 L36 100 L36 64 L0 64 L0 36 L36 36 Z'],
  ['leaf', 'M50 0 C82 22 90 62 50 100 C10 62 18 22 50 0 Z'],
  ['drop', 'M50 0 C70 30 90 50 90 68 C90 88 72 100 50 100 C28 100 10 88 10 68 C10 50 30 30 50 0 Z'],
  ['heart', 'M50 96 C20 74 0 56 0 32 C0 14 14 2 30 2 C40 2 47 8 50 16 C53 8 60 2 70 2 C86 2 100 14 100 32 C100 56 80 74 50 96 Z'],
  ['bean', 'M50 2 C78 2 90 26 90 50 C90 76 76 98 50 98 C24 98 10 76 10 50 C10 26 22 2 50 2 Z'],
  ['gear', radial(32, (i) => (i % 4 < 2 ? 1 : 0.76))],
  ['sun', radial(24, (i) => (i % 2 ? 0.72 : 1))],
  ['flower', radial(60, (_, angle) => 0.55 + 0.45 * Math.abs(Math.cos(2.5 * angle)))],
  ['cloud', 'M25 80 C8 80 2 64 12 54 C6 38 22 26 36 32 C42 16 64 14 72 30 C88 28 98 44 92 58 C100 70 92 80 80 80 Z'],
  ['book', 'M50 22 C38 12 20 10 4 14 L4 86 C20 82 38 84 50 94 C62 84 80 82 96 86 L96 14 C80 10 62 12 50 22 Z'],
  ['note', 'M40 6 L80 18 L80 34 L48 25 L48 76 C48 89 36 98 24 96 C12 94 6 84 12 76 C18 67 30 64 40 68 Z'],
  ['bolt', 'M58 0 L18 56 L46 56 L38 100 L82 40 L54 40 Z'],
  ['chevron', 'M0 20 L50 60 L100 20 L100 45 L50 85 L0 45 Z'],
  ['arrow', 'M0 38 L60 38 L60 14 L100 50 L60 86 L60 62 L0 62 Z'],
  ['wave', 'M0 40 C17 20 33 20 50 40 C67 60 83 60 100 40 L100 64 C83 84 67 84 50 64 C33 44 17 44 0 64 Z'],
  ['mountain', 'M0 100 L30 30 L45 55 L65 15 L100 100 Z'],
  ['tree', 'M50 0 L88 62 L58 62 L58 100 L42 100 L42 62 L12 62 Z'],
  ['molecule', `${circle(50, 20, 18)} ${circle(20, 76, 18)} ${circle(80, 76, 18)}`],
  ['cup', 'M10 20 L74 20 L68 84 C67 92 60 98 52 98 L32 98 C24 98 17 92 16 84 Z M78 32 C94 32 98 44 96 54 C94 64 84 68 72 66 L73 58 C82 58 88 54 88 48 C88 42 84 40 77 40 Z'],
  ['pencil', 'M10 90 L18 66 L72 12 L88 28 L34 82 Z'],
  ['quarter', 'M0 100 C0 44.8 44.8 0 100 0 L100 100 Z'],
  ['pill', 'M25 30 L75 30 C88 30 98 40 98 50 C98 60 88 70 75 70 L25 70 C12 70 2 60 2 50 C2 40 12 30 25 30 Z'],
  ['bubble', 'M10 10 L90 10 L90 70 L45 70 L22 92 L28 70 L10 70 Z'],
  ['zigzag', 'M0 50 L12.5 30 L25 50 L37.5 30 L50 50 L62.5 30 L75 50 L87.5 30 L100 50 L100 66 L87.5 46 L75 66 L62.5 46 L50 66 L37.5 46 L25 66 L12.5 46 L0 66 Z'],
  ['blob', 'M54 3 C80 6 99 26 96 52 C93 80 70 99 44 96 C18 93 1 72 4 46 C7 20 30 0 54 3 Z'],
  ['flask', 'M38 0 L62 0 L62 8 L58 8 L58 38 L92 90 C96 96 92 100 86 100 L14 100 C8 100 4 96 8 90 L42 38 L42 8 L38 8 Z'],
  ['chart', 'M6 60 L26 60 L26 100 L6 100 Z M40 30 L60 30 L60 100 L40 100 Z M74 0 L94 0 L94 100 L74 100 Z'],
  ['shield', 'M50 0 L92 14 L92 48 C92 74 74 92 50 100 C26 92 8 74 8 48 L8 14 Z'],
  ['crown', 'M4 30 L28 52 L50 14 L72 52 L96 30 L86 86 L14 86 Z'],
  ['paw', `${circle(50, 70, 24)} ${circle(18, 40, 11)} ${circle(38, 18, 11)} ${circle(62, 18, 11)} ${circle(82, 40, 11)}`],
  ['pi', 'M8 14 L92 14 L92 30 L74 30 L74 92 L58 92 L58 30 L42 30 L40 70 C39 84 30 92 16 92 L14 78 C22 78 25 74 26 66 L28 30 L8 30 Z'],
  ['sigma', 'M10 6 L90 6 L90 26 L76 26 L76 20 L36 20 L62 50 L36 80 L76 80 L76 74 L90 74 L90 94 L10 94 L10 86 L42 50 L10 14 Z'],
  ['ruler', ruler()],
  ['network', [circle(18, 24, 14), circle(82, 20, 14), circle(50, 80, 14), bar(18, 24, 82, 20, 6, 15), bar(18, 24, 50, 80, 6, 15), bar(82, 20, 50, 80, 6, 15)].join(' ')],
  ['atom', 'M50 6 C62 6 62 94 50 94 C38 94 38 6 50 6 Z M12 28 C18 18 94 62 88 72 C82 82 6 38 12 28 Z M88 28 C94 38 18 82 12 72 C6 62 82 18 88 28 Z', { outline: true }],
  ['bulb', 'M50 0 C74 0 90 18 90 40 C90 56 80 64 72 74 L72 82 L28 82 L28 74 C20 64 10 56 10 40 C10 18 26 0 50 0 Z M30 86 L70 86 L70 92 L30 92 Z M36 95 L64 95 L64 100 L36 100 Z'],
  ['dna', 'M30 0 C30 25 70 25 70 50 C70 75 30 75 30 100 M70 0 C70 25 30 25 30 50 C30 75 70 75 70 100 M38 12 L62 12 M38 38 L62 38 M38 62 L62 62 M38 88 L62 88', { outline: true }],
  ['cell', 'M54 3 C80 6 99 26 96 52 C93 80 70 99 44 96 C18 93 1 72 4 46 C7 20 30 0 54 3 Z M56 36 C66 36 72 42 72 50 C72 58 66 64 56 64 C46 64 40 58 40 50 C40 42 46 36 56 36 Z', { outline: true }],
  ['globe', `${circle(50, 50, 48)} M2 50 L98 50 M50 2 C30 20 30 80 50 98 M50 2 C70 20 70 80 50 98`, { outline: true }],
  ['pin', 'M50 0 C72 0 88 16 88 38 C88 62 60 84 50 100 C40 84 12 62 12 38 C12 16 28 0 50 0 Z'],
  ['code', 'M30 20 L6 50 L30 80 M70 20 L94 50 L70 80 M58 10 L42 90', { outline: true }],
  ['database', 'M10 14 C10 4 90 4 90 14 L90 30 C90 40 10 40 10 30 Z M10 38 C30 46 70 46 90 38 L90 60 C90 70 10 70 10 60 Z M10 68 C30 76 70 76 90 68 L90 88 C90 98 10 98 10 88 Z'],
  ['server', 'M6 4 L94 4 L94 28 L6 28 Z M6 38 L94 38 L94 62 L6 62 Z M6 72 L94 72 L94 96 L6 96 Z'],
  ['gradcap', 'M50 10 L100 34 L50 58 L0 34 Z M22 48 L22 70 C34 82 66 82 78 70 L78 48 L50 62 Z'],
  ['person', `${circle(50, 22, 18)} M14 100 C14 66 30 50 50 50 C70 50 86 66 86 100 Z`],
  ['clock', `${circle(50, 50, 46)} M50 18 L50 50 L72 62`, { outline: true }],
  ['car', 'M8 58 L18 34 C20 28 26 24 32 24 L68 24 C74 24 80 28 82 34 L92 58 L92 70 L8 70 Z M18 80 C18 74 22 71 28 71 C34 71 38 74 38 80 C38 86 34 90 28 90 C22 90 18 86 18 80 Z M62 80 C62 74 66 71 72 71 C78 71 82 74 82 80 C82 86 78 90 72 90 C66 90 62 86 62 80 Z'],
  ['plane', 'M50 0 C56 0 58 8 58 16 L58 38 L98 60 L98 70 L58 58 L58 82 L70 92 L70 98 L50 92 L30 98 L30 92 L42 82 L42 58 L2 70 L2 60 L42 38 L42 16 C42 8 44 0 50 0 Z'],
  ['ball', `${circle(50, 50, 46)} ${radial(5, () => 0.32)} M50 34 L50 4 M65 45 L94 36 M60 63 L77 88 M40 63 L23 88 M35 45 L6 36`, { outline: true }],
  ['trophy', 'M24 4 L76 4 L76 30 C76 48 64 60 54 62 L54 76 L70 76 L70 90 L30 90 L30 76 L46 76 L46 62 C36 60 24 48 24 30 Z M80 10 L96 10 C96 30 90 40 80 42 L80 34 C86 32 88 26 88 18 L80 18 Z M20 10 L4 10 C4 30 10 40 20 42 L20 34 C14 32 12 26 12 18 L20 18 Z'],
  ['wheat', 'M50 100 L50 8 M50 22 C60 16 66 20 72 10 M50 22 C40 16 34 20 28 10 M50 42 C60 36 66 40 72 30 M50 42 C40 36 34 40 28 30 M50 62 C60 56 66 60 72 50 M50 62 C40 56 34 60 28 50', { outline: true }],
  ['fish', 'M2 50 C20 20 60 18 78 44 L98 26 L98 74 L78 56 C60 82 20 80 2 50 Z'],
  ['lantern', 'M40 0 L60 0 L60 8 L40 8 Z M20 14 L80 14 C96 30 96 70 80 86 L20 86 C4 70 4 30 20 14 Z M44 90 L56 90 L56 100 L44 100 Z'],
  ['apple', 'M50 26 C60 18 84 16 92 38 C100 62 80 98 62 96 C56 96 54 92 50 92 C46 92 44 96 38 96 C20 98 0 62 8 38 C16 16 40 18 50 26 Z M52 22 C52 12 58 4 66 2 L68 6 C62 8 58 14 58 22 Z'],
];
const OUTLINED = new Set(MOTIFS.filter(([, , style]) => style?.outline).map(([name]) => name));
export const MOTIF_NAMES = MOTIFS.map(([name]) => name);
const motifIndex = (name) => MOTIF_NAMES.indexOf(name);

export const PLACEMENTS = ['corners', 'sides', 'top-bottom', 'scattered', 'one-corner'];
export const DENSITIES = ['sparse', 'medium', 'dense'];
export const SCALES = ['small', 'medium', 'large'];

// Motifs that suit each topic family of generatedTheme.js, and the mix used when the subject is unknown.
export const FAMILY_MOTIFS = {
  coffee: ['bean', 'cup', 'leaf', 'circle'],
  math: ['pi', 'sigma', 'ruler', 'network', 'chart'],
  physics: ['atom', 'bulb', 'bolt', 'sun'],
  biology: ['dna', 'cell', 'leaf', 'flask'],
  cloud: ['server', 'database', 'cloud', 'code', 'network'],
  farming: ['wheat', 'fish', 'leaf', 'sun', 'tree'],
  geography: ['globe', 'pin', 'mountain', 'wave'],
  sport: ['ball', 'trophy', 'star', 'bolt'],
  food: ['heart', 'leaf', 'circle', 'star'],
  ocean: ['wave', 'drop', 'circle', 'bubble'],
  nature: ['leaf', 'tree', 'mountain', 'flower', 'drop'],
  animals: ['paw', 'leaf', 'heart'],
  space: ['star', 'sparkle', 'circle'],
  tech: ['code', 'hexagon', 'network', 'bolt', 'chevron'],
  transport: ['car', 'plane', 'arrow', 'chevron'],
  industry: ['gear', 'hexagon', 'bolt'],
  finance: ['chart', 'arrow', 'diamond', 'circle'],
  business: ['chart', 'arrow', 'chevron', 'diamond'],
  law: ['shield', 'book', 'crown'],
  health: ['plus', 'heart', 'drop', 'pill', 'person'],
  education: ['book', 'pencil', 'gradcap', 'bulb', 'star'],
  skills: ['person', 'bubble', 'clock', 'arrow', 'sparkle'],
  history: ['crown', 'book', 'globe', 'shield'],
  arts: ['note', 'star', 'sparkle', 'flower'],
  design: ['pencil', 'hexagon', 'quarter', 'pill'],
  travel: ['plane', 'pin', 'mountain', 'sun', 'cloud'],
  fashion: ['heart', 'flower', 'sparkle', 'diamond'],
  energy: ['bolt', 'sun', 'trophy', 'zigzag'],
  safety: ['shield', 'plus', 'triangle'],
  kids: ['star', 'apple', 'cloud', 'lantern', 'heart', 'pencil'],
};
const ANY_MOTIFS = ['circle', 'star', 'triangle', 'hexagon', 'sparkle', 'diamond', 'quarter', 'pill', 'wave', 'zigzag', 'chevron', 'plus'];
// Motifs that read well as a large faint shape behind the content.
const WASHABLE = new Set(['circle', 'blob', 'quarter', 'hexagon', 'flower', 'gear', 'wave', 'mountain', 'cloud', 'leaf', 'sun', 'star', 'heart', 'bean', 'drop', 'shield']);

// One character per motif: 0-9 and a-z (the first 36, as codes made before) then A-Z.
const DIGITS = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ';
const toChar = (index) => DIGITS[index];
const fromChar = (char) => DIGITS.indexOf(char);
const b36 = (value) => Number(value).toString(36);
const RECIPE = /^([0-9a-zA-Z]{1,3})-([0-9a-zA-Z])([0-4])([0-2])([0-2])-([0-9a-z]{1,7})$/;

/** A decoration recipe as stored in a theme code: motifs, background motif, placement, density, scale, seed. */
export function encodeRecipe({ motifs, wash, placement, density, scale, seed }) {
  const picked = [...new Set((motifs || []).map(motifIndex).filter((index) => index >= 0))].slice(0, 3);
  const motifPart = (picked.length ? picked : [0]).map(toChar).join('');
  const washIndex = Math.max(0, motifIndex(wash));
  const p = Math.max(0, PLACEMENTS.indexOf(placement));
  const d = Math.max(0, DENSITIES.indexOf(density));
  const s = Math.max(0, SCALES.indexOf(scale));
  return `${motifPart}-${toChar(washIndex)}${p}${d}${s}-${b36((seed >>> 0) % 78364164096)}`;
}

export function decodeRecipe(text) {
  const match = RECIPE.exec(String(text || ''));
  if (!match) return null;
  const motifs = [...match[1]].map(fromChar).filter((index) => index >= 0 && index < MOTIFS.length);
  const wash = fromChar(match[2]);
  if (!motifs.length || wash >= MOTIFS.length) return null;
  return {
    motifs: motifs.map((index) => MOTIF_NAMES[index]),
    wash: MOTIF_NAMES[wash],
    placement: PLACEMENTS[Number(match[3])],
    density: DENSITIES[Number(match[4])],
    scale: SCALES[Number(match[5])],
    seed: parseInt(match[6], 36),
  };
}

/**
 * A recipe for a subject when the AI gave none (or a re-roll): motifs that suit the topic family, the rest drawn
 * from `rng`. `preferred` (the AI's choices) win where they are valid.
 */
export function recipeFor(familyId, rng, preferred = {}) {
  const pool = FAMILY_MOTIFS[familyId] || ANY_MOTIFS;
  const valid = (preferred.motifs || []).filter((name) => MOTIF_NAMES.includes(name));
  const motifs = valid.length ? valid.slice(0, 3) : [...pool].sort(() => rng() - 0.5).slice(0, 2 + Math.floor(rng() * 2));
  // The large background motif is one of the chosen motifs when one of them suits that; only otherwise the topic's.
  const own = motifs.filter((name) => WASHABLE.has(name) && !OUTLINED.has(name));
  const washPool = own.length ? own : pool.filter((name) => WASHABLE.has(name));
  const wash = MOTIF_NAMES.includes(preferred.wash) ? preferred.wash
    : (washPool.length ? washPool[Math.floor(rng() * washPool.length)] : 'circle');
  const pick = (list, value) => (list.includes(value) ? value : list[Math.floor(rng() * list.length)]);
  return {
    motifs,
    wash,
    placement: pick(PLACEMENTS, preferred.placement),
    density: pick(DENSITIES, preferred.density),
    scale: pick(SCALES, preferred.scale),
    seed: Math.floor(rng() * 2 ** 31),
  };
}

function seeded(seed) {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// The margins small motifs may use (a motif's whole box stays inside one of them).
const LEFT = { x0: 4, x1: 52, y0: 4, y1: 536 };
const RIGHT = { x0: 910, x1: 956, y0: 4, y1: 536 };
const TOP = { x0: 4, x1: 956, y0: 2, y1: 24 };
const BOTTOM = { x0: 4, x1: 956, y0: 508, y1: 538 };
const part = (zone, change) => ({ ...zone, ...change });
const CORNER_ZONES = {
  tl: [part(LEFT, { y1: 200 }), part(TOP, { x1: 300 })],
  tr: [part(RIGHT, { y1: 200 }), part(TOP, { x0: 660 })],
  bl: [part(LEFT, { y0: 340 }), part(BOTTOM, { x1: 300 })],
  br: [part(RIGHT, { y0: 340 }), part(BOTTOM, { x0: 660 })],
};
const OPPOSITE = { tl: 'br', tr: 'bl', bl: 'tr', br: 'tl' };

function zonesFor(placement, rng) {
  switch (placement) {
    case 'sides': return { zones: [LEFT, RIGHT], washCorner: rng() < 0.5 ? 'br' : 'tl' };
    case 'top-bottom': return { zones: [TOP, BOTTOM], washCorner: rng() < 0.5 ? 'br' : 'bl' };
    case 'scattered': return { zones: [LEFT, RIGHT, TOP, BOTTOM], washCorner: ['tl', 'tr', 'bl', 'br'][Math.floor(rng() * 4)] };
    case 'one-corner': {
      const corner = ['tl', 'tr', 'bl', 'br'][Math.floor(rng() * 4)];
      return { zones: CORNER_ZONES[corner], washCorner: corner };
    }
    default: {
      const pair = rng() < 0.5 ? ['tl', 'br'] : ['tr', 'bl'];
      return { zones: [...CORNER_ZONES[pair[0]], ...CORNER_ZONES[pair[1]]], washCorner: pair[1] };
    }
  }
}

/**
 * The decoration a recipe describes, as plain shape specs ({ path, box, fill, opacity, outline }) in slide pixels;
 * an `outline` motif is drawn with lines in the `fill` colour.
 * `colors` is { primary, accent, dark }. The same recipe always gives the same layout.
 */
export function composeDecor(recipe, { primary, accent, dark }) {
  if (!recipe) return [];
  const rng = seeded(recipe.seed);
  const paths = recipe.motifs.map((name) => MOTIFS[motifIndex(name)]).filter(Boolean)
    .map(([name, path]) => ({ path, outline: OUTLINED.has(name) }));
  if (!paths.length) return [];
  const out = [];

  // One or two large faint motifs in a corner, half off the slide.
  const { zones, washCorner } = zonesFor(recipe.placement, rng);
  const washFill = (name) => (MOTIFS[motifIndex(name)] && !OUTLINED.has(name) ? MOTIFS[motifIndex(name)][1] : null);
  const washPath = washFill(recipe.wash) || paths.find((motif) => !motif.outline)?.path || MOTIFS[0][1];
  const big = 250 + Math.floor(rng() * 110);
  const at = (corner, size) => ({
    x: corner.endsWith('l') ? -size * 0.38 : 960 - size * 0.62,
    y: corner.startsWith('t') ? -size * 0.38 : 540 - size * 0.62,
  });
  out.push({ path: washPath, box: { ...at(washCorner, big), width: big, height: big, rotation: Math.round((rng() - 0.5) * 40) },
    fill: primary, opacity: dark ? 0.13 + rng() * 0.05 : 0.09 + rng() * 0.05 });
  if (rng() < 0.6) {
    const small = Math.round(big * 0.55);
    out.push({ path: washPath, box: { ...at(OPPOSITE[washCorner], small), width: small, height: small, rotation: Math.round((rng() - 0.5) * 40) },
      fill: accent, opacity: dark ? 0.11 + rng() * 0.05 : 0.08 + rng() * 0.05 });
  }

  // Small solid motifs in the margins, never touching each other.
  const want = [6, 11, 18][Math.max(0, DENSITIES.indexOf(recipe.density))];
  const [lo, hi] = [[10, 18], [16, 28], [24, 44]][Math.max(0, SCALES.indexOf(recipe.scale))];
  const area = (zone) => (zone.x1 - zone.x0) * (zone.y1 - zone.y0);
  const total = zones.reduce((sum, zone) => sum + area(zone), 0);
  const placed = [];
  for (let attempt = 0; attempt < want * 25 && placed.length < want; attempt += 1) {
    let roll = rng() * total;
    const zone = zones.find((candidate) => (roll -= area(candidate)) <= 0) || zones[zones.length - 1];
    const room = Math.min(zone.x1 - zone.x0, zone.y1 - zone.y0);
    const size = Math.min(room, lo + rng() * (hi - lo));
    if (size < 8) continue;
    const box = {
      x: zone.x0 + rng() * (zone.x1 - zone.x0 - size),
      y: zone.y0 + rng() * (zone.y1 - zone.y0 - size),
      width: size,
      height: size,
    };
    const clash = placed.some((other) => box.x < other.x + other.width + 6 && other.x < box.x + box.width + 6
      && box.y < other.y + other.height + 6 && other.y < box.y + box.height + 6);
    if (clash) continue;
    placed.push(box);
    const motif = paths[Math.floor(rng() * paths.length)];
    out.push({
      path: motif.path,
      outline: motif.outline,
      box: { ...box, rotation: Math.round((rng() - 0.5) * 40) },
      fill: rng() < 0.55 ? accent : primary,
      opacity: dark ? 0.8 + rng() * 0.2 : 0.7 + rng() * 0.3,
    });
  }
  return out;
}
