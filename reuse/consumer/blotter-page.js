// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The blotter page: Elements only, loaded by its kernel. A saved form adds a trade; the grid and the chart show it.
import { FORM_SCHEMA, gridOptions, host, trade, chartSpec } from './blotter.mjs';

const E = window.Drishti.elements;
const [{ Grid }, forms, charts] = await Promise.all(['drishti-grid-view', 'drishti-inputs-forms', 'drishti-chart-core'].map((l) => E.load(l)));
const rows = await (await fetch('/consumer/data/trades.json')).json();
const chart = new charts.Chart(document.getElementById('chart'), { ...chartSpec, data: rows });
const redraw = () => chart.setSpec({ ...chartSpec, data: rows });
const grid = new Grid(document.getElementById('grid'), gridOptions(rows, host(rows, (changed) => {
  grid.model.applyChanges({ update: changed });
  redraw();
})));
new forms.Form(document.getElementById('form'), {
  schema: FORM_SCHEMA,
  onSubmit: (values) => {
    const row = trade(values);
    rows.push(row);
    grid.model.applyChanges({ add: [{ ...row }] });
    redraw();
  },
});
window.consumer = { grid, chart, rows };
