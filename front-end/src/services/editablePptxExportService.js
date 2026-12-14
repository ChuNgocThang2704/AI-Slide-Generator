import PptxGenJS from 'pptxgenjs';
import { mathToText } from '../utils/mathHtml';
import JSZip from 'jszip';
import { projectService } from './documentService';
import { createElementsFromSlide } from '../utils/slideElements';
import { resolveShape } from '../utils/shapeLibrary';
import { iconToPng } from '../utils/rasterize';
import { artImageToPng, dotsToPng } from '../utils/exportGraphics';
import { hasOwnOrnaments, ornamentsClearOf, themeOrnaments } from '../utils/themeOrnaments';
import { isBackdrop } from '../utils/templateArt';
import { ICON_COMPONENTS } from '../components/slides/iconMap';
import { buildGeneratedTheme, isGeneratedTheme, withGeneratedThemes } from '../utils/generatedTheme';
import { fitTextToBox } from '../utils/textFit';
import { chartValueFormat, normalizeChartUnits } from '../utils/chartValues';

const PX_PER_INCH = 72;
const SLIDE_W = 13.333333;
const SLIDE_H = 7.5;

const BASE_THEMES = {
  'soft-blue': { bg: 'F8FBFF', accent: '3B96D2', text: '0B2E4A', textSub: '4A6A85', surface: 'EAF4FC' },
  'royal-purple': { bg: '0B0518', accent: 'ED7D31', text: 'FFFFFF', textSub: 'C0A8E0', surface: '241336' },
  'clean-white': { bg: 'FFFFFF', accent: '4F46E5', text: '1A1A1A', textSub: '555555', surface: 'F5F5F5' },
  'modern-dark': { bg: '0D0D1A', accent: 'FF6584', text: 'FFFFFF', textSub: 'C7C7D8', surface: '24243B' },
  'playful-yellow': { bg: 'FFFCF0', accent: '8B5CF6', text: '2E1E0A', textSub: '654A22', surface: 'FFF4D6' },
  'gradient-border': { bg: 'F8FAFC', accent: '38BDF8', text: '0F172A', textSub: '475569', surface: 'F1F5F9' },
  'blue-planet': { bg: '02001A', accent: '4FACFE', text: 'FFFFFF', textSub: 'C8D3FF', surface: '11164A' },
  'nature-green': { bg: '0A2318', accent: '2ECC71', text: 'E8F5E2', textSub: 'BFD9B8', surface: '173B2A' },
  'tech-purple': { bg: '0A0015', accent: 'E056FD', text: 'FFFFFF', textSub: 'D9B8E8', surface: '1E0A2E' },
  'ocean-teal': { bg: 'F0FDFA', accent: '14B8A6', text: '083344', textSub: '3F6B73', surface: 'E6F7F5' },
  'editorial-paper': { bg: 'F6EFE3', accent: 'C2410C', text: '2B1D12', textSub: '6B5646', surface: 'EFE4D0' },
  'midnight-gold': { bg: '0B0F1A', accent: 'F5C542', text: 'F8F5E6', textSub: 'C9C6B6', surface: '1A2138' },
};

const THEMES = withGeneratedThemes(BASE_THEMES, (built) => built.exportPalette);

const cleanColor = (value, fallback = '000000') => {
  const match = String(value || '').match(/[0-9a-f]{6}/i);
  return match ? match[0].toUpperCase() : fallback;
};

// The editor's chart palette (StructuredVisual.jsx), so series keep the colours they have on screen.
const CHART_COLORS = ['14B8A6', '6366F1', 'F59E0B', 'EC4899', '22C55E', '38BDF8', 'F97316', 'A855F7'];

// `top` laid over `bottom` at `alpha`, both as six hex digits: how a translucent fill looks on the slide.
const blend = (top, bottom, alpha) => {
  const channels = (hex) => [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const a = channels(cleanColor(top));
  const b = channels(cleanColor(bottom, 'FFFFFF'));
  return a.map((value, i) => Math.round(value * alpha + b[i] * (1 - alpha)).toString(16).padStart(2, '0')).join('').toUpperCase();
};

// The canvas loads its fonts from the web; the machine that opens the file usually has none of
// them, and the substitute PowerPoint picks runs wider than the boxes. Those are exported as the
// closest font every machine has; any other font (one from an uploaded template) is kept.
const WEB_SERIF_FONTS = /^(playfair display|merriweather|lora)$/i;
const WEB_SANS_FONTS = /^(inter|nunito|plus jakarta sans|space grotesk|exo 2|saira|baloo 2|be vietnam pro|quicksand|dancing script|montserrat|poppins|roboto|open sans|lato|raleway|oswald|dm sans|system-ui|sans-serif)$/i;
const cleanFont = (value) => {
  const name = String(value || '').split(',')[0].replace(/["']/g, '').trim();
  if (WEB_SERIF_FONTS.test(name) || name === 'serif') return 'Times New Roman';
  if (name === 'monospace') return 'Consolas';
  return !name || WEB_SANS_FONTS.test(name) ? 'Arial' : name;
};
const toInches = (value) => Math.max(0, Number(value) || 0) / PX_PER_INCH;
const safeFileName = (value) => String(value || 'presentation')
  .replace(/[\\/:*?"<>|]+/g, '')
  .replace(/\s+/g, '_')
  .slice(0, 80) || 'presentation';

const blobToDataUrl = (blob) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result);
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(blob);
});

// An SVG path in the 0..100 box (M, L, C, Q, Z) as pptxgenjs custom-geometry points, in inches.
function pathToPoints(d, w, h) {
  const tokens = String(d).match(/[MLCQZ]|-?\d*\.?\d+/gi) || [];
  const sx = w / 100;
  const sy = h / 100;
  const points = [];
  let i = 0;
  const num = () => Number(tokens[i++]);
  let command = '';
  while (i < tokens.length) {
    if (/[MLCQZ]/i.test(tokens[i])) command = tokens[i++].toUpperCase();
    if (command === 'Z') { points.push({ close: true }); continue; }
    if (command === 'M' || command === 'L') {
      points.push({ x: num() * sx, y: num() * sy, ...(command === 'M' ? { moveTo: true } : {}) });
    } else if (command === 'C') {
      const [x1, y1, x2, y2, x, y] = [num(), num(), num(), num(), num(), num()];
      points.push({ x: x * sx, y: y * sy, curve: { type: 'cubic', x1: x1 * sx, y1: y1 * sy, x2: x2 * sx, y2: y2 * sy } });
    } else if (command === 'Q') {
      const [x1, y1, x, y] = [num(), num(), num(), num()];
      points.push({ x: x * sx, y: y * sy, curve: { type: 'quadratic', x1: x1 * sx, y1: y1 * sy } });
    } else {
      i += 1;
    }
  }
  return points.filter((point) => point.close || Number.isFinite(point.x));
}

function htmlText(value) {
  const holder = document.createElement('div');
  holder.innerHTML = String(value || '');
  return mathToText((holder.innerText || holder.textContent || '').replace(/\u00a0/g, ' ').trim());
}

// A CSS colour (hex or rgb()) as the six hex digits PowerPoint wants, or null.
function cssHex(value) {
  const text = String(value || '').trim();
  const hex = text.match(/^#([0-9a-f]{6})$/i);
  if (hex) return hex[1].toUpperCase();
  const short = text.match(/^#([0-9a-f]{3})$/i);
  if (short) return short[1].split('').map((c) => c + c).join('').toUpperCase();
  const rgb = text.match(/^rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/i);
  if (rgb) return rgb.slice(1, 4).map((n) => Number(n).toString(16).padStart(2, '0')).join('').toUpperCase();
  return null;
}

// What an inline element adds to the formatting of the text inside it.
function inlineFormat(node, format) {
  const next = { ...format };
  const tag = node.tagName;
  if (tag === 'STRONG' || tag === 'B') next.bold = true;
  if (tag === 'EM' || tag === 'I') next.italic = true;
  if (tag === 'U') next.underline = true;
  const css = node.style;
  if (css) {
    if (css.color && cssHex(css.color)) next.color = cssHex(css.color);
    if (css.fontSize && /px$/.test(css.fontSize)) next.fontSize = Math.max(5, parseFloat(css.fontSize));
    if (css.fontFamily) next.fontFace = cleanFont(css.fontFamily);
    if (css.letterSpacing && /px$/.test(css.letterSpacing)) next.charSpacing = parseFloat(css.letterSpacing);
    if (css.fontWeight) next.bold = Number(css.fontWeight) >= 600 || css.fontWeight === 'bold';
    if (css.fontStyle === 'italic') next.italic = true;
    if ((css.textDecoration || '').includes('underline')) next.underline = true;
  }
  return next;
}

function inlineRuns(node, format, runs) {
  node.childNodes.forEach((child) => {
    if (child.nodeType === 3) {
      // Công thức LaTeX ($...$) thành chữ Unicode: PowerPoint không dựng được LaTeX.
      const text = mathToText(child.textContent.replace(/\u00a0/g, ' ').replace(/[\r\n]+/g, ' '));
      if (text) runs.push({ text, format });
    } else if (child.nodeType === 1) {
      if (child.tagName === 'UL' || child.tagName === 'OL') return;
      if (child.tagName === 'BR') runs.push({ text: '', format, lineBreak: true });
      else inlineRuns(child, inlineFormat(child, format), runs);
    }
  });
}

// The text of a box as PowerPoint paragraphs: one per block, one per list item, nested lists as
// levels with bullets or numbers, and every run with its own formatting.
// (Reading the box as one string glued paragraphs together, and pptxgenjs ignores `{ type: 'ul' }`.)
function textRuns(value) {
  const holder = document.createElement('div');
  holder.innerHTML = String(value || '');
  const paragraphs = [];
  const addParagraph = (node, extra) => {
    const runs = [];
    inlineRuns(node, inlineFormat(node, {}), runs);
    // A blank paragraph is a vertical gap in the file's text, so it stays, as a line holding a space.
    if (!runs.some((run) => run.text.trim())) runs.splice(0, runs.length, { text: ' ', format: {} });
    // A list item whose spacing needed a <p> of its own carries it there.
    const styled = node.tagName === 'LI' && node.firstElementChild?.tagName === 'P' ? node.firstElementChild : node;
    const css = styled.style || {};
    paragraphs.push({
      runs,
      align: css.textAlign || node.style?.textAlign || '',
      marginLeft: parseFloat(css.marginLeft) || 0,
      spaceBefore: parseFloat(css.marginTop) || 0,
      spaceAfter: parseFloat(css.marginBottom) || 0,
      ...extra,
    });
  };
  const walkList = (list, level) => {
    const ordered = list.tagName === 'OL';
    const plain = list.classList.contains('slide-plain');
    Array.from(list.children).forEach((item) => {
      if (item.tagName !== 'LI') return;
      addParagraph(item, {
        level,
        ...(plain ? {} : { bullet: ordered ? { type: 'number' } : { indent: 22 } }),
      });
      Array.from(item.children).forEach((nested) => {
        if (nested.tagName === 'UL' || nested.tagName === 'OL') walkList(nested, level + 1);
      });
    });
  };
  Array.from(holder.children).forEach((child) => {
    if (child.tagName === 'UL' || child.tagName === 'OL') walkList(child, 0);
    else addParagraph(child, { level: 0 });
  });
  if (!paragraphs.length) return htmlText(value);

  const out = [];
  paragraphs.forEach((paragraph, index) => {
    const last = index === paragraphs.length - 1;
    paragraph.runs.forEach((run, runIndex) => {
      const first = runIndex === 0;
      const options = {
        ...(run.format.bold ? { bold: true } : {}),
        ...(run.format.italic ? { italic: true } : {}),
        ...(run.format.underline ? { underline: true } : {}),
        ...(run.format.color ? { color: run.format.color } : {}),
        ...(run.format.fontSize ? { fontSize: run.format.fontSize } : {}),
        ...(run.format.fontFace ? { fontFace: run.format.fontFace } : {}),
        ...(run.format.charSpacing ? { charSpacing: run.format.charSpacing } : {}),
        ...(['center', 'right', 'justify'].includes(paragraph.align) ? { align: paragraph.align } : {}),
        // pptxgenjs has no left indent for plain text: a blank bullet with a hanging indent is one.
        ...(first && (paragraph.bullet || paragraph.marginLeft > 2)
          ? { bullet: paragraph.bullet || { characterCode: '0020', indent: Math.round(paragraph.marginLeft) } } : {}),
        ...(first && paragraph.spaceBefore ? { paraSpaceBefore: paragraph.spaceBefore } : {}),
        ...(first && paragraph.spaceAfter ? { paraSpaceAfter: paragraph.spaceAfter } : {}),
        ...(first && paragraph.level ? { indentLevel: paragraph.level } : {}),
        ...(run.lineBreak && !first ? { softBreakBefore: true } : {}),
        breakLine: runIndex === paragraph.runs.length - 1 && !last,
      };
      if (run.lineBreak) {
        out.push({ text: ' ', options: { ...options, softBreakBefore: true } });
      } else {
        out.push({ text: run.text, options });
      }
    });
  });
  return out;
}

async function imageData(projectId, element, cache) {
  const source = element.src || element.storageUrl;
  if (!source) return null;
  if (source.startsWith('data:')) return source;
  if (!cache.has(source)) {
    cache.set(source, projectService.getProjectImage(projectId, source).then(blobToDataUrl));
  }
  return cache.get(source);
}

// Shapes placed by the user (and template ornaments) become native PowerPoint shapes, so they
// stay editable there; icons have no native equivalent and go in as pictures.
async function addShapeElement(pptx, pptxSlide, element, activeTheme) {
  const { info, path: shapePath, dash, fill, borderColor, borderWidth, opacity } = resolveShape(element);
  const x = toInches(element.x);
  const y = toInches(element.y);
  const w = Math.max(0.01, toInches(element.width));
  const h = Math.max(0.01, toInches(element.height));
  const rotate = Number(element.rotation) || 0;
  const hasBorder = borderColor !== 'transparent' && borderWidth > 0;
  const transparency = Math.round((1 - opacity) * 100);

  if (info.kind === 'dots') {
    pptxSlide.addImage({ data: dotsToPng(fill, element.width, element.height), x, y, w, h, rotate, transparency });
    return;
  }
  if (info.kind === 'glow') {
    // A soft radial disc has no PowerPoint equivalent; a faint ellipse is the closest editable stand-in.
    pptxSlide.addShape(pptx.ShapeType.ellipse, {
      x, y, w, h, rotate,
      line: { color: 'FFFFFF', transparency: 100 },
      fill: { color: cleanColor(fill, activeTheme.bg), transparency: Math.round((1 - opacity * 0.45) * 100) },
    });
    return;
  }
  if (info.kind === 'path' && shapePath) {
    pptxSlide.addShape(pptx.ShapeType.custGeom, {
      x, y, w, h, rotate,
      points: pathToPoints(shapePath, w, h),
      line: hasBorder ? { color: cleanColor(borderColor), width: borderWidth, transparency, ...(dash ? { dashType: dash === 'dot' ? 'sysDot' : 'dash' } : {}) } : { color: 'FFFFFF', transparency: 100 },
      fill: fill === 'transparent' ? { color: 'FFFFFF', transparency: 100 } : { color: cleanColor(fill, activeTheme.bg), transparency },
    });
    return;
  }
  if (info.kind === 'polygon' && !info.pptx) {
    pptxSlide.addShape(pptx.ShapeType.custGeom, {
      x, y, w, h, rotate,
      points: [
        ...info.points.map(([px, py], index) => ({ x: (px / 100) * w, y: (py / 100) * h, moveTo: index === 0 })),
        { close: true },
      ],
      line: hasBorder ? { color: cleanColor(borderColor), width: borderWidth, transparency } : { color: 'FFFFFF', transparency: 100 },
      fill: fill === 'transparent' ? { color: 'FFFFFF', transparency: 100 } : { color: cleanColor(fill, activeTheme.bg), transparency },
    });
    return;
  }

  if (info.kind === 'line') {
    pptxSlide.addShape(pptx.ShapeType.line, {
      x, y: y + h / 2, w, h: 0, rotate,
      line: {
        color: cleanColor(hasBorder ? borderColor : fill, activeTheme.accent),
        width: Math.max(0.5, borderWidth || 4),
        transparency,
        ...(dash ? { dashType: dash === 'dot' ? 'sysDot' : 'dash' } : {}),
      },
    });
    return;
  }

  const noFill = fill === 'transparent';
  pptxSlide.addShape(pptx.ShapeType[info.pptx] || pptx.ShapeType.rect, {
    x, y, w, h, rotate,
    rectRadius: info.id === 'roundRect' ? Math.min(0.3, Math.min(w, h) * 0.14) : undefined,
    line: hasBorder
      ? { color: cleanColor(borderColor), width: borderWidth, transparency }
      : { color: 'FFFFFF', transparency: 100 },
    fill: noFill
      ? { color: 'FFFFFF', transparency: 100 }
      : { color: cleanColor(fill, activeTheme.bg), transparency },
  });
}

// A picture or plain shape from an uploaded template (crop, flip and rounding baked into the PNG).
async function addArtItem(pptx, pptxSlide, item, activeTheme) {
  const x = toInches(item.x);
  const y = toInches(item.y);
  const w = Math.max(0.01, toInches(item.width));
  const h = Math.max(0.01, toInches(item.height));
  const rotate = Number(item.rotation) || 0;
  const transparency = Math.round((1 - Math.min(1, Math.max(0, Number(item.opacity ?? 1)))) * 100);
  if (item.type === 'image') {
    const data = await artImageToPng(item, item.width, item.height);
    if (data) pptxSlide.addImage({ data, x, y, w, h, rotate, transparency });
    return;
  }
  if (item.style?.shape || item.style?.path) {
    // A template shape the editor knows (triangle, star, arrow, outline…) exports as that native shape.
    await addShapeElement(pptx, pptxSlide, {
      shape: item.style.path ? 'path' : item.style.shape, path: item.style.path, dash: item.style.dash, fill: item.fill, borderColor: item.borderColor, borderWidth: item.style.borderWidth,
      opacity: item.opacity ?? 1, x: item.x, y: item.y, width: item.width, height: item.height, rotation: item.rotation,
    }, activeTheme);
    return;
  }
  // Gradients cannot be a native fill; use the first colour they contain.
  const colour = String(item.fill || '').match(/#[0-9a-f]{6}/i)?.[0];
  if (!colour) return;
  const round = String(item.style?.borderRadius || '').includes('50%');
  pptxSlide.addShape(round ? pptx.ShapeType.ellipse : pptx.ShapeType.rect, {
    x, y, w, h, rotate,
    line: { color: 'FFFFFF', transparency: 100 },
    fill: { color: cleanColor(colour, activeTheme.bg), transparency: Math.max(transparency, 60) },
  });
}

async function addIconElement(pptxSlide, element) {
  const Icon = ICON_COMPONENTS[element.icon];
  if (!Icon) return;
  const data = await iconToPng(Icon, { color: element.color || '#6c63ff', strokeWidth: Number(element.strokeWidth) || 2 });
  pptxSlide.addImage({
    data,
    x: toInches(element.x),
    y: toInches(element.y),
    w: Math.max(0.1, toInches(element.width)),
    h: Math.max(0.1, toInches(element.height)),
    rotate: Number(element.rotation) || 0,
    transparency: Math.round((1 - Math.min(1, Math.max(0, Number(element.opacity ?? 1)))) * 100),
  });
}

// Title treatments are CSS pseudo-elements on the canvas; rebuild them as real
// shapes so the exported slide keeps the band/underline the text was designed on.
function addDecor(pptxSlide, element) {
  const accent = cleanColor(element.style?.['--decor-accent'], '');
  if (!element.decor || !accent) return;
  const x = toInches(element.x);
  const y = toInches(element.y);
  const w = Math.max(0.1, toInches(element.width));
  const h = Math.max(0.1, toInches(element.height));
  const fill = { color: accent };
  const line = { color: accent, width: 0 };
  if (element.decor === 'band') {
    pptxSlide.addShape('roundRect', { x, y, w, h, fill, line, rectRadius: 0.12 });
  } else if (element.decor === 'panel') {
    pptxSlide.addShape('rect', { x, y, w, h, fill, line });
  } else if (element.decor === 'underline') {
    pptxSlide.addShape('rect', { x: x + 0.05, y: y + h - 0.07, w: 0.9, h: 0.055, fill, line });
  } else if (element.decor === 'underline-center') {
    pptxSlide.addShape('rect', { x: x + (w - 0.9) / 2, y: y + h - 0.07, w: 0.9, h: 0.055, fill, line });
  } else if (element.decor === 'rule-left') {
    pptxSlide.addShape('rect', { x: x + 0.05, y: y + 0.08, w: 0.045, h: Math.max(0.1, h - 0.16), fill, line });
  }
}

// "3.6px 7.2px 3.6px 7.2px" (top right bottom left) as pptxgenjs's [left, right, bottom, top] points.
function boxMargin(padding) {
  const parts = String(padding || '').split(/\s+/).map((part) => parseFloat(part)).filter(Number.isFinite);
  if (!parts.length) return 0;
  const [top, right = top, bottom = top, left = right] = parts;
  return [left, right, bottom, top];
}

function boxLook(style) {
  const look = {};
  const fill = cssHex(style.background);
  if (fill) {
    const alpha = /rgba\(.*,\s*([0-9.]+)\)$/.exec(String(style.background));
    look.fill = { color: fill, ...(alpha ? { transparency: Math.round((1 - Number(alpha[1])) * 100) } : {}) };
  }
  const border = String(style.border || '').match(/^([\d.]+)px\s+(\w+)\s+(#[0-9a-f]{3,6})/i);
  if (border && cssHex(border[3])) {
    look.line = { color: cssHex(border[3]), width: Math.max(0.5, parseFloat(border[1])), ...(border[2] === 'dashed' ? { dashType: 'dash' } : {}) };
  }
  if (look.fill || look.line) {
    look.shape = style.borderRadius === '50%' ? 'ellipse' : parseFloat(style.borderRadius) > 0 ? 'roundRect' : 'rect';
    if (look.shape === 'roundRect') look.rectRadius = 0.12;
  }
  return look;
}

// The canvas pads a box for its title treatment (ElementCanvas.css .decor-*), so the text clears it.
function decorMargin(element, margin) {
  const [left, right, bottom, top] = Array.isArray(margin) ? margin : [margin, margin, margin, margin];
  if (element.decor === 'rule-left') return [Math.max(left, 22), right, bottom, top];
  if (element.decor === 'panel') return [Math.max(left, 44), Math.max(right, 44), bottom, top];
  if (element.decor === 'underline' || element.decor === 'underline-center') return [left, right, Math.max(bottom, 16), top];
  return margin;
}

// Card fill and outline as the canvas draws them (--card-bg / --card-border), flattened onto the slide.
function cardLook(themeId, theme) {
  const dark = parseInt(cleanColor(theme.bg, 'FFFFFF').slice(0, 2), 16) < 90;
  const vars = isGeneratedTheme(themeId) ? buildGeneratedTheme(themeId).cssVars : {};
  const flatten = (value, fallbackAlpha) => {
    const m = /rgba\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)[,\s/]+([0-9.]+)/.exec(String(value || ''));
    if (m) return blend([m[1], m[2], m[3]].map((n) => Number(n).toString(16).padStart(2, '0')).join(''), theme.bg, Number(m[4]));
    return blend(dark ? 'FFFFFF' : (theme.primary || theme.accent), theme.bg, fallbackAlpha);
  };
  return { fill: flatten(vars['--card-bg'], 0.06), border: flatten(vars['--card-border'], 0.2) };
}

// A list shown as cards (ul.slide-cards) becomes one rounded box per item on the canvas's grid:
// N columns, 14px gaps, 13px/16px padding, each row as tall as its tallest card.
function addCardList(pptxSlide, element, theme, themeId) {
  const style = element.style || {};
  const holder = document.createElement('div');
  holder.innerHTML = String(element.content || '');
  const list = holder.querySelector('ul.slide-cards');
  const items = list ? Array.from(list.children).filter((node) => node.tagName === 'LI') : [];
  if (!items.length) return false;
  // A closing's cards are numbered: a round badge in the accent and a 4px accent edge (ElementCanvas.css).
  const numbered = list.classList.contains('slide-takeaways');
  const columns = Math.max(1, Number(style['--slide-card-cols']) || 2);
  const gap = 14;
  const fontSize = Math.max(5, Number(style.fontSize) || 16);
  const lineHeight = Math.max(1, Number(style.lineHeight) || 1.4);
  const cardWidth = (Number(element.width) - gap * (columns - 1)) / columns;
  // Generous per-character width: PowerPoint may set the text in a wider fallback font, and a card
  // whose text runs past its bottom edge looks broken, while a little spare room does not.
  const badge = numbered ? fontSize * 1.7 : 0;
  const textInset = numbered ? 16 + fontSize * 2.45 : 16;
  const charsPerLine = Math.max(8, Math.floor((cardWidth - textInset - 18) / (fontSize * 0.56)));
  const heightOf = (item) => {
    const text = (item.textContent || '').replace(/\s+/g, ' ').trim();
    return Math.max((Math.ceil(text.length / charsPerLine) + 0.4) * fontSize * lineHeight + 26, badge + 28);
  };
  const accent = cleanColor(style['--takeaway-accent'] || theme.accent || theme.primary, '4F46E5');
  const onAccent = cleanColor(style['--takeaway-ink'], 'FFFFFF');
  const look = cardLook(themeId, theme);
  const rows = Math.ceil(items.length / columns);
  // The rows share the box's height when the text needs no more, as the grid fills it on the canvas.
  const roomPerRow = (Number(element.height) - gap * (rows - 1)) / rows;
  let top = Number(element.y);
  for (let start = 0; start < items.length; start += columns) {
    const row = items.slice(start, start + columns);
    const rowHeight = Math.max(...row.map(heightOf), Math.min(roomPerRow, Math.max(...row.map(heightOf)) * 1.15));
    row.forEach((item, column) => {
      const left = Number(element.x) + column * (cardWidth + gap);
      pptxSlide.addText(textRuns(`<p>${item.innerHTML}</p>`), {
        shape: 'roundRect',
        rectRadius: 0.12,
        fill: { color: look.fill },
        line: numbered ? { color: look.fill, width: 0 } : { color: look.border, width: 0.75 },
        x: toInches(left),
        y: toInches(top),
        w: toInches(cardWidth),
        h: toInches(rowHeight),
        margin: numbered ? [textInset, 18, 16, 16] : [16, 16, 13, 13],
        fontFace: cleanFont(style.fontFamily),
        fontSize,
        color: cleanColor(style.color, theme.textSub),
        valign: 'top',
        lineSpacingMultiple: lineHeight,
        // No shrink-to-fit: every card keeps the list's one size, as on the canvas.
      });
      if (numbered) {
        // The accent edge and the badge go on top of the card, as on the canvas.
        pptxSlide.addShape('rect', {
          x: toInches(left), y: toInches(top + 3), w: toInches(4), h: toInches(rowHeight - 6),
          fill: { color: accent }, line: { color: accent, width: 0 },
        });
        pptxSlide.addText(String(start + column + 1), {
          shape: 'ellipse',
          x: toInches(left + 14), y: toInches(top + 14), w: toInches(badge), h: toInches(badge),
          fill: { color: accent }, line: { color: accent, width: 0 },
          fontFace: cleanFont(style.fontFamily), fontSize, bold: true, color: onAccent,
          align: 'center', valign: 'middle', margin: 0,
        });
      }
    });
    top += rowHeight + gap;
  }
  return true;
}

// A list the canvas flows into columns (--slide-cols, 40px apart) as its column groups: split at an
// item marked .slide-column-start, otherwise balanced by length like CSS columns.
function columnGroups(element) {
  const columns = Math.round(Number(element.style?.['--slide-cols']) || 1);
  if (columns < 2) return null;
  const holder = document.createElement('div');
  holder.innerHTML = String(element.content || '');
  const list = holder.querySelector('ul, ol');
  const items = list ? Array.from(list.children).filter((node) => node.tagName === 'LI') : [];
  if (items.length < 2 || holder.children.length !== 1) return null;
  const groups = [];
  const marked = items.some((item) => item.classList.contains('slide-column-start'));
  if (marked) {
    items.forEach((item, index) => {
      if (index === 0 || item.classList.contains('slide-column-start')) groups.push([]);
      groups[groups.length - 1].push(item);
    });
  } else {
    const lengths = items.map((item) => (item.textContent || '').length + 40);
    const share = lengths.reduce((sum, value) => sum + value, 0) / columns;
    let running = 0;
    // An item opens the next column when its middle falls past the current column's share.
    items.forEach((item, index) => {
      const crosses = running + lengths[index] / 2 > share * groups.length;
      if (!groups.length || (crosses && groups.length < columns && groups[groups.length - 1].length)) groups.push([]);
      groups[groups.length - 1].push(item);
      running += lengths[index];
    });
  }
  if (groups.length < 2) return null;
  const open = list.outerHTML.slice(0, list.outerHTML.indexOf('>') + 1);
  const close = `</${list.tagName.toLowerCase()}>`;
  return groups.map((group) => `${open}${group.map((item) => item.outerHTML).join('')}${close}`);
}

// A code block's dark panel is drawn by the page's style sheet, so as plain text the file showed light
// letters on the slide's own background with the lines run together. It is written as a panel of its own.
function addCodeBlock(pptxSlide, element) {
  const holder = document.createElement('div');
  holder.innerHTML = String(element.content || '');
  const block = holder.querySelector('.slide-code-block');
  if (!block) return false;
  pptxSlide.addText(block.textContent.replace(/\s+$/, ''), {
    shape: 'roundRect',
    rectRadius: 0.08,
    fill: { color: '0F172A' },
    x: toInches(element.x),
    y: toInches(element.y),
    w: Math.max(0.1, toInches(element.width)),
    h: Math.max(0.1, toInches(element.height)),
    fontFace: 'Consolas',
    fontSize: Math.max(5, (Number(element.style?.fontSize) || 16) * 0.82),
    color: 'E2E8F0',
    align: 'left',
    valign: 'top',
    margin: 10,
  });
  return true;
}

function addEditableText(pptxSlide, element, theme, themeId) {
  if (addCodeBlock(pptxSlide, element)) return;
  if (/class="[^"]*slide-cards/.test(String(element.content || '')) && addCardList(pptxSlide, element, theme, themeId)) return;
  const groups = columnGroups(element);
  if (groups) {
    const gap = 40;
    const width = (Number(element.width) - gap * (groups.length - 1)) / groups.length;
    // Each column is a plain one-column box, so the flag that split them is not carried over.
    const style = { ...(element.style || {}) };
    delete style['--slide-cols'];
    groups.forEach((content, index) => addEditableText(pptxSlide, {
      ...element, style, content, x: Number(element.x) + index * (width + gap), width,
    }, theme, themeId));
    return;
  }
  addDecor(pptxSlide, element);
  const style = element.style || {};
  const content = textRuns(element.content);
  pptxSlide.addText(content, {
    ...boxLook(style),
    x: toInches(element.x),
    y: toInches(element.y),
    w: Math.max(0.1, toInches(element.width)),
    h: Math.max(0.1, toInches(element.height)),
    fontFace: cleanFont(style.fontFamily),
    fontSize: Math.max(5, Number(style.fontSize) || 16),
    color: cleanColor(style.color, element.role === 'body' ? theme.textSub : theme.text),
    bold: Number(style.fontWeight) >= 600 || style.fontWeight === 'bold',
    italic: style.fontStyle === 'italic',
    underline: style.textDecoration?.includes('underline'),
    align: ['center', 'right', 'justify'].includes(style.textAlign) ? style.textAlign : 'left',
    valign: { top: 'top', middle: 'mid', bottom: 'bottom' }[style.verticalAlign] || 'top',
    breakLine: false,
    margin: decorMargin(element, boxMargin(style.padding)),
    ...(style.whiteSpace === 'nowrap' ? { wrap: false } : {}),
    ...(parseFloat(style.letterSpacing) ? { charSpacing: parseFloat(style.letterSpacing) } : {}),
    fit: 'shrink',
    rotate: Number(element.rotation) || 0,
    lineSpacingMultiple: Math.max(0.7, Number(style.lineHeight) || 1.2),
    transparency: 0,
  });
}

function addEditableTable(pptxSlide, element, slideData, theme, fontFace = 'Arial') {
  const table = element.data || slideData.table || {};
  const headers = Array.isArray(table.headers) ? table.headers : [];
  const rows = Array.isArray(table.rows) ? table.rows : [];
  if (!headers.length) return;

  const headerStyles = Array.isArray(table.headerStyles) ? table.headerStyles : [];
  const cellStyles = Array.isArray(table.cellStyles) ? table.cellStyles : [];
  const tableRows = [
    headers.map((value, index) => ({
      text: String(value ?? ''),
      options: {
        bold: headerStyles[index]?.fontWeight ? Number(headerStyles[index].fontWeight) >= 600 : true,
        italic: headerStyles[index]?.fontStyle === 'italic',
        color: cleanColor(headerStyles[index]?.color, theme.text),
        // The canvas tints the header row with the primary colour at 1/8 over the slide.
        fill: cleanColor(headerStyles[index]?.background, blend(theme.primary || theme.accent, theme.bg, 0.125)),
        align: headerStyles[index]?.textAlign || 'center',
        valign: { top: 'top', middle: 'middle', bottom: 'bottom' }[headerStyles[index]?.verticalAlign] || 'middle',
        ...(headerStyles[index]?.fontSize ? { fontSize: Number(headerStyles[index].fontSize) } : {}),
        ...(headerStyles[index]?.fontFamily ? { fontFace: cleanFont(headerStyles[index].fontFamily) } : {}),
      },
    })),
    ...rows.map((row, rowIndex) => headers.map((_, colIndex) => {
      const style = cellStyles[rowIndex]?.[colIndex] || {};
      return {
        text: String(row?.[colIndex] ?? ''),
        options: {
          color: cleanColor(style.color, theme.text),
          fill: cleanColor(style.background, theme.bg),
          bold: Number(style.fontWeight) >= 600,
          italic: style.fontStyle === 'italic',
          // A cell centres its paragraph in the box on the canvas, so short text reads centred.
          align: style.textAlign || 'center',
          valign: { top: 'top', middle: 'middle', bottom: 'bottom' }[style.verticalAlign] || 'middle',
          ...(style.fontSize ? { fontSize: Number(style.fontSize) } : {}),
          ...(style.fontFamily ? { fontFace: cleanFont(style.fontFamily) } : {}),
        },
      };
    })),
  ];
  const width = Math.max(0.5, toInches(element.width));
  const rawWidths = Array.isArray(table.columnWidths) && table.columnWidths.length === headers.length
    ? table.columnWidths.map((value) => Math.max(1, Number(value) || 1))
    : headers.map(() => 1);
  const widthTotal = rawWidths.reduce((sum, value) => sum + value, 0);
  // The size the editor's table settles on for this much text (StructuredVisual.jsx), so the
  // exported table reads the way it does on screen instead of at a fixed small size.
  const density = Math.max(headers.length, rows.length);
  const cellFont = Math.min(15, ...[...headers, ...rows.flat()].map((value) => fitTextToBox(String(value ?? ''), {
    width: Math.max(72, 810 / Math.max(1, headers.length)),
    height: Math.max(30, 330 / Math.max(2, rows.length + 1)),
    min: 7.5,
    max: density <= 4 ? 15 : 13,
    lineHeight: 1.3,
    padding: 10,
  })));
  const height = Math.max(0.4, toInches(element.height));
  const rawHeights = Array.isArray(table.rowHeights) && table.rowHeights.length === rows.length + 1
    ? table.rowHeights.map((value) => Math.max(1, Number(value) || 1))
    : null;
  const heightTotal = rawHeights ? rawHeights.reduce((sum, value) => sum + value, 0) : 0;

  pptxSlide.addTable(tableRows, {
    x: toInches(element.x),
    y: toInches(element.y),
    w: width,
    h: height,
    colW: rawWidths.map((value) => width * value / widthTotal),
    ...(rawHeights ? { rowH: rawHeights.map((value) => height * value / heightTotal) } : {}),
    border: { type: 'solid', color: blend(theme.primary || theme.accent, theme.bg, 0.22), pt: 0.75 },
    fontFace,
    fontSize: Math.round(cellFont * 2) / 2,
    color: theme.text,
    margin: rawHeights ? 0.03 : 0.06,
    autoFit: false,
    valign: 'middle',
  });
}

function chartType(pptx, value) {
  const type = String(value || 'bar').toLowerCase();
  if (type.includes('pie')) return pptx.ChartType.pie;
  if (type.includes('doughnut') || type.includes('donut')) return pptx.ChartType.doughnut;
  if (type.includes('line')) return pptx.ChartType.line;
  if (type.includes('area')) return pptx.ChartType.area;
  if (type.includes('radar')) return pptx.ChartType.radar;
  return pptx.ChartType.bar;
}

function addEditableChart(pptx, pptxSlide, element, slideData, theme) {
  // Same numbers as the canvas: AI percent fractions (0.45) become 45 with a "%" axis.
  const chart = normalizeChartUnits(element.data || slideData.chart || {});
  const percent = chartValueFormat(chart).percent;
  const labels = (chart.labels || chart.categories || []).map(String);
  const rawSeries = Array.isArray(chart.series) && chart.series.length
    ? chart.series
    : [{ name: chart.title || 'Data', values: chart.values || [] }];
  if (!labels.length || !rawSeries.length) return;

  const series = rawSeries.map((item, index) => ({
    name: item?.name || `Series ${index + 1}`,
    labels,
    values: (item?.values || item?.data || []).map((value) => Number(value) || 0),
  }));
  const type = chartType(pptx, chart.chart_type || chart.type);
  const round = type === pptx.ChartType.pie || type === pptx.ChartType.doughnut;
  // Roughly four steps of a round size (1, 2, 2.5 or 5 × 10ⁿ) up to the largest value, like the
  // canvas chart's axis, instead of PowerPoint's own finer ticks.
  const largest = Math.max(0, ...series.flatMap((item) => item.values));
  const rough = largest > 0 ? largest / 4 : 1;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((value) => value >= rough) || rough;
  // As on the canvas: one colour per series (a single series is not a rainbow of bars), the value
  // axis from zero, light dashed gridlines, and no title or value labels (the slide carries them).
  pptxSlide.addChart(type, series, {
    x: toInches(element.x),
    y: toInches(element.y),
    w: Math.max(0.5, toInches(element.width)),
    h: Math.max(0.5, toInches(element.height)),
    showTitle: false,
    showLegend: series.length > 1 || round,
    legendPos: 'b',
    legendFontFace: 'Inter',
    legendFontSize: 10,
    legendColor: theme.textSub,
    showValue: round,
    showPercent: round,
    showCategoryName: false,
    chartColors: round ? CHART_COLORS : CHART_COLORS.slice(0, Math.max(1, series.length)),
    ...(round ? {} : {
      valAxisMinVal: 0,
      ...(percent ? { valAxisLabelFormatCode: '0"%"' } : {}),
      ...(largest > 0 ? { valAxisMaxVal: Math.ceil(largest / step) * step, valAxisMajorUnit: step } : {}),
      catAxisLabelColor: theme.textSub,
      valAxisLabelColor: theme.textSub,
      catAxisLabelFontFace: 'Inter',
      catAxisLabelFontSize: 10,
      valAxisLabelFontFace: 'Inter',
      valAxisLabelFontSize: 10,
      valAxisLineShow: false,
      catAxisLineShow: true,
      catAxisLineColor: blend(theme.textSub, theme.bg, 0.35),
      valGridLine: { color: blend(theme.textSub, theme.bg, 0.25), style: 'dash', size: 0.5 },
      catGridLine: { style: 'none' },
      barGapWidthPct: 40,
      lineSize: 3,
      lineDataSymbolSize: 6,
    }),
  });
}

// pptxgenjs writes a paragraph-properties block in front of every run of a paragraph, but the file
// format allows one, first. Several runs in one paragraph (a bold word, a coloured one) made files
// PowerPoint would offer to repair, so only the first block of each paragraph is kept.
export async function withSingleParagraphProperties(bytes, bulletColor = null) {
  const zip = await JSZip.loadAsync(bytes);
  const blocks = /<a:pPr(?=[\s>/])[^>]*?(?:\/>|>[\s\S]*?<\/a:pPr>)/g;
  await Promise.all(Object.keys(zip.files)
    .filter((name) => /^ppt\/(slides|notesSlides)\/[^/]+\.xml$/.test(name))
    .map(async (name) => {
      const xml = await zip.file(name).async('string');
      let fixed = xml.replace(/<a:p>[\s\S]*?<\/a:p>/g, (paragraph) => {
        let seen = false;
        return paragraph.replace(blocks, (block) => {
          if (!seen) { seen = true; return block; }
          return '';
        });
      });
      // Bullets take the accent colour, as the list markers on the canvas do (pptxgenjs has no option).
      // A blank bullet (char " ") is only an indent and is left alone.
      if (bulletColor) {
        fixed = fixed.replace(/<a:pPr(?=[\s>])[^>]*>[\s\S]*?<\/a:pPr>/g, (block) => (
          /<a:buChar char="[^" ]/.test(block) && !block.includes('<a:buClr>')
            ? block.replace(/<a:(buSzPct|buSzPts|buFont|buChar)\b/, `<a:buClr><a:srgbClr val="${bulletColor}"/></a:buClr><a:$1`)
            : block
        ));
      }
      if (fixed !== xml) zip.file(name, fixed);
    }));
  return zip.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation', compression: 'DEFLATE' });
}

export async function exportEditablePptx({ slides, theme = 'clean-white', fileName = 'presentation', projectId }) {
  const pptx = new PptxGenJS();
  pptx.defineLayout({ name: 'GENSLIDE_WIDE', width: SLIDE_W, height: SLIDE_H });
  pptx.layout = 'GENSLIDE_WIDE';
  pptx.author = 'PSlide';
  pptx.subject = 'Editable AI presentation';
  pptx.title = fileName;
  pptx.company = 'PSlide';
  pptx.lang = 'vi-VN';
  pptx.theme = {
    headFontFace: 'Arial',
    bodyFontFace: 'Arial',
    lang: 'vi-VN',
  };

  const activeTheme = THEMES[theme] || THEMES['clean-white'];
  const imageCache = new Map();

  for (let index = 0; index < slides.length; index += 1) {
    const sourceSlide = slides[index];
    const elements = Array.isArray(sourceSlide.elements) && sourceSlide.elements.length
      ? sourceSlide.elements
      : createElementsFromSlide(sourceSlide, theme);
    const pptxSlide = pptx.addSlide();
    pptxSlide.background = { color: activeTheme.bg };
    // An uploaded template brings its own page colour, pictures and ornaments.
    const templateArt = Array.isArray(sourceSlide.richText?._decor) ? sourceSlide.richText._decor : [];
    if (sourceSlide.richText?._tplBg) pptxSlide.background = { color: cleanColor(sourceSlide.richText._tplBg, activeTheme.bg) };
    // Soft Blue and Royal Purple put a short accent bar beside a title that sits top-left
    // (ElementCanvas.css .element-canvas::before); no other theme has one.
    const titleElement = elements.find((item) => item.type === 'text' && item.role === 'title');
    const titleTopLeft = !titleElement || (Number(titleElement.x) <= 96 && Number(titleElement.y) <= 70 && !Number(titleElement.rotation));
    if (!templateArt.length && titleTopLeft && (theme === 'soft-blue' || theme === 'royal-purple')) {
      const barColor = theme === 'soft-blue' ? '3B96D2' : '9948FF';
      pptxSlide.addShape(pptx.ShapeType.roundRect, {
        x: toInches(48), y: toInches(48), w: toInches(5), h: toInches(theme === 'royal-purple' ? 44 : 40),
        rectRadius: 0.035, fill: { color: barColor }, line: { color: barColor, width: 0 },
      });
    }
    // The theme's own decoration, drawn as real shapes unless it already lives on the slide as elements.
    const themeItems = hasOwnOrnaments(sourceSlide) ? [] : ornamentsClearOf(themeOrnaments(theme), elements);
    for (const ornament of themeItems) await addShapeElement(pptx, pptxSlide, ornament, activeTheme);
    const shownArt = sourceSlide.richText?._noOrnaments ? templateArt.filter(isBackdrop) : templateArt;
    for (const item of shownArt) {
      if (item.role === 'background' && item.type !== 'image') continue;
      await addArtItem(pptx, pptxSlide, item, activeTheme);
    }

    for (const element of elements) {
      if (element.type === 'text') {
        addEditableText(pptxSlide, element, activeTheme, theme);
      } else if (element.type === 'image') {
        const data = await imageData(projectId, element, imageCache);
        if (data) {
          pptxSlide.addImage({
            data,
            x: toInches(element.x),
            y: toInches(element.y),
            w: Math.max(0.1, toInches(element.width)),
            h: Math.max(0.1, toInches(element.height)),
            rotate: Number(element.rotation) || 0,
            sizing: {
              type: element.objectFit === 'contain' ? 'contain' : 'cover',
              w: Math.max(0.1, toInches(element.width)),
              h: Math.max(0.1, toInches(element.height)),
            },
          });
        }
      } else if (element.type === 'table') {
        const bodyFont = elements.find((item) => item.type === 'text' && item.role === 'body')?.style?.fontFamily;
        addEditableTable(pptxSlide, element, sourceSlide, activeTheme, cleanFont(bodyFont || 'Inter'));
      } else if (element.type === 'chart') {
        addEditableChart(pptx, pptxSlide, element, sourceSlide, activeTheme);
      } else if (element.type === 'shape') {
        await addShapeElement(pptx, pptxSlide, element, activeTheme);
      } else if (element.type === 'art') {
        await addArtItem(pptx, pptxSlide, {
          type: element.artType, src: element.src, fill: element.fill, style: element.style,
          x: element.x, y: element.y, width: element.width, height: element.height,
          rotation: element.rotation, opacity: element.opacity,
        }, activeTheme);
      } else if (element.type === 'icon') {
        await addIconElement(pptxSlide, element);
      }
    }

    const notes = String(sourceSlide.notes || sourceSlide.script || '').trim();
    if (notes) pptxSlide.addNotes(notes);
  }

  const bytes = await pptx.write({ outputType: 'arraybuffer', compression: true });
  const blob = await withSingleParagraphProperties(bytes, cleanColor(activeTheme.accent, null));
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `${safeFileName(fileName)}_editable.pptx`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}
