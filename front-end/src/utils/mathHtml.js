import katex from 'katex';
import 'katex/dist/katex.min.css';

// Công thức AI viết trong chữ slide: $...$ trong dòng, $$...$$ riêng một dòng (LaTeX).
const MATH = /\$\$([^$]+?)\$\$|\$([^$\n]+?)\$/g;

const ENTITIES = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&nbsp;': ' ' };
const decode = (text) => text.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (entity) => ENTITIES[entity]);

/** Có công thức `$...$` nào trong chuỗi không. */
export function hasMath(text) {
  return typeof text === 'string' && text.includes('$') && new RegExp(MATH.source).test(text);
}

/** Thay công thức trong HTML của ô chữ bằng KaTeX; chỉ đụng phần chữ, không đụng thẻ. Công thức lỗi giữ nguyên. */
export function renderMathInHtml(html) {
  if (!hasMath(html)) return html || '';
  return html.split(/(<[^>]+>)/).map((part) => {
    if (part.startsWith('<') || !part.includes('$')) return part;
    return part.replace(MATH, (whole, block, inline) => {
      try {
        // Dấu phẩy thập phân kiểu Việt (419,3): bọc {,} để KaTeX không chèn khoảng trắng sau dấu phẩy.
        const tex = decode(block ?? inline).replace(/(\d),(?=\d)/g, '$1{,}');
        return katex.renderToString(tex, { displayMode: block != null, throwOnError: true, output: 'html' });
      } catch {
        return whole;
      }
    });
  }).join('');
}

// ---- Công thức thành chữ Unicode (cho file PPTX: PowerPoint không dựng được LaTeX) ----
const SUPER = { 0: '⁰', 1: '¹', 2: '²', 3: '³', 4: '⁴', 5: '⁵', 6: '⁶', 7: '⁷', 8: '⁸', 9: '⁹', '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾', n: 'ⁿ', i: 'ⁱ' };
const SUB = { 0: '₀', 1: '₁', 2: '₂', 3: '₃', 4: '₄', 5: '₅', 6: '₆', 7: '₇', 8: '₈', 9: '₉', '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎' };
const SYMBOLS = {
  times: '×', cdot: '·', div: '÷', pm: '±', mp: '∓', le: '≤', leq: '≤', ge: '≥', geq: '≥', neq: '≠', ne: '≠',
  approx: '≈', equiv: '≡', sim: '∼', infty: '∞', to: '→', rightarrow: '→', leftarrow: '←', Rightarrow: '⇒',
  Leftrightarrow: '⇔', iff: '⇔', implies: '⇒', in: '∈', notin: '∉', subset: '⊂', subseteq: '⊆', cup: '∪', cap: '∩',
  emptyset: '∅', forall: '∀', exists: '∃', sum: 'Σ', prod: 'Π', int: '∫', partial: '∂', nabla: '∇', circ: '°',
  degree: '°', angle: '∠', perp: '⊥', parallel: '∥', ldots: '…', cdots: '⋯', dots: '…', surd: '√',
  alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', varepsilon: 'ε', zeta: 'ζ', eta: 'η', theta: 'θ',
  lambda: 'λ', mu: 'μ', nu: 'ν', xi: 'ξ', pi: 'π', rho: 'ρ', sigma: 'σ', tau: 'τ', phi: 'φ', varphi: 'φ', chi: 'χ',
  psi: 'ψ', omega: 'ω', Gamma: 'Γ', Delta: 'Δ', Theta: 'Θ', Lambda: 'Λ', Pi: 'Π', Sigma: 'Σ', Phi: 'Φ', Omega: 'Ω',
  lim: 'lim', sin: 'sin', cos: 'cos', tan: 'tan', log: 'log', ln: 'ln', det: 'det', max: 'max', min: 'min',
};
const GROUP = '\\{((?:[^{}]|\\{[^{}]*\\})*)\\}';

function script(body, table, mark) {
  const chars = [...body];
  return chars.every((c) => table[c]) ? chars.map((c) => table[c]).join('') : `${mark}(${body})`;
}

function wrap(text) {
  return /^[\p{L}\p{N}.,²³√π]+$/u.test(text) ? text : `(${text})`;
}

/** Thân một công thức LaTeX thành chữ Unicode đọc được ("\\frac{a}{b}" -> "a/b", "x^2" -> "x²"). */
export function latexToText(tex) {
  let t = String(tex || '');
  t = t.replace(/\\(?:left|right|displaystyle|limits)/g, '').replace(/\\[,;:!]/g, ' ').replace(/\{,\}/g, ',');
  t = t.replace(new RegExp(`\\\\(?:text|mathrm|mathbf|textbf|operatorname|mathit)\\s*${GROUP}`, 'g'), '$1');
  t = t.replace(/\\begin\{[bpv]?matrix\}([\s\S]*?)\\end\{[bpv]?matrix\}/g, (_, body) => `[${body.split('\\\\').map((row) => row.split('&').map((c) => c.trim()).join(' ')).join('; ')}]`);
  for (let i = 0; i < 3; i += 1) {
    t = t.replace(new RegExp(`\\\\[dt]?frac\\s*${GROUP}\\s*${GROUP}`, 'g'), (_, a, b) => `${wrap(latexToText(a))}/${wrap(latexToText(b))}`);
    t = t.replace(new RegExp(`\\\\sqrt\\s*${GROUP}`, 'g'), (_, a) => `√${wrap(latexToText(a))}`);
  }
  t = t.replace(/\^\s*\{?\s*(?:\\circ|o)\s*\}?/g, '°');
  t = t.replace(/\\([A-Za-z]+)/g, (whole, name) => SYMBOLS[name] ?? name);
  t = t.replace(new RegExp(`\\^\\s*${GROUP}`, 'g'), (_, a) => script(a, SUPER, '^')).replace(/\^\s*([0-9n])/g, (_, a) => SUPER[a]);
  t = t.replace(new RegExp(`_\\s*${GROUP}`, 'g'), (_, a) => script(a, SUB, '_')).replace(/_\s*([0-9])/g, (_, a) => SUB[a]);
  return t.replace(/\\%/g, '%').replace(/[{}\\]/g, '').replace(/\s{2,}/g, ' ').trim();
}

/** Mọi công thức `$...$` trong một đoạn chữ thành chữ Unicode. */
export function mathToText(text) {
  if (!hasMath(text)) return text;
  return text.replace(MATH, (whole, block, inline) => latexToText(block ?? inline));
}
