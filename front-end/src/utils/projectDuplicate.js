import { formatSlideDeck, toSlidePageUpdate } from './slideMapping.js';

export const EMPTY_PROJECT_COPY = 'EMPTY_PROJECT_COPY';

export async function duplicateProject({ project, name, service }) {
  const pages = await service.getSlidePages(project.id);
  const slides = formatSlideDeck(
    pages || [],
    project.presentationMode || '',
    project.templateId || 'soft-blue'
  );

  if (!slides.length) {
    const error = new Error(EMPTY_PROJECT_COPY);
    error.code = EMPTY_PROJECT_COPY;
    throw error;
  }

  const copy = await service.createImported(name, project.templateId || 'soft-blue');
  try {
    const updates = slides.map((slide) => ({
      ...toSlidePageUpdate(slide),
      id: null,
    }));
    await service.syncSlidePages(copy.id, updates);

    if (project.deckMaster) {
      await service.update(copy.id, { deckMaster: project.deckMaster });
    }

    return {
      ...copy,
      name,
      templateId: project.templateId || copy.templateId,
      deckMaster: project.deckMaster || copy.deckMaster,
      status: 1,
    };
  } catch (error) {
    try {
      await service.deleteMultiple([copy.id]);
    } catch {
      // Keep the original error; cleanup is best effort.
    }
    throw error;
  }
}
