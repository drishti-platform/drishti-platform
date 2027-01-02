// Copyright (c) 2026 Ashutosh Sinha <ajsinha@gmail.com>. All rights reserved.
// Drishti platform. Proprietary: see LICENSE.
//
// The two packages belong together, and the GenUI sample of the same release carries them unchanged (its own suite runs in the
// drill's extras leg; this says what that suite is running on).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join, relative } from 'node:path';
import { ELEMENTS, RACHANA, GENUI } from './env.mjs';

const json = (p) => JSON.parse(readFileSync(p, 'utf8'));
const vendored = json(join(GENUI, 'vendor', 'VERSIONS.json'));
const release = json(join(ELEMENTS, 'drishti-elements.json')).version;

const files = (root) => readdirSync(root, { recursive: true, withFileTypes: true }).filter((e) => e.isFile()).map((e) => relative(root, join(e.parentPath, e.name)));

/** Every file under `copy` that `original` also has holds the same bytes; `copy` must not hold a file `original` lacks. */
function same(original, copy) {
  const mine = files(copy);
  assert.ok(mine.length, `${copy} holds no file`);
  assert.deepEqual(mine.filter((f) => !existsSync(join(original, f))), [], `files of ${copy} that the release does not have`);
  assert.deepEqual(mine.filter((f) => !readFileSync(join(original, f)).equals(readFileSync(join(copy, f)))), [], `files of ${copy} that differ from the release`);
}

test('the Elements inside the Rachana package is the Elements release of the pin', () => {
  const inside = readdirSync(join(RACHANA, 'web', 'vendor', 'drishti-elements'));
  assert.deepEqual(inside, [release]);
  assert.equal(vendored.elements.version, release);
});

test('the GenUI sample vendors the released libraries, byte for byte', () => {
  const v = join(GENUI, 'vendor', 'drishti-elements', release);
  for (const folder of ['elements', 'css', 'themes', 'vendor']) same(join(ELEMENTS, folder), join(v, folder));
});

test('the GenUI sample vendors the released Rachana runtime', () => {
  same(join(RACHANA, 'web', 'rachana', 'src'), join(GENUI, 'vendor', 'rachana', 'js', 'src'));
  same(join(RACHANA, 'bundle'), join(GENUI, 'vendor', 'rachana', 'js', 'bundle'));
});
