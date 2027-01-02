// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// Where the released packages are (run.py sets these): the tests import nothing from any repository.
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

function need(name) {
  const v = process.env[name];
  if (!v) throw new Error(`${name} is not set: run the proof with python3 reuse/run.py`);
  return v;
}

export const ELEMENTS = need('REUSE_ELEMENTS');
export const RACHANA = need('REUSE_RACHANA');
export const GENUI = need('REUSE_GENUI');

export const elements = (library) => import(pathToFileURL(join(ELEMENTS, 'elements', library, 'src', 'drishti_index.js')).href);
export const rachana = (file) => import(pathToFileURL(join(RACHANA, 'web', 'rachana', 'src', file)).href);
export const bundle = pathToFileURL(join(RACHANA, 'bundle', 'rachana.runtime.js')).href;
export const consumer = (file) => new URL(`../consumer/${file}`, import.meta.url);
