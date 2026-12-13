import test from 'node:test';
import assert from 'node:assert/strict';
import { backendLayoutToFrontend } from '../src/utils/slideMapping.js';

test('a summary of up to four points keeps the closing composition; a longer one becomes a content slide', () => {
  const page = { pageIndex: 5, layout: 'thankyou', pedagogicalRole: 'summary', title: 'Tổng kết', bullets: ['a', 'b', 'c', 'd'] };
  assert.equal(backendLayoutToFrontend(page), 'thankyou');
  assert.equal(backendLayoutToFrontend({ ...page, bullets: ['a', 'b', 'c', 'd', 'e'] }), 'content');
});

test('a short closing keeps the closing composition', () => {
  assert.equal(backendLayoutToFrontend({ pageIndex: 5, layout: 'thankyou', bullets: ['Cảm ơn quý vị', 'email@example.com'] }), 'thankyou');
  assert.equal(backendLayoutToFrontend({ pageIndex: 5, layout: 'thankyou', bullets: '["Cảm ơn"]' }), 'thankyou');
});

test('a closing in a card layout numbers its points, keeps every one, and sits below the title in every theme', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const { ADAPTIVE_TEMPLATES } = await import('../src/utils/templateLayouts.js');
  const points = ['Thời gian: 1914–1918', 'Phạm vi: châu Âu và nhiều mặt trận', 'Hậu quả: hơn 15 triệu người chết'];
  for (const theme of ADAPTIVE_TEMPLATES) {
    for (const variant of ['closing-cards', 'closing-split']) {
      const slide = { id: 'c', type: 'thankyou', title: 'Tổng kết bài học', bullets: points, richText: { _layoutVariant: variant } };
      const { elements } = reflowSlideTemplate(slide, theme);
      const title = elements.find((el) => el.role === 'title');
      const body = elements.find((el) => el.role === 'body');
      assert.match(body.content, /class="[^"]*slide-takeaways/, `${theme} ${variant}`);
      points.forEach((point) => assert.ok(body.content.includes(point.split(':')[0]), `${theme} ${variant} keeps "${point}"`));
      assert.ok(body.style.fontSize >= 16, `${theme} ${variant} font ${body.style.fontSize}`);
      assert.ok(body.y + body.height <= 540 && title.y >= 0, `${theme} ${variant} stays on the slide`);
      const apart = title.x + title.width <= body.x || title.y + title.height <= body.y;
      assert.ok(apart, `${theme} ${variant} title and points do not overlap`);
    }
  }
});

test('a worked example is laid out as numbered steps down a line, and the steps fit the slide', async () => {
  const { suggestVariant, previewVariantRects } = await import('../src/utils/templateLayouts.js');
  const steps = ['Đọc đề và ghi dữ kiện', 'Chọn công thức phù hợp', 'Thay số và tính', 'Kiểm tra đơn vị và kết luận'];
  const slide = { type: 'content', pedagogicalRole: 'worked_example', bullets: steps };
  assert.equal(suggestVariant(slide, 4, 'soft-blue'), 'timeline');
  // A plain concept slide keeps the classic or card rotation.
  assert.notEqual(suggestVariant({ ...slide, pedagogicalRole: 'concept' }, 4, 'soft-blue'), 'timeline');
  const rects = previewVariantRects('text', 'timeline', 'soft-blue');
  const body = rects.find((rect) => rect.role === 'body');
  assert.ok(body.y + body.height <= 500, 'the steps stay above the bottom margin');
});

test('points that each open with a figure become large numbers; a numbered list does not', async () => {
  const { suggestVariant } = await import('../src/utils/templateLayouts.js');
  const figures = { type: 'content', bullets: ['62% hài lòng với phòng ở', '41% muốn thêm giờ tự học', '28% phàn nàn về wifi'] };
  assert.equal(suggestVariant(figures, 2, 'soft-blue'), 'stats');
  const numbered = { type: 'content', bullets: ['1. Đọc đề', '2. Chọn công thức', '3. Thay số'] };
  assert.notEqual(suggestVariant(numbered, 2, 'soft-blue'), 'stats');
  const mixed = { type: 'content', bullets: ['62% hài lòng', 'Nhiều sinh viên muốn thêm giờ tự học', '28% phàn nàn về wifi'] };
  assert.notEqual(suggestVariant(mixed, 2, 'soft-blue'), 'stats');
});

test('a wide picture in the side column moves to the wide layout, unless the user placed it or chose a layout', async () => {
  const { reflowSlideTemplate, panoramaLayout } = await import('../src/utils/slideElements.js');
  const slide = { type: 'imageText', title: 'Ví dụ thực tế: Một ngày mưa ở vùng núi', imageUrl: 'x',
    bullets: ['Buổi sáng: nước bay hơi', 'Buổi trưa: mây và mưa', 'Di chuyển: dòng chảy xuống thung lũng', 'Kết quả: nước ngầm'] };
  const laid = reflowSlideTemplate(slide, 'soft-blue');
  const wide = panoramaLayout(laid, laid.elements, 'soft-blue', 3);
  assert.equal(wide.richText._layoutVariant, 'image-top');
  const image = wide.elements.find((el) => el.type === 'image');
  const body = wide.elements.find((el) => el.role === 'body');
  assert.ok(image.width > 800 && image.y < body.y, 'the picture spans the slide above the text');
  assert.equal(body.content, laid.elements.find((el) => el.role === 'body').content, 'the text is kept as it was');
  // A picture of ordinary shape, one the user moved, or a layout the user chose stays as it is.
  assert.equal(panoramaLayout(laid, laid.elements, 'soft-blue', 1.4), null);
  const moved = laid.elements.map((el) => (el.type === 'image' ? { ...el, x: el.x - 60 } : el));
  assert.equal(panoramaLayout(laid, moved, 'soft-blue', 3), null);
  const chosen = { ...laid, richText: { ...(laid.richText || {}), _layoutVariant: 'image-right' } };
  assert.equal(panoramaLayout(chosen, laid.elements, 'soft-blue', 3), null);
});

test('a picture in the wide layout gets a box of its own shape, centred, once', async () => {
  const { reflowSlideTemplate, panoramaLayout } = await import('../src/utils/slideElements.js');
  const slide = { type: 'imageText', title: 'Ví dụ thực tế', imageUrl: 'x', bullets: ['Một', 'Hai'],
    richText: { _layoutVariant: 'image-top' } };
  const laid = reflowSlideTemplate(slide, 'soft-blue');
  const shaped = panoramaLayout(laid, laid.elements, 'soft-blue', 3);
  const image = shaped.elements.find((el) => el.type === 'image');
  assert.ok(Math.abs(image.width / image.height - 3) < 0.05, 'the box has the picture shape');
  assert.ok(Math.abs(image.x + image.width / 2 - 480) <= 1, 'centred on the slide');
  assert.equal(panoramaLayout({ ...laid, richText: shaped.richText }, shaped.elements, 'soft-blue', 3), null);
});

test('a long program is set beside the points, shows all its lines, and never runs over the text or off the slide', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const { ADAPTIVE_TEMPLATES } = await import('../src/utils/templateLayouts.js');
  const program = [
    'data = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]', 'target = 50', 'found = False',
    'for i in range(len(data)):', '    if data[i] == target:', '        found = True', '        print(i)',
    'low = 0', 'high = len(data) - 1', 'while low <= high:', '    mid = (low + high) // 2',
    '    if data[mid] == target:', '        print(mid)', 'count = 0', 'total = 0',
  ];
  const points = ['Tìm kiếm tuyến tính duyệt từng phần tử, chậm với dữ liệu lớn.', 'Tìm kiếm nhị phân cần mảng đã sắp xếp và chia đôi phạm vi.'];
  for (const theme of ADAPTIVE_TEMPLATES) {
    for (const variant of [undefined, 'columns', 'classic']) {
      const slide = { id: 'k', type: 'content', title: 'Ví dụ thực tế: tối ưu tìm kiếm', bullets: [...points, ...program],
        richText: variant ? { _layoutVariant: variant } : {} };
      const { elements } = reflowSlideTemplate(slide, theme);
      const body = elements.find((el) => el.role === 'body');
      const code = elements.find((el) => el.role === 'code');
      assert.ok(code, `${theme} ${variant} has a code block`);
      assert.ok(code.style.fontSize >= 11, `${theme} ${variant} code font ${code.style.fontSize}`);
      assert.ok(code.y + code.height <= 540, `${theme} ${variant} code stays on the slide`);
      const apart = body.x + body.width <= code.x + 1 || body.y + body.height <= code.y + 1 || code.x + code.width <= body.x + 1;
      assert.ok(apart, `${theme} ${variant} points and code do not overlap`);
      assert.ok(program.length * code.style.fontSize * 1.45 <= code.height + 6, `${theme} ${variant} all ${program.length} lines fit`);
    }
  }
});

test('a program written as one multi-line bullet is one code block, including lines no pattern would recognise', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const program = ['class Stack:', '    def __init__(self):', '        self.items = []', '    def pop(self):', '        if not self.items:', '            raise IndexError("rỗng")', '        else:', '            return self.items.pop()', '# kiểm tra', 'break'].join('\n');
  const slide = { id: 'p', type: 'content', title: 'Cài đặt ngăn xếp', bullets: ['Ngăn xếp cài bằng mảng với biến đỉnh.', program] };
  const { elements } = reflowSlideTemplate(slide, 'soft-blue');
  const code = elements.find((el) => el.role === 'code');
  const body = elements.find((el) => el.role === 'body');
  assert.ok(code, 'has a code block');
  ['else:', '# kiểm tra', 'break', 'raise IndexError'].forEach((line) => assert.ok(code.content.includes(line), `code keeps "${line}"`));
  ['else:', 'break', 'raise IndexError'].forEach((line) => assert.ok(!body.content.includes(line), `"${line}" is not a stray bullet`));
});

test('a long explanation beside a table widens its column and stays on the slide, in every theme', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const { ADAPTIVE_TEMPLATES } = await import('../src/utils/templateLayouts.js');
  const step = 'Bước: Do lớp bê tông không thấm, lượng nước thấm vào đất giảm xuống gần 0 mm/giờ so với vùng tự nhiên.';
  const table = { headers: ['Yếu tố', 'Tự nhiên', 'Đô thị'], rows: [['Mưa', '50', '50'], ['Thấm', '40', '0'], ['Chảy mặt', '10', '50']] };
  for (const theme of ADAPTIVE_TEMPLATES) {
    const slide = { id: 'd', type: 'content', title: 'Ví dụ thực tế: vòng tuần hoàn tại đô thị lớn', bullets: Array(6).fill(step), table };
    const { elements } = reflowSlideTemplate(slide, theme);
    const body = elements.find((el) => el.role === 'body');
    const grid = elements.find((el) => el.type === 'table');
    // The text's own height, not the box's: a clipped box always ends on the slide.
    const size = body.style.fontSize;
    const perLine = Math.floor((body.width - 16 - 1.75 * size) / (size * 0.55));
    const needed = slide.bullets.reduce((sum, point) => sum + Math.ceil(point.length / perLine) * size * 1.5, 0);
    assert.ok(needed <= body.height + size, `${theme} text needs ${Math.round(needed)}px, box ${body.height}px`);
    assert.ok(body.x + body.width <= grid.x || body.x >= grid.x + grid.width || body.y + body.height <= grid.y, `${theme} no overlap`);
  }
});

test('points that open with their own label are set as cards', async () => {
  const { suggestVariant } = await import('../src/utils/templateLayouts.js');
  const bullets = ['Chỉ 41% sinh viên hài lòng.', 'Vấn đề: rác thải, mùi hôi', 'Nguyên nhân: dọn chưa đủ', 'Giải pháp: tăng tần suất'];
  assert.equal(suggestVariant({ type: 'content', bullets }, 1, 'soft-blue'), 'cards');
});

test('a newly generated slide is laid out by its content; a saved one keeps its layout', async () => {
  const { formatSlideDeck } = await import('../src/utils/slideMapping.js');
  const bullets = ['Chỉ 41% sinh viên hài lòng.', 'Vấn đề: rác thải, mùi hôi', 'Nguyên nhân: dọn chưa đủ', 'Giải pháp: tăng tần suất'];
  const { createElementsFromSlide } = await import('../src/utils/slideElements.js');
  const pages = [0, 1, 2].map((pageIndex) => ({ id: `p${pageIndex}`, pageIndex, title: 'Vệ sinh', bullets, layout: 'content' }));
  const slide = formatSlideDeck(pages, '', 'soft-blue')[1];
  const body = createElementsFromSlide(slide, 'soft-blue').find((el) => el.role === 'body');
  assert.match(body.content, /slide-cards/);
});

test('a long trace with a short program sits beside the program at a readable size', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const steps = Array.from({ length: 10 }, (_, i) => `${i + 1}. temp=${i}: ${i} < 0 is False. count remains 0.`);
  const program = 'temps = [15, -2, 8]\ncount = 0\nfor temp in temps:\n    if temp < 0:\n        count += 1\nprint(count)';
  const slide = { id: 't', type: 'content', title: 'Worked example', bullets: [...steps, program] };
  const { elements } = reflowSlideTemplate(slide, 'soft-blue');
  const body = elements.find((el) => el.role === 'body');
  const code = elements.find((el) => el.role === 'code');
  assert.ok(code, 'the program is a code block');
  assert.ok(body.style.fontSize >= 13, `font ${body.style.fontSize}`);
  assert.ok(body.x + body.width <= code.x || body.y + body.height <= code.y, 'no overlap');
});

test('long points beside a picture widen their column to a readable size, and the picture stays beside them', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const point = 'Chiều ngày 19 tháng 8 năm 1945, hàng chục vạn người dân quy tụ tại quảng trường Nhà hát Lớn Hà Nội cho cuộc mít tinh lớn chưa từng có.';
  const slide = { type: 'imageText', title: 'Diễn biến khởi nghĩa tại Hà Nội', imageUrl: 'x', bullets: Array(5).fill(point),
    richText: { _layoutVariant: 'image-right' } };
  const { elements } = reflowSlideTemplate(slide, 'soft-blue');
  const body = elements.find((el) => el.role === 'body');
  const image = elements.find((el) => el.type === 'image');
  assert.ok(body.style.fontSize >= 13.5, `text at ${body.style.fontSize}px`);
  assert.ok(body.x + body.width <= image.x, 'no overlap');
  assert.ok(image.width >= 200, `picture ${image.width}px wide`);
});

test('a few short cards sit in the middle of the free space, not under the title with the slide half empty', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const slide = { type: 'content', title: 'Động cơ của chu trình: Năng lượng Mặt Trời',
    bullets: ['Mặt Trời làm nóng nước biển.', 'Bay hơi từ đại dương chiếm 86%.', 'Thăng hoa ở vùng cực.'],
    richText: { _layoutVariant: 'cards' } };
  const { elements } = reflowSlideTemplate(slide, 'soft-blue');
  const title = elements.find((el) => el.role === 'title');
  const body = elements.find((el) => el.role === 'body');
  const above = body.y - (title.y + title.height);
  const below = 540 - (body.y + body.height);
  assert.ok(above > 60 && below > 60, `above ${above}px, below ${below}px`);
});

test('a SQL query written over several lines is one code block, and a prose list ending in ";" is not', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  // Bài SQL JOIN 13/12: the query's FROM and LEFT JOIN lines showed as stray bullets.
  const query = ['SELECT Customers.CustomerName, Orders.OrderID', 'FROM Customers', 'LEFT JOIN Orders ON Customers.CustomerID = Orders.CustomerID'].join('\n');
  const slide = { id: 'q', type: 'content', title: 'LEFT JOIN', bullets: ['Bước 1: duyệt từng khách hàng.', 'Bước 2: tìm đơn khớp mã.', query] };
  const { elements } = reflowSlideTemplate(slide, 'soft-blue');
  const code = elements.find((el) => el.role === 'code');
  const body = elements.find((el) => el.role === 'body');
  assert.ok(code && code.content.includes('LEFT JOIN Orders'), 'the query is a code block');
  assert.ok(!body.content.includes('FROM Customers'), 'FROM is not a stray bullet');
  const prose = { id: 'r', type: 'content', title: 'Ý chính', bullets: ['Nước gồm:\nhiđro;\noxi;\nvà khoáng chất.'] };
  assert.ok(!reflowSlideTemplate(prose, 'soft-blue').elements.some((el) => el.role === 'code'), 'a prose list stays text');
});

test('long takeaways beside the closing panel become a readable list instead of 13px cards', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const slide = { id: 's', type: 'thankyou', title: 'Lesson summary', bullets: [
    'Market prices and quantities are determined by the interplay of the Law of Demand and the Law of Supply.',
    'Equilibrium represents the balance point where buyer intentions and seller capabilities align perfectly.',
    'Distinguishing between movements along curves caused by price and shifts caused by external factors is essential.',
    'Algebraic models allow us to quantify these relationships and predict market outcomes.'] };
  const body = reflowSlideTemplate(slide, 'soft-blue').elements.find((el) => el.role === 'body');
  assert.ok(Number(body.style.fontSize) >= 16, `body is ${body.style.fontSize}px`);
  const short = { ...slide, bullets: ['Cung giảm thì giá tăng.', 'Cầu tăng thì giá tăng.', 'Cân bằng khi cung bằng cầu.'] };
  assert.match(reflowSlideTemplate(short, 'soft-blue').elements.find((el) => el.role === 'body').content, /slide-takeaways/, 'short takeaways keep their cards');
});
