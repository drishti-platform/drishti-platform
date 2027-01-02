// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The capture form's rules and the chart, from the released inputs-forms and chart-core libraries.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { elements, consumer } from './env.mjs';
import { FORM_SCHEMA, trade, chartSpec, DESKS } from '../consumer/blotter.mjs';

const forms = await elements('drishti-inputs-forms');
const charts = await elements('drishti-chart-core');

const good = { id: 'T-4', desk: 'FX', side: 'Buy', qty: 1000, price: 2.5 };

test('a complete trade passes and becomes a row with its notional', () => {
  assert.deepEqual(forms.validate(FORM_SCHEMA, good), { ok: true, errors: {} });
  assert.equal(trade(good).notional, 2500);
});

test('each broken field is named in words', () => {
  const { errors } = forms.validate(FORM_SCHEMA, { id: 'x', desk: 'Equities', qty: 1.5, price: 0 });
  assert.match(errors.id, /T- and a number/);
  assert.match(errors.desk, /one of Rates, Credit or FX/);
  assert.equal(errors.side, 'Pick side');
  assert.match(errors.qty, /whole number/);
  assert.match(errors.price, /more than 0/);
});

test('a field shown only for a large trade is not submitted when it is hidden', () => {
  assert.equal(forms.visibleValue(FORM_SCHEMA, { ...good, approver: 'kim' }).approver, undefined);
  assert.equal(forms.visibleValue(FORM_SCHEMA, { ...good, qty: 2000000, approver: 'kim' }).approver, 'kim');
  assert.deepEqual(forms.conditionProblems(FORM_SCHEMA), []);
});

test('typed amounts are read the way a trader types them', () => {
  assert.equal(forms.parseField(FORM_SCHEMA.properties.qty, '1.25m').value, 1250000);
  assert.match(forms.parseField(FORM_SCHEMA.properties.qty, 'lots').error, /number/);
});

test('the chart spec is accepted and builds one bar per desk', () => {
  const rows = JSON.parse(readFileSync(consumer('data/trades.json'), 'utf8'));
  assert.deepEqual(charts.checkSpec(chartSpec), []);
  const spec = charts.normalizeSpec(chartSpec);
  const option = charts.buildSeriesChart(spec, rows, { theme: charts.chartTheme(), width: 600, height: 300 });
  const text = JSON.stringify(option);
  for (const desk of DESKS) assert.match(text, new RegExp(desk));
  assert.match(text, /25000000/);
});
