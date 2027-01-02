// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The consumer application: a trade blotter of the shape a product that embeds the grid and input parts would build (an editable grid, a capture form, a chart). It is plain data and
// rules, shared by the page (page.js) and the Node tests, and it imports nothing: the Elements libraries are handed in by whoever runs it.

export const DESKS = ['Rates', 'Credit', 'FX'];

export const COLUMNS = [
  { field: 'id', header: 'Trade' },
  { field: 'desk', header: 'Desk', options: DESKS, editable: true, required: true },
  { field: 'side', header: 'Side', options: ['Buy', 'Sell'], editable: true, required: true },
  { field: 'qty', header: 'Quantity', type: 'number', format: 'amount0', editable: true, required: true, min: 1 },
  { field: 'price', header: 'Price', type: 'number', editable: true, min: 0.01 },
  { field: 'notional', header: 'Notional', type: 'number', format: 'amount0' },
];

export const FORM_SCHEMA = {
  type: 'object',
  title: 'New trade',
  required: ['id', 'desk', 'side', 'qty', 'price'],
  properties: {
    id: { type: 'string', title: 'Trade', pattern: 'T-[0-9]+', patternMessage: 'T- and a number' },
    desk: { type: 'string', title: 'Desk', enum: DESKS },
    side: { type: 'string', title: 'Side', enum: ['Buy', 'Sell'] },
    qty: { type: 'integer', title: 'Quantity', minimum: 1 },
    price: { type: 'number', title: 'Price', exclusiveMinimum: 0 },
    approver: { type: 'string', title: 'Approver', when: { field: 'qty', gt: 1000000 } },
  },
};

/** The trade a captured value becomes; the host, not the grid, works out the notional. */
export function trade(values) {
  const { approver, ...rest } = values;
  return { ...rest, notional: Math.round(rest.qty * rest.price) };
}

/**
 * The host side of the grid's write-back: it refuses a trade over the limit and otherwise stores the change in the rows the dashboard
 * reads, with the notional worked out again, and hands the stored rows to `changed` so the screen can show them.
 */
export function host(rows, changed = () => {}, limit = 50000000) {
  return (tx) => {
    const next = new Map();
    for (const e of tx.edits) {
      const row = next.get(e.rowId) || { ...rows.find((r) => r.id === e.rowId) };
      row[e.field] = e.value;
      next.set(e.rowId, row);
    }
    for (const row of next.values()) {
      row.notional = Math.round(row.qty * row.price);
      if (row.notional > limit) return Promise.resolve({ status: 'refused', message: `${row.id} is over the desk limit` });
    }
    for (const [id, row] of next) Object.assign(rows.find((r) => r.id === id), row);
    changed([...next.values()].map((r) => ({ ...r })));
    return Promise.resolve({ status: 'applied' });
  };
}

export const gridOptions = (rows, writeBack) => ({ columns: COLUMNS, rows: rows.map((r) => ({ ...r })), getRowId: (r) => r.id, editing: { writeBack } });

export const chartSpec = { kind: 'bar', category: 'desk', series: [{ field: 'notional', label: 'Notional' }], legend: 'none' };
