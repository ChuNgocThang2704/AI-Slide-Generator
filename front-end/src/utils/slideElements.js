import { fitTextToBox } from './textFit.js';
import { inferImageFit } from './imageFit.js';
import { layoutTemplateElements } from './templateLayouts.js';
import { withGeneratedThemes } from './generatedTheme.js';

const id = () => `el-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

const BASE_THEME_TEXT = {
  'soft-blue': { title: "'Nunito', sans-serif", body: "'Inter', sans-serif", text: '#0b2e4a', sub: '#4a6a85' },
  'royal-purple': { title: "'Playfair Display', serif", body: "'Inter', sans-serif", text: '#ffffff', sub: '#c0a8e0' },
  'clean-white': { title: "'Playfair Display', serif", body: "'Inter', sans-serif", text: '#1a1a1a', sub: '#555555' },
  'modern-dark': { title: "'Space Grotesk', sans-serif", body: "'Inter', sans-serif", text: '#ffffff', sub: 'rgba(255,255,255,0.65)' },
  'playful-yellow': { title: "'Baloo 2', cursive", body: "'Inter', sans-serif", text: '#2e1e0a', sub: 'rgba(46,30,10,0.72)' },
  'gradient-border': { title: "'Plus Jakarta Sans', sans-serif", body: "'Inter', sans-serif", text: '#0f172a', sub: '#475569' },
  'blue-planet': { title: "'Exo 2', sans-serif", body: "'Inter', sans-serif", text: '#ffffff', sub: 'rgba(255,255,255,0.65)' },
  'nature-green': { title: "'Merriweather', serif", body: "'Inter', sans-serif", text: '#e8f5e2', sub: 'rgba(232,245,226,0.75)' },
  'tech-purple': { title: "'Saira', sans-serif", body: "'Inter', sans-serif", text: '#ffffff', sub: 'rgba(255,255,255,0.65)' },
  'ocean-teal': { title: "'Nunito', sans-serif", body: "'Inter', sans-serif", text: '#083344', sub: '#3f6b73' },
  'editorial-paper': { title: "'Merriweather', serif", body: "'Inter', sans-serif", text: '#2b1d12', sub: '#6b5646' },
  'midnight-gold': { title: "'Playfair Display', serif", body: "'Inter', sans-serif", text: '#f8f5e6', sub: 'rgba(248,245,230,0.72)' },
};

const THEME_TEXT = withGeneratedThemes(BASE_THEME_TEXT, (built) => built.textPalette);

const textElement = (role, content, x, y, width, height, style = {}) => ({
  id: id(), type: 'text', role, x, y, width, height, rotation: 0,
  content: content || '',
  style: { fontFamily: 'Inter, sans-serif', fontSize: 22, color: '#1a1a1a', textAlign: 'left', fontWeight: 400, ...style },
});

const CODE_LINE = /^\s*(?:>>>.*|\.\.\..*|def\s+.*|class\s+.*|return\b.*|import\s+.*|from\s+\S+\s+import\s+.*|print\s*\(.*|if\s+.+:|for\s+.+:|while\s+.+:|[A-Za-z_]\w*\s*=.*|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\s*\([^()\n]*\)\s*)$/;
const CODE_PREFIX = /^\s*(?:(?:v[ií]\s+d[uụ](?:\s+m[aã])?|c[uú]\s+ph[aá]p|m[aã](?:\s+python)?|code|syntax|example)\s*:\s*)/i;
const LANGUAGE_MARKER = /^\s*(?:python|py|javascript|typescript|java|c\+\+|cpp|sql)\s*$/i;
const escapeHtml = (value) => String(value || '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const richBulletHtml = (item) => {
  const value = String(item || '').trim();
  if (/^[^:]{2,38}:$/.test(value)) {
    return `<li class="slide-section-label">${escapeHtml(value.slice(0, -1))}</li>`;
  }
  const labelled = value.match(/^([^:!?。]{2,56}):\s+(.+)$/);
  if (labelled) {
    return `<li><strong>${escapeHtml(labelled[1])}:</strong> ${escapeHtml(labelled[2])}</li>`;
  }
  return `<li>${escapeHtml(value)}</li>`;
};
// A bullet of several lines that mostly look like a program (statements, indentation, comments, bare keywords) is
// one code block: judged line by line, "else:", "break" or a comment dropped out of it as stray bullets.
const CODE_FILLER_LINE = /^\s*(?:#|\/\/|else\b|elif\b|break\b|continue\b|pass\b|end\b|[{}]\s*;?\s*$)/;
// Statements of languages other than Python: SQL clauses in capitals, and lines that open a block. A line ending
// in ";" is not enough: a list in prose ends its items that way too.
const CODE_STATEMENT = /^\s*(?:SELECT|FROM|WHERE|(?:INNER |LEFT |RIGHT |FULL (?:OUTER )?|CROSS )?JOIN|ON|GROUP BY|ORDER BY|HAVING|LIMIT|UNION|INSERT INTO|VALUES|UPDATE|SET|DELETE FROM|CREATE TABLE|ALTER TABLE|DROP TABLE)\b|\{\s*$/;
const isCodeBlock = (lines) => lines.length >= 3
  && lines.filter((line) => CODE_LINE.test(line) || CODE_STATEMENT.test(line) || /^\s{2,}\S/.test(line) || CODE_FILLER_LINE.test(line)).length >= lines.length * 0.5;
const contentPartsFromBullets = (bullets) => {
  const normal = [];
  const code = [];
  (bullets || []).forEach((item) => {
    const lines = String(item || '').split(/\r?\n/).filter((line) => line.trim());
    if (isCodeBlock(lines)) {
      lines.forEach((line) => { if (!LANGUAGE_MARKER.test(line.trim())) code.push(line); });
      return;
    }
    lines.forEach((rawValue) => {
      const value = rawValue.trim();
      if (LANGUAGE_MARKER.test(value)) return;
      const withoutPrefix = value.replace(CODE_PREFIX, '').trim();
      if (CODE_LINE.test(value)) code.push(rawValue);
      else if (withoutPrefix !== value && CODE_LINE.test(withoutPrefix)) code.push(withoutPrefix);
      else normal.push(value.replace(/^\*\*(.+)\*\*$/, '$1'));
    });
  });
  const list = normal.length === 1 && code.length
    ? `<p class="slide-lead">${escapeHtml(normal[0])}</p>`
    : normal.length
      ? `<ul class="slide-content-flow">${normal.map(richBulletHtml).join('')}</ul>`
      : '';
  return { body: list, code: code.join('\n'), normal, codeLines: code };
};

// A two-column slide whose bullets name their column ("Heading — point"): each heading is shown once
// above its points, and the second group opens the right-hand column (see .slide-column-start).
const columnGroups = (slide) => {
  if (slide?.type !== 'twoColumn') return null;
  const groups = [slide.left, slide.right].filter((column) => column?.heading && column.points?.length);
  return groups.length === 2 ? groups : null;
};
const columnParts = (groups) => ({
  body: `<ul class="slide-content-flow">${groups.map((group, index) => (
    `<li class="slide-section-label${index ? ' slide-column-start' : ''}">${escapeHtml(group.heading)}</li>`
    + group.points.map(richBulletHtml).join('')
  )).join('')}</ul>`,
  code: '',
  normal: groups.flatMap((group) => [group.heading, ...group.points]),
});

// The points a table already holds are not repeated beside it (the AI service applies the same
// rule when it builds the table): a point goes when three quarters of its words are in the table.
const foldWords = (text) => (String(text || '').normalize('NFD').replace(/[̀-ͯ]/g, '')
  .replace(/đ/gi, 'd').toLowerCase().match(/[a-z0-9]+/g) || []);
export function bulletsBesideTable(bullets, table) {
  const list = Array.isArray(bullets) ? bullets : [];
  if (!table) return list;
  const words = new Set(foldWords([...(table.headers || []), ...(table.rows || []).flat()].join(' ')));
  if (!words.size) return list;
  return list.filter((bullet) => {
    const own = foldWords(bullet).filter((word) => word.length > 1);
    return own.filter((word) => words.has(word)).length / Math.max(1, own.length) < 0.75;
  });
}

const isVietnameseSlide = (slide) => {
  const language = String(slide?.language || slide?.lang || '').toLowerCase();
  if (language.startsWith('vi')) return true;
  if (language.startsWith('en')) return false;
  const text = [slide?.title, slide?.subtitle, ...(slide?.bullets || [])].filter(Boolean).join(' ');
  return /[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]/i.test(text)
    || /\b(bài giảng|tổng kết|mục tiêu|nội dung|cảm ơn)\b/i.test(text);
};
const contentTextMetrics = (slide, options = {}) => {
  const bullets = Array.isArray(slide?.bullets) ? slide.bullets.filter(Boolean) : [];
  const hasVisual = Boolean(slide?.imageUrl || slide?.table || slide?.chart);
  const width = slide?.imageUrl ? 452 : 832;
  const x = slide?.imageUrl ? 64 : bullets.length <= 4 ? 84 : 64;
  const adjustedWidth = slide?.imageUrl ? width : bullets.length <= 4 ? 792 : width;
  const lineHeight = bullets.length <= 4 ? 1.6 : 1.5;
  const fontSize = fitTextToBox(bullets.join('\n'), {
    width: adjustedWidth,
    height: options.height || 344,
    min: hasVisual ? 14 : 15,
    max: hasVisual ? 22 : 24,
    lineHeight,
    itemCount: bullets.length,
  });
  return { fontSize, lineHeight, x, width: adjustedWidth };
};

function createBaseElements(slide, theme = 'clean-white') {
  if (Array.isArray(slide?.elements) && slide.elements.length) return slide.elements;
  const colors = THEME_TEXT[theme] || THEME_TEXT['clean-white'];
  const elements = [];
  const isVietnamese = isVietnameseSlide(slide);

  if (slide?.type === 'title') {
    const introTitle = slide?.title || slide?.richText?.title || '';
    const introSubtitle = slide?.subtitle
      || (Array.isArray(slide?.bullets) ? slide.bullets[0] : '')
      || slide?.richText?.subtitle
      || '';
    const introTitleSize = fitTextToBox(introTitle, {
      width: 740, height: 132, min: 30, max: 54, lineHeight: 1.12,
    });
    const introSubtitleSize = fitTextToBox(introSubtitle, {
      width: 600, height: 90, min: 15, max: 24, lineHeight: 1.45,
    });
    elements.push(textElement('title', introTitle, 110, 164, 740, 132, {
      fontFamily: colors.title,
      fontSize: introTitleSize,
      color: colors.text,
      fontWeight: 800,
      lineHeight: 1.12,
      textAlign: 'center',
    }));
    if (introSubtitle) {
      elements.push(textElement('body', introSubtitle, 180, 318, 600, 90, {
        fontFamily: colors.body,
        fontSize: introSubtitleSize,
        color: colors.sub,
        lineHeight: 1.45,
        textAlign: 'center',
      }));
    }
    return elements;
  }

  if (slide?.type === 'thankyou') {
    const closingTitle = slide?.title || (isVietnamese ? 'Tổng kết và Hỏi đáp' : 'Summary and Q&A');
    const closingItems = Array.isArray(slide?.bullets)
      ? slide.bullets.filter(Boolean)
      : [slide?.subtitle, slide?.contact].filter(Boolean);
    const closingTitleSize = fitTextToBox(closingTitle, {
      width: 720, height: 112, min: 30, max: 50, lineHeight: 1.15,
    });
    const closingBodySize = fitTextToBox(closingItems.join('\n'), {
      width: 660, height: 168, min: 16, max: 24, lineHeight: 1.45, itemCount: closingItems.length,
    });
    elements.push(textElement('title', closingTitle, 120, 164, 720, 112, {
      fontFamily: colors.title,
      fontSize: closingTitleSize,
      color: colors.text,
      fontWeight: 800,
      lineHeight: 1.15,
      textAlign: 'center',
    }));
    if (closingItems.length) {
      elements.push(textElement(
        'body',
        `<ul>${closingItems.map((item) => `<li>${item}</li>`).join('')}</ul>`,
        150,
        286,
        660,
        168,
        {
          fontFamily: colors.body,
          fontSize: closingBodySize,
          color: colors.sub,
          lineHeight: 1.45,
          textAlign: 'left',
        },
      ));
    }
    return elements;
  }

  if (slide?.type === 'quote') {
    const quoteBullets = Array.isArray(slide?.bullets) ? slide.bullets.filter(Boolean) : [];
    const quoteText = quoteBullets[0] || slide?.subtitle || slide?.title || '';
    const attribution = quoteBullets[1] || slide?.attribution || slide?.author || '';
    const quoteFontSize = fitTextToBox(quoteText, {
      width: 680, height: 220, min: 22, max: 38, lineHeight: 1.4,
    });
    elements.push(textElement(
      'quote',
      `<p class="slide-quote-text">${escapeHtml(quoteText)}</p>`,
      140, 158, 680, 220,
      {
        fontFamily: colors.title,
        fontSize: quoteFontSize,
        color: colors.text,
        fontWeight: 600,
        lineHeight: 1.4,
        textAlign: 'center',
      },
    ));
    if (attribution) {
      elements.push(textElement(
        'custom',
        `— ${escapeHtml(attribution)}`,
        180, 398, 600, 40,
        {
          fontFamily: colors.body,
          fontSize: 17,
          color: colors.sub,
          fontWeight: 600,
          letterSpacing: 0.5,
          textAlign: 'center',
        },
      ));
    }
    return elements;
  }

  const allBullets = Array.isArray(slide?.bullets) ? slide.bullets.filter(Boolean) : [];
  const sourceBullets = bulletsBesideTable(allBullets, slide?.table);
  const sourceTextLength = sourceBullets.join(' ').length;
  const columns = columnGroups(slide);
  // Every point already in the table: the slide is its title and table, with no other text.
  const allTabled = Boolean(slide?.table) && allBullets.length > 0 && !sourceBullets.length;
  const contentParts = columns
    ? columnParts(columns)
    : sourceBullets.length
      ? contentPartsFromBullets(sourceBullets)
      : allTabled
        ? { body: '', code: '', normal: [] }
        : { body: slide?.text || slide?.subtitle || slide?.richText?.bullets || slide?.richText?.text || '', code: '', normal: [] };
  const body = contentParts.body;
  const hasCode = Boolean(contentParts.code);
  // Dense teaching slides are clearer as full-width text. A decorative image
  // should not force the lesson itself into an undersized column. Code already
  // provides the visual anchor, so code and decorative imagery never compete.
  const showImage = Boolean(slide?.imageUrl)
    && !hasCode
    && sourceBullets.length <= 7
    && sourceTextLength <= 760;
  const hasVisual = Boolean(showImage || slide?.table || slide?.chart);
  const titleFontSize = fitTextToBox(slide?.title || slide?.richText?.title, {
    width: 832,
    height: 66,
    min: 24,
    max: hasVisual ? 34 : 38,
    lineHeight: 1.2,
    padding: 0,
  });
  elements.push(textElement('title', slide?.title || slide?.richText?.title || slide?.table?.title, 64, 40, 832, 66, {
    fontFamily: colors.title, fontSize: titleFontSize, color: colors.text, fontWeight: 700, lineHeight: 1.2,
  }));

  const normalTextLength = contentParts.normal.join(' ').length;
  const codeBodyHeight = body
    ? Math.min(150, Math.max(
      78,
      (contentParts.normal.length * 24) + (Math.ceil(normalTextLength / 90) * 14),
    ))
    : 0;
  const bodyHeight = hasCode ? codeBodyHeight : 344;
  const bodyMetrics = contentTextMetrics(
    { ...slide, imageUrl: showImage ? slide?.imageUrl : '', bullets: contentParts.normal },
    { height: bodyHeight },
  );
  // A table slide keeps the points its table does not hold (a definition, a question); they are
  // set beside or above the table by the layout.
  if (body) {
    elements.push(textElement(
      'body',
      body,
      bodyMetrics.x,
      126,
      bodyMetrics.width,
      bodyHeight,
      {
        fontFamily: colors.body,
        fontSize: bodyMetrics.fontSize,
        color: colors.sub,
        lineHeight: bodyMetrics.lineHeight,
      },
    ));
  }
  if (hasCode && !slide?.table) {
    const codeY = body ? 126 + bodyHeight + 12 : 126;
    const codeHeight = 470 - codeY;
    const codeWidth = 832;
    const codeSize = fitTextToBox(contentParts.code, {
      width: codeWidth - 28,
      height: codeHeight - 24,
      min: 13,
      max: 20,
      lineHeight: 1.42,
      padding: 0,
    });
    elements.push(textElement(
      'code',
      `<pre class="slide-code-block"><code>${escapeHtml(contentParts.code)}</code></pre>`,
      64,
      codeY,
      codeWidth,
      codeHeight,
      {
        fontFamily: "'JetBrains Mono','Cascadia Code',Consolas,monospace",
        fontSize: codeSize,
        color: '#e2e8f0',
        lineHeight: 1.42,
      },
    ));
  }
  if (showImage) {
    elements.push({
      id: id(), type: 'image', role: 'image', x: 550, y: 140,
      width: 330, height: 290, rotation: 0, src: slide.imageUrl,
      objectFit: inferImageFit(slide),
    });
  }
  if (slide?.table) {
    elements.push({
      id: id(), type: 'table', role: 'visual', x: 64, y: 120,
      width: 832, height: 350, rotation: 0, data: slide.table,
    });
  }
  if (slide?.chart) {
    elements.push({
      id: id(), type: 'chart', role: 'visual', x: 64, y: 120,
      width: 832, height: 350, rotation: 0, data: slide.chart,
    });
  }
  return elements;
}

// Một ảnh rất ngang (tỉ lệ từ 1,8 trở lên) trong cột ảnh bên phải hay bên trái bị thu nhỏ giữa khoảng trắng. Khi
// trình soạn biết tỉ lệ thật của ảnh, slide chuyển sang bố cục ảnh ngang (ảnh trải ngang, chữ bên dưới), chỉ khi
// người dùng chưa tự chọn bố cục và ảnh vẫn ở đúng chỗ bố cục đặt: không đè lên thao tác của họ. Chữ giữ nguyên,
// chỉ vị trí các phần tử đổi. Trả về null khi không cần đổi.
export const PANORAMA_RATIO = 1.8;

export function panoramaLayout(slide, elements, theme, ratio) {
  if (!(ratio > 0)) return null;
  const chosen = slide?.richText?._layoutVariant;
  const images = (elements || []).filter((el) => el.type === 'image');
  if (images.length !== 1) return null;
  const image = images[0];
  // Already in the wide layout (picked by the user or switched here): the picture's box takes its real shape
  // once, so it shows whole without a blank card around it.
  const reshape = chosen === 'image-top' && image.templateLayout === 'image-top' && !image.aspect;
  const widen = !chosen && ratio >= PANORAMA_RATIO && ['image-right', 'image-left'].includes(image.templateLayout);
  if (!reshape && !widen) return null;
  const colors = THEME_TEXT[theme] || THEME_TEXT['clean-white'];
  const clone = () => elements.map((el) => ({ ...el, style: { ...(el.style || {}) } }));
  const expected = layoutTemplateElements(slide, clone(), theme, colors).find((el) => el.id === image.id);
  // Only the column the picture sits in is compared: decks laid out before titles were measured have the
  // same column a few pixels lower, and they should get the wide layout too.
  const moved = !expected || ['x', 'width'].some((key) => Math.abs((expected[key] || 0) - (image[key] || 0)) > 2);
  if (moved) return null;
  const richText = { ...(slide.richText || {}), _layoutVariant: 'image-top' };
  const withAspect = clone().map((el) => (el.id === image.id ? { ...el, aspect: ratio, objectFit: 'cover' } : el));
  return { richText, elements: layoutTemplateElements({ ...slide, richText }, withAspect, theme, colors) };
}

export function reflowSlideTemplate(slide, theme = 'clean-white') {
  const colors = THEME_TEXT[theme] || THEME_TEXT['clean-white'];
  return { ...slide, elements: layoutTemplateElements(slide, createBaseElements(slide, theme), theme, colors) };
}

export function createElementsFromSlide(slide, theme = 'clean-white') {
  if (Array.isArray(slide?.elements) && slide.elements.length) return slide.elements;
  return reflowSlideTemplate(slide, theme).elements;
}

export function createTextElement() {
  return textElement('custom', 'Nhập nội dung', 280, 220, 400, 80, { fontSize: 28 });
}
