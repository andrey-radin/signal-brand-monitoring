// <anchor7 module="workspace_browser" layer="testing" domain="discovery"
//          classifiers="LAYER-TESTING, DOMAIN-DISCOVERY"
//          summary="Verify topic-bound workspace analytics and mobile table containment.">
//   <invariant id="INV-DISC-030" requirement="REQ-DISC-030" checks="EXP-DISC-030" proof="manual">EXP-DISC-030 Topic changes discard stale analytics, refresh updates the active topic, dates distinguish publication from discovery, six platforms can be saved and tables stay within the mobile viewport</invariant>
//   <invariant id="INV-DISC-033" requirement="REQ-DISC-033" checks="EXP-DISC-033" proof="manual">EXP-DISC-033 The mobile workspace keeps content above the fold with one-row tabs, enters focus in the topic dialog, and switches analytics periods with a by-day view</invariant>
//   <invariant id="INV-DISC-048" requirement="REQ-DISC-043" checks="EXP-DISC-043" proof="manual">EXP-DISC-043 URL state survives reload and browser history and named local views can be applied and deleted</invariant>
//   <invariant id="INV-DISC-049" requirement="REQ-DISC-046" checks="EXP-DISC-046" proof="manual">EXP-DISC-046 The overview starts the workspace and sidebar sections become a single locally scrollable row on mobile without widening the document</invariant>
//   <invariant id="INV-DISC-055" requirement="REQ-DISC-051" checks="EXP-DISC-051" proof="manual">EXP-DISC-051 The Connections section lists browser-capable platforms with separate connector and profile states, filters rows and shows login action feedback without document overflow</invariant>
// </anchor7>
// Run with Playwright MCP browser_run_code_unsafe filename=tests/workspace-browser.js.
// Requires an isolated fixture-backed API at 127.0.0.1:8001; never targets the live app.
async (page) => {
  const base = 'http://127.0.0.1:8001';
  const stamp = Date.now();
  const alpha = `QA Alpha ${stamp}`;
  const beta = `QA Beta ${stamp}`;
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const name of [alpha, beta]) {
    const response = await page.request.post(`${base}/api/topics`, { data: { name, platforms: ['news'] } });
    if (response.status() !== 201) throw new Error(`Cannot create isolated topic: ${response.status()}`);
  }
  let releaseAlpha;
  const heldAlpha = new Promise(resolve => { releaseAlpha = resolve; });
  let alphaStarted;
  const alphaReady = new Promise(resolve => { alphaStarted = resolve; });
  let betaTotal = 222;
  let hold = true;
  const handler = async route => {
    const response = await route.fetch();
    const data = await response.json();
    if (data.name === alpha) {
      data.total = 111;
      if (hold) { hold = false; alphaStarted(); await heldAlpha; }
    }
    if (data.name === beta) data.total = betaTotal;
    await route.fulfill({ response, json: data });
  };
  await page.route('**/api/analytics**', handler);
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(base);
    await page.getByRole('region', { name: 'Сводка по всем проектам' }).waitFor();
    const topic = name => page.getByRole('combobox', { name: 'Проект', exact: true }).selectOption({ label: `${name} · 0` });
    await topic(alpha);
    await page.getByRole('button', { name: 'Аналитика', exact: true }).click();
    await alphaReady;
    await topic(beta);
    await page.getByRole('button', { name: 'Аналитика', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.cards b')?.textContent === '222');
    const staleResponse = page.waitForResponse(response => {
      const url = new URL(response.url());
      return url.pathname === '/api/analytics' && url.searchParams.get('brand') === alpha.toLowerCase();
    });
    releaseAlpha();
    await staleResponse;
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const afterStale = await page.evaluate(() => document.querySelector('.cards b')?.textContent);
    if (afterStale !== '222') throw new Error(`Stale alpha analytics replaced beta: ${afterStale}`);
    betaTotal = 333;
    await page.getByRole('button', { name: 'Обновить данные', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.cards b')?.textContent === '333');
    const viewports = [];
    for (const width of [375, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const dimensions = await page.evaluate(() => ({
        viewport: innerWidth,
        document: document.documentElement.scrollWidth,
        tables: [...document.querySelectorAll('table')].map(table => ({
          table: table.scrollWidth,
          container: table.parentElement.clientWidth,
          overflow: getComputedStyle(table.parentElement).overflowX,
        })),
      }));
      if (dimensions.document > dimensions.viewport) throw new Error(`Document overflow at ${width}: ${JSON.stringify(dimensions)}`);
      viewports.push(dimensions);
    }
    await page.setViewportSize({ width: 375, height: 812 });
    await page.getByRole('button', { name: 'Упоминания', exact: true }).click();
    const chrome = await page.evaluate(() => ({
      skip: !!document.querySelector('a.skip'),
      tabs: Math.round(document.querySelector('.sections').getBoundingClientRect().height),
      states_open: document.querySelector('details.states')?.open ?? null,
      document: document.documentElement.scrollWidth,
      viewport: innerWidth,
    }));
    if (!chrome.skip) throw new Error('Skip link is missing');
    if (chrome.tabs > 60) throw new Error(`Tabs wrapped on mobile: ${chrome.tabs}px`);
    if (chrome.states_open) throw new Error('Platform states must start collapsed on mobile');
    if (chrome.document > chrome.viewport) throw new Error(`Document overflow in the mobile feed: ${JSON.stringify(chrome)}`);
    await page.getByRole('button', { name: 'Настройки темы', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('dialog')?.contains(document.activeElement));
    const dialogFocus = await page.evaluate(() => document.activeElement?.tagName);
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: 'Аналитика', exact: true }).click();
    await page.selectOption('select[aria-label="Период аналитики"]', '7');
    await page.waitForFunction(() => document.querySelectorAll('.day-chart .day').length === 7);
    const analyticsDays = await page.evaluate(() => document.querySelectorAll('.day-chart .day').length);
    await page.getByRole('button', { name: 'Упоминания', exact: true }).click();
    await page.getByRole('searchbox', { name: 'Поиск по тексту' }).fill('unique query');
    await page.getByRole('combobox', { name: 'Тональность', exact: true }).selectOption('negative');
    await page.getByRole('combobox', { name: 'Фильтр по статусу', exact: true }).selectOption('in_progress');
    await page.getByRole('textbox', { name: 'Фильтр по тегу', exact: true }).fill('важно');
    await page.locator('.saved-section > summary').click();
    await page.getByRole('textbox', { name: 'Название вида', exact: true }).fill(`QA view ${stamp}`);
    await page.getByRole('button', { name: 'Сохранить вид', exact: true }).click();
    await page.waitForFunction(() => new URLSearchParams(location.search).get('q') === 'unique query');
    const savedUrl = page.url();
    await page.reload();
    await page.waitForFunction(() => document.querySelector('input[aria-label="Поиск по тексту"]')?.value === 'unique query');
    const restored = await page.evaluate(() => ({
      q: document.querySelector('input[aria-label="Поиск по тексту"]').value,
      sentiment: document.querySelector('select[aria-label="Тональность"]').value,
      status: document.querySelector('select[aria-label="Фильтр по статусу"]').value,
      tag: document.querySelector('input[aria-label="Фильтр по тегу"]').value,
    }));
    if (restored.sentiment !== 'negative' || restored.status !== 'in_progress' || restored.tag !== 'важно') throw new Error(`URL lost filters: ${JSON.stringify(restored)}`);
    await page.getByRole('button', { name: 'История', exact: true }).click();
    await page.goBack();
    await page.waitForFunction(() => document.querySelector('.sections button[aria-pressed=true]')?.textContent.includes('Упоминания'));
    await page.goForward();
    await page.waitForFunction(() => document.querySelector('.sections button[aria-pressed=true]')?.textContent.includes('История'));
    await page.getByRole('button', { name: 'Упоминания', exact: true }).click();
    await page.getByRole('button', { name: 'Сбросить фильтры', exact: true }).first().click();
    await page.locator('.saved-section > summary').click();
    await page.getByRole('combobox', { name: 'Сохранённый вид', exact: true }).selectOption(`QA view ${stamp}`);
    await page.waitForFunction(() => document.querySelector('input[aria-label="Поиск по тексту"]')?.value === 'unique query');
    await page.locator('.saved-section > summary').click();
    await page.getByRole('button', { name: 'Удалить вид', exact: true }).click();
    const remainingViews = await page.evaluate(() => JSON.parse(localStorage.getItem('signal.views.v1') || '[]'));
    if (remainingViews.some(item => item.name === `QA view ${stamp}`)) throw new Error('Deleted view is still stored');
    await page.goto(`${base}/?topic=orbit&view=feed`);
    await page.waitForFunction(() => document.querySelectorAll('.content article').length > 0);
    const firstMention = await page.evaluate(() => Math.round(document.querySelector('.content article').getBoundingClientRect().top));
    if (firstMention >= 812) throw new Error(`First mention below first viewport: ${firstMention}`);
    const triage = page.locator('.content article').first();
    await triage.getByRole('combobox', { name: 'Статус упоминания', exact: true }).selectOption('in_progress');
    await page.waitForFunction(() => !document.querySelector('.triage select')?.disabled);
    await triage.getByRole('textbox', { name: 'Теги упоминания', exact: true }).fill('QA, Проверка');
    await triage.getByRole('textbox', { name: 'Теги упоминания', exact: true }).press('Tab');
    await page.waitForFunction(() => !document.querySelector('.triage select')?.disabled);
    await triage.getByRole('textbox', { name: 'Заметка к упоминанию', exact: true }).fill('Browser QA note');
    await triage.getByRole('textbox', { name: 'Заметка к упоминанию', exact: true }).press('Tab');
    await page.waitForFunction(() => !document.querySelector('.triage select')?.disabled);
    await page.reload();
    await page.waitForFunction(() => document.querySelector('.triage input[aria-label="Заметка к упоминанию"]')?.value === 'Browser QA note');
    await page.getByRole('combobox', { name: 'Фильтр по статусу', exact: true }).selectOption('in_progress');
    await page.getByRole('textbox', { name: 'Фильтр по тегу', exact: true }).fill('проверка');
    await page.waitForFunction(() => document.querySelectorAll('.content article').length === 1);
    const sectionWidths = [];
    for (const section of ['Сводка', 'Сравнение']) {
      await page.getByRole('button', { name: section, exact: true }).click();
      await page.waitForFunction(() => document.querySelector('.contentwrap table'));
      for (const width of [375, 768, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        const sizes = await page.evaluate(() => ({ viewport: innerWidth, document: document.documentElement.scrollWidth }));
        if (sizes.document > sizes.viewport) throw new Error(`Overflow in ${section}: ${JSON.stringify(sizes)}`);
        sectionWidths.push({ section, ...sizes });
      }
      if (section === 'Сводка') {
        const count = await page.locator('.table-scroll tbody tr').count();
        if (count < 100) throw new Error(`Portfolio fixture needs at least 100 projects, found ${count}`);
        await page.getByRole('searchbox', { name: 'Найти проект', exact: true }).fill('Portfolio 001');
        await page.waitForFunction(() => document.querySelectorAll('.table-scroll tbody tr').length === 1);
      }
    }
    await page.locator('.selection > summary').click();
    await page.getByRole('button', { name: 'Снять выбор', exact: true }).click();
    await page.getByRole('button', { name: 'Применить группу', exact: true }).click();
    await page.waitForFunction(() => document.body.innerText.includes('Выберите проекты и примените группу'));
    const emptyComparison = await page.locator('.table-scroll table').count();
    if (emptyComparison) throw new Error('An empty comparison displayed unrelated projects');
    await page.locator('.choices input[value="orbit"]').check();
    await page.locator('.choices input[value="project beta"]').check();
    await page.getByRole('button', { name: 'Применить группу', exact: true }).click();
    await page.waitForFunction(() => document.querySelectorAll('.table-scroll tbody tr').length === 2);
    await page.getByRole('button', { name: 'Упоминания', exact: true }).click();
    await page.getByRole('button', { name: 'Сравнение', exact: true }).click();
    await page.waitForFunction(() => document.querySelectorAll('.table-scroll tbody tr').length === 2);
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('.table-scroll tbody tr').length === 2);
    const compared = await page.evaluate(() => new URLSearchParams(location.search).getAll('compare'));
    if (JSON.stringify(compared) !== JSON.stringify(['orbit', 'project beta'])) throw new Error(`Comparison selection lost: ${compared}`);
    await page.getByRole('button', { name: 'Подключения', exact: true }).click();
    await page.getByRole('region', { name: 'Подключения и браузерные профили' }).waitFor();
    const connectionsCount = await page.locator('.table-scroll tbody tr').count();
    if (connectionsCount < 40) throw new Error(`Connections list is too short: ${connectionsCount}`);
    await page.getByRole('searchbox', { name: 'Поиск площадки', exact: true }).fill('Rutube');
    await page.waitForFunction(() => document.querySelectorAll('.table-scroll tbody tr').length === 1 &&
      document.querySelector('.table-scroll tbody tr')?.textContent.includes('Rutube'));
    const rutubeRow = await page.locator('.table-scroll tbody tr').innerText();
    if (!rutubeRow.includes('Подключён')) throw new Error(`Connector status missing for Rutube: ${rutubeRow}`);
    await page.getByRole('searchbox', { name: 'Поиск площадки', exact: true }).fill('');
    await page.getByRole('combobox', { name: 'Категория площадки', exact: true }).selectOption('social');
    await page.waitForFunction(() => [...document.querySelectorAll('.table-scroll tbody tr')].every(row =>
      row.textContent.includes('Соцсети')));
    const connectionWidths = [];
    for (const width of [375, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const sizes = await page.evaluate(() => ({
        viewport: innerWidth,
        document: document.documentElement.scrollWidth,
        table: document.querySelector('.table-scroll')?.clientWidth || 0,
        overflow: getComputedStyle(document.querySelector('.table-scroll')).overflowX,
      }));
      if (sizes.document > sizes.viewport) throw new Error(`Connections overflow at ${width}: ${JSON.stringify(sizes)}`);
      if (!sizes.table || sizes.overflow !== 'auto') throw new Error(`Connections table is not locally scrollable: ${JSON.stringify(sizes)}`);
      connectionWidths.push({ width, ...sizes });
    }
    if (errors.length) throw new Error(`Browser errors: ${errors.join('; ')}`);
    return { stale_response_discarded: true, active_analytics_refreshed: true, viewports, section_widths: sectionWidths, chrome, dialog_focus: dialogFocus, analytics_days: analyticsDays, saved_url: savedUrl, restored, history_back_forward: true, saved_view_apply_delete: true, triage_persisted_filtered: true, portfolio_100_search: true, empty_comparison: true, comparison_restored: compared, connections_checked: true, connectionWidths, first_mention_top: firstMention, page_errors: errors };
  } finally {
    releaseAlpha();
    await page.unrouteAll({ behavior: 'wait' });
  }
}
