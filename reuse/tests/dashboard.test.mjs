// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The Sutra dashboard with no server: the released Rachana runtime compiles it, the released static host answers the Data Protocol from
// the files, the released Elements client reads it. An edit made in the released grid then shows in the dashboard's figures.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { elements, rachana, bundle, consumer } from './env.mjs';
import { gridOptions, host } from '../consumer/blotter.mjs';

globalThis.Drishti = { elements: { data_rdp: await elements('drishti-data-rdp') } };
const { RdpTables, elementsData } = await rachana('rdp.js');
const { Screen, loadRuntime } = await rachana('screen.js');
const { installStaticHost } = await rachana('static_files_host.js');
const { createGridModel } = await elements('drishti-grid-model');

const runtime = await loadRuntime(bundle);
const sutra = readFileSync(consumer('desk.sutra.yaml'), 'utf8');

/** The dashboard's ViewModel over the rows given (the files of the consumer, with this trades table in place of theirs). */
async function dashboard(trades) {
  const files = { 'index.json': readFileSync(consumer('data/index.json'), 'utf8'), 'trades.json': JSON.stringify(trades) };
  const w = { location: { href: 'http://consumer.test/' }, fetch: async (u) => new Response(files[u.split('/').pop()] ?? '', { status: files[u.split('/').pop()] ? 200 : 404 }) };
  const base = installStaticHost({ window: w, runtime });
  const client = new RdpTables(await elementsData(), { base, origin: new URL(w.location.href).origin, fetch: w.fetch, welcomeMs: 1 });
  const screen = new Screen(runtime, { sutra, client, today: '2026-01-15' });
  await screen.load();
  return screen.view();
}

const panel = (vm, id) => vm.panels.find((p) => p.id === id);
const seed = () => JSON.parse(readFileSync(consumer('data/trades.json'), 'utf8'));
const shows = (vm, id, text) => assert.ok(JSON.stringify(panel(vm, id)).includes(text), `${id} should show ${text}: ${JSON.stringify(panel(vm, id)).slice(0, 400)}`);

test('the Sutra compiles and binds to the files with no server', async () => {
  const vm = await dashboard(seed());
  assert.deepEqual(vm.panels.map((p) => p.id), ['notional', 'count', 'by-desk', 'book']);
  shows(vm, 'notional', '42,000,000');
  shows(vm, 'by-desk', 'Rates');
  shows(vm, 'book', 'T-3');
});

test('an edit saved by the grid shows in the dashboard figures', async () => {
  const store = seed(), grid = createGridModel(gridOptions(store, host(store)));
  await grid.editing.commit([{ r: 0, c: grid.shownColumns().findIndex((c) => c.field === 'qty'), value: 300000 }]);
  shows(await dashboard(store), 'notional', '47,000,000');
});
