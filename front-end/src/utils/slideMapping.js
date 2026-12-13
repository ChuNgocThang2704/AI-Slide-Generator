import { inferImageFit } from './imageFit.js';
import { bulletsBesideTable, reflowSlideTemplate } from './slideElements.js';
import { ADAPTIVE_TEMPLATES, normalizeBoundaryElements, normalizeTableElements, orderedBodyElements } from './templateLayouts.js';

// Bố cục do bộ sinh mẫu đời đầu tạo ra (thanh dọc, cột chia đôi, kiểu chữ riêng từng giao diện). Chúng che mất
// bố cục chữ ngang truyền thống, nên slide còn mang chúng được trả về bố cục cổ điển khi mở.
const LEGACY_GENERATED_LAYOUT = /(^title-rail$|-points$|-text$)/;
// Slide bìa/kết do bộ sinh đời đầu lưu mang nhãn "cover" trần (bộ hiện tại ghi cover-* / closing-*).
const hasLegacyBoundaryLayout = (elements) => elements.some((element) => (
  element?.type === 'text' && element.templateLayout === 'cover'
));
// Có phần tử nào mang bố cục đời đầu ở trên không.
const isLegacyGeneratedLayout = (elements) => elements.some((element) => (
  element?.type === 'text' && LEGACY_GENERATED_LAYOUT.test(String(element.templateLayout || ''))
));

// Lấy danh sách gạch đầu dòng của trang; backend có thể trả mảng, chuỗi JSON hoặc chuỗi chữ thường (mỗi dòng một ý).
export function parseBullets(page) {
  if (Array.isArray(page?.bullets)) return page.bullets;
  if (typeof page?.bullets === 'string') {
    try {
      const parsed = JSON.parse(page.bullets);
      if (Array.isArray(parsed)) return parsed;
    } catch {
      // Không phải JSON: xử lý như chữ thường ở dưới.
    }
    return page.bullets.split('\n').filter((line) => line.trim());
  }
  return [];
}

// The closing composition shows the summary's points as numbered cards (templateLayouts.js), so a
// summary of up to four points keeps it. A longer last slide is shown as a content slide, where a
// long list reads better than a grid of small cards.
const CLOSING_LINES = 4;
// Slide kết chỉ giữ bố cục "cảm ơn" khi ít dòng; danh sách dài thì đọc dễ hơn dạng nội dung thường.
const fitsClosingComposition = (page) => (
  parseBullets(page).filter((bullet) => String(bullet || '').trim()).length <= CLOSING_LINES
);

// Đổi bố cục backend (layout, vai trò, nội dung) thành kiểu slide của trình soạn: title, thankyou, table, chart,
// imageText, twoColumn, quote hoặc content.
export function backendLayoutToFrontend(page) {
  const layout = String(page?.layout || '').toLowerCase();
  const role = String(page?.pedagogicalRole || '').toLowerCase();
  const title = String(page?.title || '').toLocaleLowerCase('vi');

  // Slide bìa và kết giữ bố cục riêng dù có kèm hình tùy chọn hoặc dữ liệu trình soạn cũ.
  if (layout === 'title' || layout === 'intro') return 'title';
  if (['thankyou', 'thank_you'].includes(layout) && fitsClosingComposition(page)) return 'thankyou';
  if (Number(page?.pageIndex) === 0 && !['table', 'chart'].includes(layout)) return 'title';
  if (
    role === 'summary'
    && /(tổng kết|kết luận|hỏi đáp|cảm ơn|summary|conclusion|thank|q&a)/i.test(title)
    && fitsClosingComposition(page)
  ) return 'thankyou';

  if (page?.table) return 'table';
  if (page?.chart) return 'chart';
  if (page?.imageUrl) return 'imageText';

  if (['text_image', 'image_text', 'imagetext'].includes(layout)) return 'imageText';
  if (['twocolumn', 'two_column', 'split_columns'].includes(layout)) return 'twoColumn';
  if (['quote', 'big_quote'].includes(layout)) return 'quote';
  // Không bao giờ vẽ khung hình trống khi không có dữ liệu bảng/biểu đồ.
  if (layout === 'text_table') return page?.table ? 'table' : 'content';
  if (layout === 'text_chart') return page?.chart ? 'chart' : 'content';
  return page?.pageIndex === 0 && !layout ? 'title' : 'content';
}

// Chiều ngược lại: kiểu slide của trình soạn thành tên bố cục backend lưu.
export function frontendLayoutToBackend(slide) {
  if (slide?.table || slide?.type === 'table') return 'text_table';
  if (slide?.chart || slide?.type === 'chart') return 'text_chart';

  return {
    title: 'title',
    content: 'text_only',
    imageText: 'text_image',
    twoColumn: 'split_columns',
    quote: 'big_quote',
    thankyou: 'thankyou',
  }[slide?.type] || 'text_only';
}

// Tách chuỗi thành các dòng không rỗng.
function splitText(value) {
  return String(value || '').split(/\r?\n+/).map((item) => item.trim()).filter(Boolean);
}

// Lấy các dòng chữ thuần từ HTML của ô soạn (mỗi li, p, div, tiêu đề hoặc br là một dòng). Dùng DOMParser khi có,
// còn không (môi trường test) thì bỏ thẻ bằng biểu thức chính quy.
export function slideTextLines(html) {
  const separated = String(html || '').replace(/<\/(?:li|p|div|h[1-6])>/gi, '\n').replace(/<br\s*\/?>/gi, '\n');
  let text;
  if (typeof DOMParser !== 'undefined') {
    text = new DOMParser().parseFromString(separated, 'text/html').body.textContent || '';
  } else {
    text = separated.replace(/<[^>]+>/g, '').replace(/&nbsp;|&#160;/gi, ' ')
      .replace(/&lt;/gi, '<').replace(/&gt;/gi, '>').replace(/&quot;/gi, '"').replace(/&#39;/gi, "'").replace(/&amp;/gi, '&');
  }
  return text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
}

// Chuẩn hóa chữ để so sánh hai ô: bỏ thẻ, gộp khoảng trắng, chữ thường.
function normalizeElementText(value) {
  return slideTextLines(value).join(' ')
    .replace(/\s+/g, ' ')
    .trim()
    .toLocaleLowerCase('vi');
}

// Các phần tử canvas đã lưu của trang (rỗng nếu trang chưa có canvas, khi đó sẽ sinh từ mẫu).
function currentElements(page, bullets) {
  const elements = Array.isArray(page?.elements) ? page.elements : [];
  if (!elements.length) return [];

  const titleElement = elements.find((element) => element?.type === 'text' && element?.role === 'title');
  const bodyElement = elements.find((element) => element?.type === 'text' && element?.role === 'body');
  const bodyContent = orderedBodyElements(elements)
    .map((element) => element.content).join(' ');
  const frontendType = backendLayoutToFrontend(page);
  const isBoundarySlide = frontendType === 'title' || frontendType === 'thankyou';
  const isLegacyBoundaryTextCanvas = isBoundarySlide
    && elements.length > 0
    && elements.every((element) => (
      element?.type === 'text'
      && ['title', 'body'].includes(element?.role)
    ))
    && Number(titleElement?.style?.fontSize || 0) <= 40
    && String(titleElement?.style?.textAlign || 'left') === 'left'
    && (
      !bodyElement
      || (
        Number(bodyElement?.style?.fontSize || 0) <= 22
        && String(bodyElement?.style?.textAlign || 'left') === 'left'
      )
    );
  if (isLegacyBoundaryTextCanvas) return [];
  const genericCanvasLayout = titleElement
    && titleElement.x === 64
    && [44, 48].includes(Number(titleElement.y))
    && (!bodyElement || (
      bodyElement.x === 64
      && [112, 140].includes(Number(bodyElement.y))
    ));
  // Migrate only the old generic boundary layout. Custom user positioning
  // does not match these coordinates and remains untouched.
  if (isBoundarySlide && genericCanvasLayout) return [];
  const legacyDefaultLayout = titleElement
    && Number(titleElement?.style?.fontSize) === 36
    && titleElement.x === 64
    && titleElement.y === 48
    && (!bodyElement || (Number(bodyElement?.style?.fontSize) === 20 && bodyElement.y === 140));
  if (legacyDefaultLayout) return [];
  const expectedTitle = normalizeElementText(page?.title);
  const expectedBody = normalizeElementText(bullets.join(' '));
  // On the canvas a two-column slide shows each column heading once, above its points.
  const groupedBody = frontendType === 'twoColumn'
    ? normalizeElementText(parseTwoColumns(bullets).flatMap((column) => [column.heading, ...column.points]).join(' '))
    : '';

  // AI revision updates semantic fields first. Do not let persisted editor
  // elements from the previous revision hide that newer content.
  if (titleElement && expectedTitle && normalizeElementText(titleElement.content) !== expectedTitle) return [];
  const shownBody = normalizeElementText(bodyContent);
  if (bodyElement && expectedBody && shownBody !== expectedBody && shownBody !== groupedBody) return [];
  return elements;
}

// Slide hai cột mang tiêu đề cột trong gạch đầu dòng ("Tiêu đề — ý"). Bước làm sạch chữ của ai-service đổi dấu gạch
// dài thành gạch nối thường nên đọc cả hai; gạch nối chỉ được tính khi cho ra đúng hai tiêu đề dùng chung cho mọi ý
// (một câu "A - b" lẻ chỉ là chữ).
function groupByHeading(bullets, separator) {
  const groups = [];
  for (const bullet of bullets) {
    const text = String(bullet);
    const at = text.indexOf(separator);
    if (at <= 0) return null;
    const heading = text.slice(0, at).trim();
    const content = text.slice(at + separator.length).trim();
    if (!heading || !content) return null;
    let group = groups.find((item) => item.heading === heading);
    if (!group) {
      group = { heading, points: [] };
      groups.push(group);
    }
    group.points.push(content);
  }
  return groups;
}

// Chia gạch đầu dòng thành hai cột {heading, points}; không có tiêu đề thì chia đôi và để trống tiêu đề.
export function parseTwoColumns(bullets) {
  for (const separator of [' — ', ' – ', ' - ']) {
    const groups = groupByHeading(bullets, separator);
    if (groups && groups.length === 2) return groups;
  }
  // Không đọc được tiêu đề: hai cột thường, không bịa tên cho chúng.
  const half = Math.ceil(bullets.length / 2);
  return [
    { heading: '', points: bullets.slice(0, half) },
    { heading: '', points: bullets.slice(half) },
  ];
}

// Trên canvas, tiêu đề cột của slide hai cột là các dòng riêng (li.slide-section-label). Khi lưu, mỗi ý lại mang
// tiêu đề của nó ("Tiêu đề — ý") để slide vẫn đọc ra hai cột với ai-service và lần mở sau. Trả null nếu phần thân
// không có tiêu đề để khôi phục.
export function columnBulletsFromHtml(html) {
  const items = [...String(html || '').matchAll(/<li\b([^>]*)>([\s\S]*?)<\/li>/gi)];
  if (!items.some(([, attributes]) => /slide-section-label/.test(attributes))) return null;
  let heading = '';
  const bullets = [];
  items.forEach(([, attributes, inner]) => {
    const text = slideTextLines(inner).join(' ');
    if (!text) return;
    if (/slide-section-label/.test(attributes)) heading = text;
    else bullets.push(heading ? `${heading} — ${text}` : text);
  });
  return bullets;
}

// Đổi nội dung slide (theo kiểu của nó) thành mảng gạch đầu dòng để lưu vào cột bullets.
function serializeBullets(slide) {
  if (slide.type === 'imageText') return splitText(slide.text);
  if (slide.type === 'twoColumn') {
    const columns = [slide.left, slide.right].filter(Boolean);
    return columns.flatMap((column) => (column.points || []).map((point) => (column.heading ? `${column.heading} — ${point}` : point)));
  }
  if (slide.type === 'quote') {
    const attribution = [slide.author, slide.role].filter(Boolean).join(', ');
    return [slide.quote, attribution ? `— ${attribution}` : ''].filter(Boolean);
  }
  if (slide.type === 'thankyou' && Array.isArray(slide.bullets) && slide.bullets.length) return slide.bullets;
  if (slide.type === 'title' || slide.type === 'thankyou') {
    return [slide.subtitle, slide.contact].filter(Boolean);
  }
  return Array.isArray(slide.bullets) ? slide.bullets : [];
}

// Đổi một trang backend thành slide của trình soạn: kiểu, chữ, bảng, biểu đồ, ảnh và các phần tử canvas.
export function formatSlidePage(page, { presentationMode = 'presentation', theme } = {}) {
  const bullets = parseBullets(page);
  const type = backendLayoutToFrontend(page);
  const joinedText = bullets.join('\n');
  const [leftColumn, rightColumn] = parseTwoColumns(bullets);
  const attribution = type === 'quote' ? String(bullets[1] || '').replace(/^—\s*/, '').split(/,\s*/, 2) : [];

  const imageFit = page?.richText?._imageFit || inferImageFit(page);
  const elements = currentElements(page, bullets).map((element) => {
    if (element?.type !== 'image' || element.fitExplicit) return element;
    return {
      ...element,
      objectFit: inferImageFit({ ...page, imageUrl: element.src || page?.imageUrl }),
    };
  });

  const formatted = {
    id: page.id,
    type,
    title: page.title || page.table?.title || '',
    bullets,
    subtitle: page.subtitle || ((type === 'title' || type === 'thankyou') ? bullets[0] || '' : ''),
    contact: type === 'thankyou' ? bullets[1] || '' : '',
    left: type === 'twoColumn' ? leftColumn : null,
    right: type === 'twoColumn' ? rightColumn : null,
    imageEmoji: '✨',
    text: page.content || joinedText,
    quote: type === 'quote' ? bullets[0] || '' : '',
    author: type === 'quote' ? attribution[0] || 'Expert' : '',
    role: page.role || (type === 'quote' ? attribution[1] || 'Chuyên gia' : 'Chuyên gia'),
    imagePrompt: page.imagePrompt || '',
    imageUrl: page.imageUrl || '',
    pageIndex: page.pageIndex,
    chart: page.chart || null,
    table: page.table || null,
    richText: page.richText || {},
    elements: normalizeBoundaryElements(normalizeTableElements(elements), type, theme),
    imageFit,
    notes: page.notes || '',
    primaryVisual: page.primaryVisual || '',
    likelyMultiPptxSlides: page.likelyMultiPptxSlides || false,
    pedagogicalRole: page.pedagogicalRole || '',
    sourcePages: Array.isArray(page.sourcePages) ? page.sourcePages : [],
    presentationMode: String(
      page.presentationMode || page.presentation_mode || presentationMode || 'presentation'
    ).toLowerCase(),
  };
  if (ADAPTIVE_TEMPLATES.has(theme) && !['title', 'thankyou', 'quote'].includes(type)
    && isLegacyGeneratedLayout(formatted.elements)) {
    // An already saved deck of the first generator returns to the plain arrangement it was made for.
    const plain = { ...formatted, richText: { _layoutVariant: 'classic', ...formatted.richText } };
    return { ...formatted, elements: reflowSlideTemplate(plain, theme).elements };
  }
  return formatted;
}

// Phụ đề bìa phải là phụ đề, không phải câu định nghĩa: nếu phụ đề hiện có trông như định nghĩa (rỗng, quá 150 ký tự,
// hoặc mở đầu bằng nhãn kiểu "Định nghĩa: …") thì thay bằng phụ đề dựng từ chủ đề của tiêu đề. Trả về {subtitle, replaced}.
function polishedCoverSubtitle(slide) {
  const current = String(slide?.subtitle || '').trim();
  const plain = current.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  const folded = plain.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  // Phụ đề mở đầu bằng nhãn ("Định nghĩa: …", "AI: a system that…") là một định nghĩa bị đặt lên bìa. Dấu hai chấm
  // ở giữa câu ("A · B: C") hay cụm như "Khái niệm, phân loại và ví dụ" thì không phải.
  const definitionLike = !plain
    || plain.length > 150
    || /^[^:·|–-]{2,40}:/.test(plain)
    || /^(dinh nghia|khai niem|definition|defined as)\s*[:：-]/.test(folded);
  if (!definitionLike) return { subtitle: plain, replaced: false };

  const rawTitle = String(slide?.title || '').trim();
  const topic = rawTitle
    .replace(/^\s*(giới thiệu|tổng quan)\s+(về\s+)?/i, '')
    .replace(/^\s*(introduction|overview)\s+(to|of)\s+/i, '')
    .trim() || rawTitle;
  const vietnamese = /[ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]/i.test(rawTitle + plain);
  return {
    subtitle: vietnamese
      ? `Khám phá ${topic} qua các nội dung trọng tâm và góc nhìn thực tiễn.`
      : `Explore ${topic} through its key ideas and practical perspectives.`,
    replaced: true,
  };
}

// Đổi cả bài thành slide của trình soạn. Chế độ (bài giảng hay thuyết trình) lấy theo thứ tự: tham số truyền vào,
// dữ liệu của các trang, rồi suy từ việc trang có vai trò sư phạm hoặc trang nguồn hay không.
export function formatSlideDeck(pages, presentationMode = '', theme) {
  const source = Array.isArray(pages) ? pages : [];
  const explicitMode = String(presentationMode || '').trim().toLowerCase();
  const pageMode = source
    .map((page) => String(page?.presentationMode || page?.presentation_mode || '').trim().toLowerCase())
    .find((mode) => mode === 'lecture' || mode === 'presentation');
  const hasLectureMetadata = source.some((page) => (
    Boolean(page?.pedagogicalRole || page?.pedagogical_role)
    || (Array.isArray(page?.sourcePages || page?.source_pages) && (page.sourcePages || page.source_pages).length > 0)
  ));
  const effectiveMode = explicitMode === 'lecture' || explicitMode === 'presentation'
    ? explicitMode
    : pageMode || (hasLectureMetadata ? 'lecture' : 'presentation');
  const slides = source.map((page) => formatSlidePage(page, { presentationMode: effectiveMode, theme }));
  if (!slides.length) return slides;

  // Slide bìa và kết cũng là canvas thường. Mọi thứ người dùng đã đặt, đổi cỡ hay đổi kiểu phải còn sau khi tải lại,
  // nên phần tử đã lưu được giữ nguyên; chỉ slide chưa có canvas mới được sinh (và làm đẹp phụ đề).
  const first = slides[0];
  const hasCanvas = (slide) => Array.isArray(slide?.elements) && slide.elements.length > 0;
  if (hasCanvas(first)) {
    slides[0] = { ...first, type: 'title' };
  } else {
    const cover = polishedCoverSubtitle(first);
    slides[0] = { ...first, type: 'title', subtitle: cover.subtitle, bullets: [cover.subtitle], elements: [] };
  }

  if (slides.length > 1) {
    const lastIndex = slides.length - 1;
    const rawLast = source[lastIndex] || {};
    const last = slides[lastIndex];
    const rawLayout = String(rawLast.layout || '').toLowerCase();
    const rawRole = String(rawLast.pedagogicalRole || '').toLowerCase();
    const closingTitle = String(rawLast.title || last.title || '').toLocaleLowerCase('vi');
    const isClosing = fitsClosingComposition(rawLast) && (
      ['thankyou', 'thank_you'].includes(rawLayout)
      || (
        rawRole === 'summary'
        && /(tổng kết|kết luận|hỏi đáp|cảm ơn|summary|conclusion|thank|q&a)/i.test(closingTitle)
      )
    );
    if (isClosing) slides[lastIndex] = { ...last, type: 'thankyou' };
  }

  // Old-generator covers and closings return to the current composition once.
  if (ADAPTIVE_TEMPLATES.has(theme)) {
    [0, slides.length - 1].forEach((index) => {
      const slide = slides[index];
      if (slide && ['title', 'thankyou'].includes(slide.type) && hasLegacyBoundaryLayout(slide.elements || [])) {
        slides[index] = { ...slide, elements: reflowSlideTemplate(slide, theme).elements };
      }
    });
  }

  return slides;
}

// Đổi slide của trình soạn thành dữ liệu gửi backend lưu (tiêu đề, gạch đầu dòng, bố cục, phần tử canvas...).
export function toSlidePageUpdate(slide) {
  slide = { ...slide, elements: normalizeBoundaryElements(normalizeTableElements(slide.elements), slide.type) };
  const elementTitle = slide.elements?.find((element) => element.role === 'title' && element.type === 'text');
  const bodyElements = orderedBodyElements(slide.elements);
  const plainText = (html) => slideTextLines(html).join(' ');
  const semanticTitle = elementTitle ? plainText(elementTitle.content) : slide.title;
  const columnBullets = slide.type === 'twoColumn' && bodyElements.length
    ? columnBulletsFromHtml(bodyElements.map((element) => element.content).join(''))
    : null;
  let semanticBullets = columnBullets || (bodyElements.length
    ? bodyElements.flatMap((element) => slideTextLines(element.content))
    : serializeBullets(slide));
  // Points a table already holds are not shown beside it, but they stay in the slide's data.
  if (!columnBullets && bodyElements.length && slide.table && Array.isArray(slide.bullets) && slide.bullets.length) {
    const shown = bulletsBesideTable(slide.bullets, slide.table);
    const kept = slide.bullets.filter((bullet) => !shown.includes(bullet));
    const unchanged = shown.length === semanticBullets.length && shown.every((bullet, i) => slideTextLines(bullet).join(' ') === semanticBullets[i]);
    if (kept.length) semanticBullets = unchanged ? slide.bullets : [...semanticBullets, ...kept];
  }
  const richText = {
    ...(slide.richText || {}),
    ...(slide.imageFit ? { _imageFit: slide.imageFit } : {}),
  };
  return {
    id: slide.id,
    title: semanticTitle,
    bullets: semanticBullets,
    notes: slide.notes || '',
    imageUrl: slide.imageUrl || '',
    layout: frontendLayoutToBackend(slide),
    chart: slide.chart || null,
    table: slide.table || null,
    richText,
    elements: Array.isArray(slide.elements) ? slide.elements : [],
    primaryVisual: slide.table ? 'table' : slide.chart ? 'chart' : slide.primaryVisual || '',
    likelyMultiPptxSlides: slide.likelyMultiPptxSlides || false,
    pedagogicalRole: slide.pedagogicalRole || '',
    sourcePages: Array.isArray(slide.sourcePages) ? slide.sourcePages : [],
  };
}
