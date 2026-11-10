// Reordering the outline under review. The cover stays first and the closing slide last, so a slide can
// only move between them. `to` is the gap before which the slide is dropped (0..length), as a drop line
// above row `to` shows it; dropping a slide next to itself leaves the outline unchanged.
export function moveOutlineSlideTo(slides, from, to) {
  const last = slides.length - 1;
  if (from <= 0 || from >= last) return slides;
  const gap = Math.max(1, Math.min(last, to));
  if (gap === from || gap === from + 1) return slides;
  const next = [...slides];
  const [moved] = next.splice(from, 1);
  next.splice(gap > from ? gap - 1 : gap, 0, moved);
  return next;
}

let outlineKeySeed = 0;
// A key for a row of the outline under review, stable while the user edits and reorders it.
export const nextOutlineKey = () => `outline-${Date.now()}-${outlineKeySeed++}`;

// The outline the AI returns ([{source_index, title, purpose, role}]) as rows the review page edits.
export function toOutlineSlides(outline) {
  return (Array.isArray(outline) ? outline : []).map((slide) => ({
    key: nextOutlineKey(),
    source_index: slide?.source_index,
    title: slide?.title || '',
    purpose: slide?.purpose || '',
    role: slide?.role || '',
  }));
}
