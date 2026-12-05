import test from 'node:test';
import assert from 'node:assert/strict';
import { duplicateProject, EMPTY_PROJECT_COPY } from '../src/utils/projectDuplicate.js';

const sourceProject = {
  id: 'source-1',
  templateId: 'soft-blue',
  presentationMode: 'presentation',
  deckMaster: '{"footer":"PSlide"}',
};

const sourcePages = [{
  id: 'page-1',
  title: 'Trang đầu',
  bullets: ['Nội dung'],
  layout: 'TITLE_CONTENT',
  elements: [],
}];

test('a project copy receives fresh slide ids and deck-wide settings', async () => {
  const calls = [];
  const service = {
    getSlidePages: async (id) => { calls.push(['get', id]); return sourcePages; },
    createImported: async (name, templateId) => { calls.push(['create', name, templateId]); return { id: 'copy-1' }; },
    syncSlidePages: async (id, pages) => { calls.push(['sync', id, pages]); },
    update: async (id, updates) => { calls.push(['update', id, updates]); return { id }; },
    deleteMultiple: async () => assert.fail('a successful copy must not be deleted'),
  };

  const copy = await duplicateProject({ project: sourceProject, name: 'Trang đầu - Bản sao', service });

  assert.equal(copy.id, 'copy-1');
  assert.equal(copy.name, 'Trang đầu - Bản sao');
  assert.equal(copy.status, 1);
  assert.deepEqual(calls.map(([type]) => type), ['get', 'create', 'sync', 'update']);
  assert.equal(calls[2][2][0].id, null);
  assert.deepEqual(calls[3], ['update', 'copy-1', { deckMaster: sourceProject.deckMaster }]);
});

test('an empty source is rejected before creating a project', async () => {
  const service = {
    getSlidePages: async () => [],
    createImported: async () => assert.fail('empty projects must not be copied'),
  };

  await assert.rejects(
    duplicateProject({ project: sourceProject, name: 'Bản sao', service }),
    (error) => error.code === EMPTY_PROJECT_COPY
  );
});

test('a partial copy is removed when slide synchronization fails', async () => {
  const deleted = [];
  const service = {
    getSlidePages: async () => sourcePages,
    createImported: async () => ({ id: 'copy-2' }),
    syncSlidePages: async () => { throw new Error('sync failed'); },
    deleteMultiple: async (ids) => { deleted.push(...ids); },
  };

  await assert.rejects(
    duplicateProject({ project: sourceProject, name: 'Bản sao', service }),
    /sync failed/
  );
  assert.deepEqual(deleted, ['copy-2']);
});
