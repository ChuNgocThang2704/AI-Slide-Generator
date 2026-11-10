import test from 'node:test';
import assert from 'node:assert/strict';
import { hasOwnOrnaments, themeOrnaments } from '../src/utils/themeOrnaments.js';
import { parseThemeCode, serializeThemeSpec, withThemeSpec, makeThemeCode } from '../src/utils/generatedTheme.js';
import { shapeInfo } from '../src/utils/shapeLibrary.js';
import { artToElements, isBackdrop, withoutTemplateArt } from '../src/utils/templateArt.js';
import { applyCustomTemplateResult } from '../src/utils/templateSwitching.js';
import { reflowSlideTemplate } from '../src/utils/slideElements.js';

const codeWith = (decor) => withThemeSpec(makeThemeCode('Cà phê'), { decor });

test('every decoration kind of a generated theme becomes real shapes, and "none" becomes nothing', () => {
  const counts = {};
  for (let decor = 0; decor <= 18; decor += 1) {
    const ornaments = themeOrnaments(codeWith(decor));
    counts[decor] = ornaments.length;
    ornaments.forEach((el) => {
      assert.equal(el.type, 'shape');
      assert.equal(el.ornament, true);
      assert.ok(shapeInfo(el.shape).id === el.shape, `${el.shape} exists in the catalogue`);
      assert.ok(el.width > 0 && el.height > 0);
      assert.ok(el.opacity > 0 && el.opacity <= 1, `opacity ${el.opacity}`);
    });
  }
  assert.equal(counts[6], 0, 'none draws nothing');
  for (let decor = 0; decor <= 18; decor += 1) if (decor !== 6) assert.ok(counts[decor] >= 2, `kind ${decor} has pieces`);
  assert.deepEqual(themeOrnaments('soft-blue'), [], 'built-in themes have no shape ornaments');
});

test('the "none" decoration survives the code round trip and is never picked by chance', () => {
  const none = codeWith(6);
  assert.equal(parseThemeCode(none).decor, 6);
  assert.equal(serializeThemeSpec(parseThemeCode(none)), none);
  for (let i = 0; i < 300; i += 1) assert.notEqual(parseThemeCode(makeThemeCode(`chủ đề ${i}`, i)).decor, 6);
});

test('ornament pieces get fresh ids on every call so slides never share an element id', () => {
  const a = themeOrnaments(codeWith(0));
  const b = themeOrnaments(codeWith(0));
  assert.equal(new Set([...a, ...b].map((el) => el.id)).size, a.length + b.length);
});

test('a slide keeps its ornaments through a re-layout, and hasOwnOrnaments sees them', () => {
  const base = reflowSlideTemplate({ id: 's', type: 'content', title: 'Tiêu đề', bullets: ['Ý một', 'Ý hai'], elements: [], richText: {} }, 'soft-blue');
  const ornaments = themeOrnaments(codeWith(2));
  const slide = { ...base, richText: { _noOrnaments: true }, elements: [...ornaments, ...base.elements] };
  assert.equal(hasOwnOrnaments(slide), true);
  const again = reflowSlideTemplate({ ...slide, richText: { ...slide.richText, _layoutVariant: 'columns' } }, 'soft-blue');
  ornaments.forEach((o) => assert.ok(again.elements.some((el) => el.id === o.id), `${o.id} kept`));
  assert.equal(again.elements.slice(0, ornaments.length).every((el) => el.ornament), true, 'ornaments stay behind the content');
  assert.equal(hasOwnOrnaments(base), false);
});

test('uploaded-template art becomes editable elements; the backdrop stays a layer', () => {
  const decor = [
    { id: 'bg', type: 'shape', role: 'background', x: 0, y: 0, width: 960, height: 540, fill: '#123456' },
    { id: 'pic', type: 'image', role: 'decoration', x: 500, y: 40, width: 300, height: 400, src: '/template/public/assets/t/a.png', style: { flipX: true, cropL: 0.1 } },
    { id: 'orb', type: 'shape', role: 'decoration', x: 600, y: -4, width: 500, height: 500, fill: '#5284ff', style: { borderRadius: '50%' } },
    { id: 'full', type: 'image', role: 'decoration', x: 0, y: 0, width: 960, height: 540, src: '/template/public/assets/t/bg.png' },
  ];
  assert.deepEqual(decor.filter(isBackdrop).map((d) => d.id), ['bg', 'full']);
  const elements = artToElements(decor);
  assert.equal(elements.length, 2);
  elements.forEach((el) => { assert.equal(el.type, 'art'); assert.equal(el.ornament, true); assert.ok(el.id.startsWith('orn-')); });
  const pic = elements.find((el) => el.artType === 'image');
  assert.equal(pic.src, '/template/public/assets/t/a.png');
  assert.equal(pic.style.flipX, true);
  assert.equal(pic.style.cropL, 0.1, 'crop and flip are kept when the art is adopted');
});

test('applying another uploaded template drops the previous ornaments and the hidden flag', () => {
  const ornaments = artToElements([{ id: 'x', type: 'image', role: 'decoration', x: 500, y: 40, width: 300, height: 400, src: '/a.png' }]);
  const slide = { id: 's', type: 'content', title: 'Tiêu đề', bullets: ['Ý một'], elements: ornaments, richText: { _noOrnaments: true, _decor: [] } };
  const result = applyCustomTemplateResult(slide, { layoutId: 'l', backgroundColor: '#ffffff', titleStyle: { color: '#111' }, bodyStyle: { color: '#222' }, elements: [] }, 'soft-blue');
  assert.equal(result.elements.some((el) => el.ornament), false);
  assert.equal(result.richText._noOrnaments, undefined);
  assert.deepEqual(withoutTemplateArt({ _noOrnaments: true, keep: 1 }), { keep: 1 });
});

test('outline ornaments carry an outline the PPTX export can draw and stay on the slide', () => {
  for (let decor = 7; decor <= 14; decor += 1) {
    themeOrnaments(codeWith(decor)).forEach((el) => {
      if (el.shape === 'path') {
        assert.match(el.path, /^M[\d.\s MLCZ-]+$/, `decor ${decor}: only M/L/C/Z commands`);
        assert.ok(el.fill !== 'transparent' || el.borderWidth > 0, `decor ${decor}: visible`);
      }
      // Pieces may bleed off an edge, but most of each lies on the 960 x 540 canvas.
      const cx = el.x + el.width / 2;
      const cy = el.y + el.height / 2;
      assert.ok(cx > -60 && cx < 1020 && cy > -60 && cy < 600, `decor ${decor}: ${el.shape} at ${cx},${cy}`);
    });
  }
});

test('subjects get composed decorations whose motifs suit them', async () => {
  const { decodeRecipe, FAMILY_MOTIFS } = await import('../src/utils/decorMotifs.js');
  for (let i = 0; i < 20; i += 1) {
    const spec = parseThemeCode(makeThemeCode('Bảo vệ rừng và hệ sinh thái thiên nhiên', i));
    const recipe = decodeRecipe(spec.recipe);
    assert.ok(recipe, 'every new template has a decoration recipe');
    recipe.motifs.forEach((name) => assert.ok(FAMILY_MOTIFS.nature.includes(name), `nature got ${name}`));
  }
});

test('a composed decoration differs from template to template, and the same code always draws the same', () => {
  const layout = (code) => JSON.stringify(themeOrnaments(code).map((p) => [p.path, p.x, p.y, p.width]));
  const codes = Array.from({ length: 12 }, (_, i) => makeThemeCode('Lịch sử cà phê Việt Nam', i));
  assert.equal(new Set(codes.map(layout)).size, codes.length);
  assert.equal(layout(codes[0]), layout(codes[0]));
  codes.forEach((code) => assert.ok(themeOrnaments(code).length >= 5, `${code} is decorated`));
});

test('the AI brief decides the motifs, and a re-roll keeps them but lays them out anew', async () => {
  const { codeFromBrief, rerollDecor } = await import('../src/utils/generatedTheme.js');
  const { decodeRecipe } = await import('../src/utils/decorMotifs.js');
  const brief = { hue: 27, mood: 'light', motifs: ['bean', 'cup'], wash: 'leaf', placement: 'sides', density: 'dense', scale: 'small' };
  const code = codeFromBrief(brief, 'Cà phê Việt Nam');
  const recipe = decodeRecipe(parseThemeCode(code).recipe);
  assert.deepEqual(recipe.motifs, ['bean', 'cup']);
  assert.equal(recipe.wash, 'leaf');
  assert.equal(recipe.placement, 'sides');
  const again = rerollDecor(code, 3);
  assert.notEqual(again, code);
  assert.deepEqual(decodeRecipe(parseThemeCode(again).recipe).motifs, ['bean', 'cup']);
  for (let roll = 1; roll <= 10; roll += 1) {
    assert.equal(decodeRecipe(parseThemeCode(rerollDecor(code, roll)).recipe).wash, 'bean', 'the background motif stays on topic');
  }
  // Unknown motif names from the AI never break the code.
  assert.ok(decodeRecipe(parseThemeCode(codeFromBrief({ hue: 10, motifs: ['<x>', 42] }, 'x')).recipe));
});

test('a template without composed decoration gets motifs for its subject when one is asked for', async () => {
  const { rerollDecor } = await import('../src/utils/generatedTheme.js');
  const { decodeRecipe, FAMILY_MOTIFS } = await import('../src/utils/decorMotifs.js');
  const old = 'gen1.28.1.0.2.3.1.0.1.0';
  for (let roll = 1; roll <= 8; roll += 1) {
    const recipe = decodeRecipe(parseThemeCode(rerollDecor(old, roll, 'Lịch sử cà phê Việt Nam')).recipe);
    recipe.motifs.forEach((name) => assert.ok(FAMILY_MOTIFS.coffee.includes(name), `coffee got ${name}`));
  }
});

test('codes made before composed decorations still read as they did', () => {
  const old = 'gen1.28.1.0.2.3.1.0.1.0';
  const spec = parseThemeCode(old);
  assert.equal(spec.decor, 3);
  assert.equal(spec.recipe, null);
  assert.equal(serializeThemeSpec(spec), old);
});

test('the margin decorations stay clear of every layout, so they show on every slide', async () => {
  const { ornamentsClearOf } = await import('../src/utils/themeOrnaments.js');
  const { LAYOUT_VARIANTS } = await import('../src/utils/templateLayouts.js');
  const s = { title: 'Những thách thức và cơ hội trong tương lai của ngành cà phê Việt Nam giai đoạn 2025-2030', bullets: Array.from({ length: 7 }, (_, i) => `Một ý khá dài để kiểm tra việc xuống dòng ${i}`) };
  const kinds = { text: { type: 'content', ...s }, image: { type: 'imageText', ...s, imageUrl: 'a.jpg' }, data: { type: 'chart', ...s, chart: { type: 'bar', labels: ['A'], series: [{ name: 's', values: [1] }] } } };
  const composed = Array.from({ length: 30 }, (_, i) => makeThemeCode(`chủ đề ${i}`, i));
  for (const kind of ['band', 'sidebar', 'corners', ...composed]) {
    const code = kind.startsWith('gen1.') ? kind : codeWith(15 + ['band', 'sidebar', 'corners'].indexOf(kind));
    // Faint background motifs may sit under text; everything else must stay clear of it.
    const pieces = themeOrnaments(code).filter((piece) => !(piece.opacity < 0.2));
    for (const [name, slide] of Object.entries(kinds)) {
      for (const variant of LAYOUT_VARIANTS[name]) {
        const elements = reflowSlideTemplate({ id: 's', ...slide, richText: { _layoutVariant: variant.id } }, code).elements;
        assert.equal(ornamentsClearOf(pieces, elements).length, pieces.length, `${kind} on ${name}/${variant.id}`);
      }
    }
  }
});

test('the motif library has 60 motifs, each one outline PowerPoint can draw', async () => {
  const { MOTIFS, decodeRecipe, encodeRecipe } = await import('../src/utils/decorMotifs.js');
  assert.equal(MOTIFS.length, 60);
  MOTIFS.forEach(([name, path]) => {
    assert.match(path, /^M[0-9.\sMLCZ-]+$/, `${name} uses only M, L, C and Z`);
  });
  // Codes made with the first 36 motifs read the same; the new ones round-trip through the code.
  assert.deepEqual(decodeRecipe('ao7-a011-xh0vyc').motifs, ['bean', 'cup', 'leaf']);
  const recipe = { motifs: ['pi', 'apple', 'server'], wash: 'pin', placement: 'sides', density: 'dense', scale: 'large', seed: 42 };
  const back = decodeRecipe(encodeRecipe(recipe));
  assert.deepEqual(back.motifs, recipe.motifs);
  assert.equal(back.wash, 'pin');
});

test('line motifs are drawn as lines and never become the faint background shape', async () => {
  const { codeFromBrief } = await import('../src/utils/generatedTheme.js');
  const code = codeFromBrief({ hue: 200, motifs: ['dna', 'atom'], wash: 'dna', placement: 'scattered', density: 'dense' }, 'Sinh học');
  const pieces = themeOrnaments(code);
  const big = pieces.filter((piece) => piece.width > 100);
  assert.ok(big.length >= 1);
  big.forEach((piece) => assert.ok(!(piece.borderWidth > 0) && piece.opacity < 0.2, 'background shapes are faint fills'));
  assert.ok(pieces.some((piece) => piece.borderWidth > 0 && piece.fill === 'transparent'), 'line motifs are outlined');
});
