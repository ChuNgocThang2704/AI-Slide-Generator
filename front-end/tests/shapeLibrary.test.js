import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ICON_NAMES, SHAPE_CATALOG, isUserGraphic, isValidColor, resolveShape, shapeInfo,
} from '../src/utils/shapeLibrary.js';
import { applyCustomTemplateResult, restoreBuiltInTemplate } from '../src/utils/templateSwitching.js';
import { reflowSlideTemplate } from '../src/utils/slideElements.js';
import { toSlidePageUpdate } from '../src/utils/slideMapping.js';

// The elements a saved slide holds when a user's shape or icon is on it.
const graphic = (fields) => ({ id: `g-${Math.random().toString(36).slice(2)}`, x: 444, y: 234, width: 72, height: 72, rotation: 0, opacity: 1, ...fields });
const shapeElement = (shape, accent = '#6c63ff') => graphic({ type: 'shape', role: 'shape', shape, fill: accent, borderColor: 'transparent', borderWidth: 0 });
const iconElement = (icon) => graphic({ type: 'icon', role: 'icon', icon, color: '#6c63ff', strokeWidth: 2 });

test('every catalogue shape has valid geometry', () => {
  SHAPE_CATALOG.forEach((shape) => {
    assert.ok(shape.id && shape.label, shape.id);
    // A preset PowerPoint shape, or null when the export has to draw it (custom outline or picture).
    assert.ok(shape.pptx === null || typeof shape.pptx === 'string', `${shape.id} export mapping`);
    assert.ok(shape.size[0] > 0 && shape.size[1] > 0, shape.id);
    if (shape.kind === 'polygon') {
      assert.ok(shape.points.length >= 3, `${shape.id} has too few points`);
      shape.points.forEach(([x, y]) => assert.ok(x >= 0 && x <= 100 && y >= 0 && y <= 100, `${shape.id} point out of box`));
    }
  });
  assert.equal(new Set(SHAPE_CATALOG.map((shape) => shape.id)).size, SHAPE_CATALOG.length, 'ids are unique');
});

test('icon names are unique', () => {
  assert.equal(new Set(ICON_NAMES).size, ICON_NAMES.length);
});

test('shapes made before the catalogue existed still resolve as rectangles', () => {
  const legacy = { type: 'shape', fill: '#eeeeee', borderColor: '#999999', radius: 8 };
  const resolved = resolveShape(legacy);
  assert.equal(resolved.info.id, 'rect');
  assert.equal(resolved.radius, 8);
  assert.equal(resolved.borderWidth, 1);
  assert.equal(shapeInfo('does-not-exist').id, 'rect');
});

test('colour validation accepts only #rrggbb', () => {
  assert.ok(isValidColor('#a1B2c3'));
  ['red', '#fff', 'rgb(1,2,3)', '', null, 'url(x)'].forEach((value) => assert.equal(isValidColor(value), false, String(value)));
});

const baseSlide = () => ({ id: 's1', type: 'content', title: 'Tiêu đề', bullets: ['Ý một', 'Ý hai'], elements: [], richText: {} });
const plainMatch = { layoutId: 'x', backgroundColor: '#ffffff', titleStyle: { color: '#111111' }, bodyStyle: { color: '#222222' }, elements: [] };

test('a shape the user placed survives layout changes and template switches, a template ornament does not', () => {
  let slide = reflowSlideTemplate(baseSlide(), 'soft-blue');
  const star = shapeElement('star', '#ff0000');
  const icon = iconElement('Heart');
  const ornament = { ...shapeElement('ellipse'), ornament: true, id: 'orn-1' };
  slide = { ...slide, elements: [ornament, ...slide.elements, star, icon] };

  const reflowed = reflowSlideTemplate({ ...slide, richText: { _layoutVariant: 'cards' } }, 'soft-blue');
  [star.id, icon.id, ornament.id].forEach((id) => assert.ok(reflowed.elements.some((el) => el.id === id), `${id} kept by a re-layout`));
  const untouched = reflowed.elements.find((el) => el.id === star.id);
  assert.equal(untouched.x, star.x);
  assert.equal(untouched.y, star.y);

  const custom = applyCustomTemplateResult(slide, plainMatch, 'soft-blue');
  assert.ok(custom.elements.some((el) => el.id === star.id), 'star survives an uploaded template');
  assert.ok(custom.elements.some((el) => el.id === icon.id), 'icon survives an uploaded template');
  assert.ok(!custom.elements.some((el) => el.id === ornament.id), 'ornament belongs to the old template');

  const builtIn = restoreBuiltInTemplate(custom, 'nature-green');
  assert.ok(builtIn.elements.some((el) => el.id === star.id), 'star survives going back to a built-in template');
});

test('user graphics are saved with the slide', () => {
  const star = shapeElement('star');
  const saved = toSlidePageUpdate({ ...reflowSlideTemplate(baseSlide(), 'soft-blue'), elements: [...reflowSlideTemplate(baseSlide(), 'soft-blue').elements, star] });
  assert.ok(saved.elements.some((el) => el.id === star.id && el.shape === 'star'));
  assert.equal(isUserGraphic(star), true);
  assert.equal(isUserGraphic({ ...star, ornament: true }), false);
});
