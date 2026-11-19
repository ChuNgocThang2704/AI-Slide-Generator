const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

const makeDocument = (index) => ({
  id: `document-${index}`,
  fileName: `Tai-lieu-${String(index).padStart(2, '0')}.pdf`,
  fileType: 0,
  fileSize: (index + 1) * 1024 * 480,
  createdAt: `2026-11-${String(Math.max(1, 12 - index)).padStart(2, '0')}T08:00:00Z`,
  url: `https://example.test/document-${index}.pdf`,
});

async function main() {
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || 'msedge', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    const listRequests = [];
    const documents = Array.from({ length: 12 }, (_, index) => makeDocument(index + 1));
    page.on('pageerror', (error) => errors.push(error.message));
    await page.addInitScript(() => {
      localStorage.setItem('auth-storage', JSON.stringify({
        state: { isAuthenticated: true, token: 'test-token', user: { id: 'test-user', name: 'Test User', plan: 'free' } },
        version: 0,
      }));
      localStorage.setItem('lecgen.language', 'vi');
      localStorage.setItem('lecgen.theme', 'light');
    });
    await page.route('**/api/**', async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      let data = null;
      if (url.pathname.endsWith('/source-documents') && request.method() === 'GET') {
        const requestedPage = Number(url.searchParams.get('page') || 0);
        const size = Number(url.searchParams.get('size') || 10);
        const search = url.searchParams.get('search') || '';
        listRequests.push({ page: requestedPage, size, search });
        const filtered = documents.filter((item) => item.fileName.toLowerCase().includes(search.toLowerCase()));
        data = {
          items: filtered.slice(requestedPage * size, requestedPage * size + size),
          page: requestedPage,
          size,
          totalElements: filtered.length,
          totalPages: Math.ceil(filtered.length / size),
        };
      } else if (url.pathname.includes('/source-documents/') && url.pathname.endsWith('/view')) {
        data = 'https://example.test/preview.pdf';
      } else if (url.pathname.includes('/subscriptions/me')) {
        data = { packageCode: 'FREE' };
      } else {
        data = [];
      }
      await route.fulfill({ json: { code: 200, data } });
    });

    const origin = process.env.DOCUMENTS_TEST_ORIGIN || 'http://localhost:5173';
    await page.goto(`${origin}/documents`);
    await page.waitForSelector('.docs-row');
    assert.equal(await page.locator('.docs-row').count(), 10);
    assert.equal(await page.locator('.docs-pagination button').count(), 4);

    await page.locator('.docs-row').first().click();
    await page.getByRole('dialog', { name: /Tai-lieu-01\.pdf/ }).waitFor();
    await page.waitForTimeout(250);
    assert.equal(await page.locator('.docs-detail-meta > div').count(), 3);
    assert.equal(await page.locator('.docs-detail-meta dd').first().textContent(), 'PDF');
    const modalLayout = await page.evaluate(() => {
      const backdrop = document.querySelector('.docs-detail-backdrop');
      const dialog = document.querySelector('.docs-detail-dialog');
      const backdropBox = backdrop.getBoundingClientRect();
      const dialogBox = dialog.getBoundingClientRect();
      return {
        backdropPosition: getComputedStyle(backdrop).position,
        backdropBox: { x: backdropBox.x, y: backdropBox.y, width: backdropBox.width, height: backdropBox.height },
        dialogCenter: { x: dialogBox.x + dialogBox.width / 2, y: dialogBox.y + dialogBox.height / 2 },
        viewport: { width: window.innerWidth, height: window.innerHeight },
        bodyOverflow: document.body.style.overflow,
        bodyStyle: {
          padding: getComputedStyle(document.querySelector('.docs-detail-body')).padding,
          overflowY: getComputedStyle(document.querySelector('.docs-detail-body')).overflowY,
        },
        typeStyle: {
          display: getComputedStyle(document.querySelector('.docs-detail-type')).display,
          padding: getComputedStyle(document.querySelector('.docs-detail-type')).padding,
          marginBottom: getComputedStyle(document.querySelector('.docs-detail-type')).marginBottom,
        },
        deleteStyle: {
          display: getComputedStyle(document.querySelector('.docs-detail-delete')).display,
          minHeight: getComputedStyle(document.querySelector('.docs-detail-delete')).minHeight,
          borderRadius: getComputedStyle(document.querySelector('.docs-detail-delete')).borderRadius,
        },
      };
    });
    assert.equal(modalLayout.backdropPosition, 'fixed');
    assert.deepEqual(modalLayout.backdropBox, { x: 0, y: 0, width: 1440, height: 1000 });
    assert.ok(Math.abs(modalLayout.dialogCenter.x - 720) <= 1);
    assert.ok(Math.abs(modalLayout.dialogCenter.y - 500) <= 1);
    assert.equal(modalLayout.bodyOverflow, 'hidden');
    assert.equal(modalLayout.bodyStyle.padding, '20px 24px 24px');
    assert.equal(modalLayout.typeStyle.padding, '6px 9px');
    assert.equal(modalLayout.deleteStyle.minHeight, '38px');
    await page.screenshot({ path: path.join(os.tmpdir(), 'lecgen-documents-modal-desktop.png') });
    await page.evaluate(() => { document.documentElement.dataset.theme = 'dark'; });
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(os.tmpdir(), 'lecgen-documents-modal-dark.png') });
    await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
    await page.waitForTimeout(250);
    await page.keyboard.press('Escape');
    await page.getByRole('dialog').waitFor({ state: 'detached' });
    assert.equal(await page.evaluate(() => document.body.style.overflow), '');

    await page.locator('.docs-table-body input[type="checkbox"]').first().check();
    await page.getByText('Đã chọn 1 tài liệu').waitFor();

    const search = page.getByPlaceholder('Tìm kiếm tài liệu theo tên...');
    await search.fill('Tai-lieu-12');
    await page.waitForFunction(() => document.querySelectorAll('.docs-row').length === 1);
    assert.equal(listRequests.at(-1).search, 'Tai-lieu-12');

    await search.fill('');
    await page.waitForFunction(() => document.querySelectorAll('.docs-row').length === 10);
    await page.screenshot({ path: path.join(os.tmpdir(), 'lecgen-documents-desktop.png'), fullPage: true });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForFunction(() => document.querySelector('.app-sidebar')?.getBoundingClientRect().width <= 60);
    const mobileLayout = await page.evaluate(() => ({
      viewportWidth: window.innerWidth,
      mobileQueryMatches: window.matchMedia('(max-width: 760px)').matches,
      sidebarWidth: document.querySelector('.app-sidebar')?.getBoundingClientRect().width,
      sidebarClass: document.querySelector('.app-sidebar')?.className,
      sidebarCssWidth: getComputedStyle(document.querySelector('.app-sidebar')).width,
      sidebarBoxSizing: getComputedStyle(document.querySelector('.app-sidebar')).boxSizing,
      contentWidth: document.querySelector('.app-shell-content')?.getBoundingClientRect().width,
    }));
    assert.ok(mobileLayout.sidebarWidth <= 60, `Mobile layout: ${JSON.stringify(mobileLayout)}`);
    assert.ok(mobileLayout.contentWidth >= 330, `Mobile content is only ${mobileLayout.contentWidth}px wide`);
    await page.locator('.docs-row').first().click();
    await page.getByRole('dialog').waitFor();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(os.tmpdir(), 'lecgen-documents-modal-mobile.png') });
    await page.getByRole('button', { name: 'Đóng' }).click();
    await page.screenshot({ path: path.join(os.tmpdir(), 'lecgen-documents-mobile.png'), fullPage: true });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors, []);
    console.log('Documents: pagination, search, selection, detail dialog and responsive layout passed');
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
