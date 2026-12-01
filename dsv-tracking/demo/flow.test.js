// Run: NODE_USE_ENV_PROXY=1 node --test   (LIVE=0 skips the tests that call mydsv.com)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { extractId, transform, getTracking } = require('./flow');

const ID = '39198b33-fde1-368b-b5d2-c60afe087a50';
const raw = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures/dsv-raw.json'), 'utf8'));
const expected = JSON.parse(fs.readFileSync(path.join(__dirname, '../sample-response.json'), 'utf8'));
const live = process.env.LIVE !== '0';

test('extractId: full public link', () => {
  assert.equal(extractId(`https://mydsv.com/new/tracking/shipment-details-public?id=${ID}`), ID);
});
test('extractId: link with extra query params', () => {
  assert.equal(extractId(`https://mydsv.com/new/tracking/shipment-details-public?id=${ID}&lang=da`), ID);
});
test('extractId: bare ID with spaces', () => {
  assert.equal(extractId(`  ${ID}  `), ID);
});
test('extractId: empty input', () => {
  assert.equal(extractId(''), '');
  assert.equal(extractId(undefined), '');
});

test('transform: real DSV response matches sample-response.json', () => {
  assert.deepEqual(transform(raw), expected);
});
test('transform: output matches response-schema.json field types', () => {
  const schema = JSON.parse(fs.readFileSync(path.join(__dirname, '../response-schema.json'), 'utf8'));
  const out = transform(raw);
  for (const [k, def] of Object.entries(schema.properties)) {
    if (k === 'error') continue; // only present on failures
    if (def.type === 'array') assert.ok(Array.isArray(out[k]), k);
    else assert.equal(typeof out[k], def.type, k);
  }
  for (const m of out.milestones) {
    for (const [k, def] of Object.entries(schema.properties.milestones.items.properties)) {
      assert.equal(typeof m[k], def.type, `milestones.${k}`);
    }
  }
});
test('transform: missing milestones and locations do not crash', () => {
  const out = transform({ status: 'BOOKED', milestones: null, calculatedShipmentId: null });
  assert.deepEqual(out.milestones, []);
  assert.equal(out.shipmentId, '');
  const one = transform({ milestones: [{ milestoneType: 'Booked', date: null, location: null, checked: true }] });
  assert.deepEqual(one.milestones[0], { step: 'Booked', date: '', estimation: '', place: '', country: '', done: true });
});

test('getTracking: rejects non-ID input without calling DSV', async () => {
  let called = false;
  const r = await getTracking('hello', async () => { called = true; });
  assert.equal(r.statusCode, 400);
  assert.equal(called, false);
});
test('getTracking: DSV 500 becomes 502 with empty milestones', async () => {
  const r = await getTracking(ID, async () => ({ ok: false, status: 500 }));
  assert.equal(r.statusCode, 502);
  assert.deepEqual(r.body.milestones, []);
});

test('LIVE: known shipment returns the 4 milestones', { skip: !live }, async () => {
  const r = await getTracking(ID);
  assert.equal(r.statusCode, 200);
  assert.equal(r.body.shipmentId, 'NAKD1-21313');
  assert.deepEqual(r.body.milestones.map((m) => m.step), ['Booked', 'Pickup', 'In transit via', 'Delivered']);
});
test('LIVE: unknown shipment returns NOT_FOUND', { skip: !live }, async () => {
  const r = await getTracking('00000000-0000-0000-0000-000000000000');
  assert.equal(r.statusCode, 404);
  assert.equal(r.body.error, 'NOT_FOUND');
});
