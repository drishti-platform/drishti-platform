// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The editable grid, as the consumer uses it: validation, write-back with a refusal, undo and redo, paste from a sheet, sort, filter, export.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { elements, consumer } from './env.mjs';
import { gridOptions, host } from '../consumer/blotter.mjs';

const { createGridModel, parseTsv } = await elements('drishti-grid-model');
const seed = () => JSON.parse(readFileSync(consumer('data/trades.json'), 'utf8'));
const open = () => {
  const store = seed(), grid = createGridModel(gridOptions(store, host(store, (changed) => grid.applyChanges({ update: changed }))));
  const col = (field) => grid.shownColumns().findIndex((c) => c.field === field);
  const row = (id) => [...Array(grid.rowCount()).keys()].find((i) => grid.rowAt(i).id === id);
  const cell = (id, field) => grid.cellText(row(id), col(field));
  const commit = (id, field, value) => grid.editing.commit([{ r: row(id), c: col(field), value }]);
  return { store, grid, col, row, cell, commit };
};

test('an edit goes to the host, which works out the notional; undo and redo take it back and forth', async () => {
  const { store, cell, commit, grid } = open();
  const tx = await commit('T-1', 'qty', 300000);
  assert.equal(tx.status, 'applied');
  assert.equal(cell('T-1', 'qty'), '300,000');
  assert.equal(store[0].notional, 30000000, 'the host stored the row with its own figure');
  assert.equal(cell('T-1', 'notional'), '30,000,000', 'and the grid shows it');
  await grid.editing.undo();
  assert.equal(cell('T-1', 'qty'), '250,000');
  await grid.editing.redo();
  assert.equal(cell('T-1', 'qty'), '300,000');
});

test('a value that breaks a column rule is refused with words, and nothing changes', async () => {
  const { store, cell, commit } = open();
  await assert.rejects(commit('T-1', 'qty', 0), /Quantity must be at least 1/);
  await assert.rejects(commit('T-1', 'desk', 'Equities'), /Desk must be one of/);
  await assert.rejects(commit('T-1', 'notional', 1), /cannot be edited/);
  assert.equal(cell('T-1', 'qty'), '250,000');
  assert.deepEqual(store, seed());
});

test('a refusal by the host puts the old value back', async () => {
  const { store, cell, commit } = open();
  await assert.rejects(commit('T-1', 'qty', 900000), /over the desk limit/);
  assert.equal(cell('T-1', 'qty'), '250,000');
  assert.deepEqual(store, seed());
});

test('a block copied from a sheet is pasted as one transaction, its bad cells named', async () => {
  const { grid, row, col, cell } = open();
  const out = await grid.editing.pasteBlock(parseTsv('Credit\tSell\t60000\nFX\tBuy\tmany\n'), { r: row('T-1'), c: col('desk') });
  assert.equal(cell('T-1', 'qty'), '60,000');
  assert.equal(cell('T-2', 'desk'), 'FX');
  assert.equal(out.problems.length, 1);
  assert.match(out.problems[0].message, /"many" is not a number/);
  assert.equal(out.pasted, 5);
});

test('sorting, the quick filter and the CSV export follow what is shown', () => {
  const { grid } = open();
  grid.setSortModel([{ colId: 'notional', sort: 'desc' }]);
  assert.deepEqual([0, 1, 2].map((i) => grid.rowAt(i).id), ['T-1', 'T-3', 'T-2']);
  grid.setQuickFilter('credit');
  assert.equal(grid.rowCount(), 1);
  const csv = grid.exportCsv();
  assert.match(csv, /T-2/);
  assert.doesNotMatch(csv, /T-1/);
});
