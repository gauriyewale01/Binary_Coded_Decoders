import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const pagePath = path.resolve(here, '../../src/pages/department/AdminSatellite.jsx');
const source = fs.readFileSync(pagePath, 'utf8');

test('satellite page has no hardcoded study area or sample-as-latest', () => {
  assert.doesNotMatch(source, /Nashik/i);
  assert.doesNotMatch(source, /Bundled sample/i);
  assert.doesNotMatch(source, /sample_preview_available/);
  assert.match(source, /No live analysis map yet/);
});

test('satellite page offers every supported disaster type', () => {
  for (const disaster of ['flood', 'wildfire', 'drought', 'landslide', 'cyclone']) {
    assert.match(source, new RegExp(`value: '${disaster}'`), `missing disaster ${disaster}`);
  }
});

test('satellite page has area, date and rolling inputs', () => {
  assert.match(source, /Bounding box/);
  assert.match(source, /Point \+ radius/);
  assert.match(source, /Fixed before\/after dates/);
  assert.match(source, /Recent \(rolling/);
  assert.match(source, /radiusKm/);
  assert.match(source, /baselineDays/);
  assert.match(source, /disaster_type/);
  assert.match(source, /\/api\/v1\/satellite\/analyses/);
});
