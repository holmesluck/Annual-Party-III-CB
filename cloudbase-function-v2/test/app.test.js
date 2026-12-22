'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createApp } = require('../index');

async function startApp(db, extraEnv = {}) {
  const app = createApp({
    db,
    env: {
      ADMIN_PASSWORD: 'admin-test',
      RAFFLE_SERVICE_API_KEY: 'raffle-test',
      CORS_ORIGINS: '',
      ...extraEnv,
    },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise((resolve) => server.once('listening', resolve));
  const address = server.address();
  return {
    baseUrl: `http://127.0.0.1:${address.port}`,
    close: () => new Promise((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
    }),
  };
}

test('eligibility endpoint requires its service API key', async (t) => {
  let databaseCalls = 0;
  const app = await startApp({
    select: async () => {
      databaseCalls += 1;
      return [];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/raffle/eligibility/900004`);
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { detail: 'Invalid API key' });
  assert.equal(databaseCalls, 0);
});

test('eligibility endpoint only returns the signed-in boolean', async (t) => {
  const app = await startApp({
    select: async (table) => {
      assert.equal(table, 'attendees');
      return [{ is_signed: true }];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/raffle/eligibility/900004`, {
    headers: { 'X-API-Key': 'raffle-test' },
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { eligible: true });
});

test('check-in preview does not mutate the attendee', async (t) => {
  const calls = [];
  const app = await startApp({
    select: async (table, filters) => {
      calls.push(['select', table, filters]);
      if (table === 'attendees') {
        return [{
          reg_code: '900004',
          seat_number: 'A1',
          table_number: 'A',
          is_signed: false,
        }];
      }
      return [{ setting_value: 'true' }];
    },
    patch: async (...args) => {
      calls.push(['patch', ...args]);
      return [];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/checkin?preview=1`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: '900004' }),
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    status: 'found',
    seat_number: 'A1',
    table_number: 'A',
    lottery_code: '900004',
  });
  assert.equal(calls.filter(([kind]) => kind === 'patch').length, 0);
});

test('confirmed check-in uses a conditional update and returns the assigned seat', async (t) => {
  const updates = [];
  const app = await startApp({
    select: async (table) => table === 'attendees'
      ? [{
        reg_code: '900004',
        seat_number: 'A1',
        table_number: 'A',
        is_signed: false,
      }]
      : [{ setting_value: 'true' }],
    patch: async (table, filters, changes) => {
      updates.push({ table, filters, changes });
      return [{ is_signed: true }];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/checkin`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: '900004' }),
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    status: 'found',
    seat_number: 'A1',
    table_number: 'A',
    lottery_code: '900004',
  });
  assert.deepEqual(updates, [{
    table: 'attendees',
    filters: { reg_code: 'eq.900004', is_signed: 'eq.false' },
    changes: { is_signed: true },
  }]);
});

test('check-in remains closed until the persistent setting is opened', async (t) => {
  const calls = [];
  const app = await startApp({
    select: async (table) => {
      if (table === 'attendees') {
        return [{
          reg_code: '900004',
          seat_number: 'A1',
          table_number: 'A',
          is_signed: false,
        }];
      }
      return [{ setting_value: 'false' }];
    },
    patch: async (...args) => {
      calls.push(args);
      return [];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/checkin`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: '900004' }),
  });
  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { detail: 'Registration closed' });
  assert.equal(calls.length, 0);
});

test('prize claim is an atomic conditional update', async (t) => {
  const calls = [];
  const app = await startApp({
    select: async () => [{
      result: 'First Prize',
      is_signed: true,
      special_claim_status: false,
    }],
    patch: async (table, filters, changes) => {
      calls.push({ table, filters, changes });
      return [{ special_claim_status: true }];
    },
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/award/special-claim`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: '900004' }),
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { claimed: true });
  assert.deepEqual(calls, [{
    table: 'attendees',
    filters: {
      reg_code: 'eq.900004',
      is_signed: 'eq.true',
      special_claim_status: 'eq.false',
      result: 'eq."First Prize"',
    },
    changes: { special_claim_status: true },
  }]);
});

test('award result preserves the winning record and prize response fields', async (t) => {
  const app = await startApp({
    select: async () => [{
      result: 'First Prize',
      is_signed: true,
      special_claim_status: false,
    }],
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/award/result`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reg_code: '900004' }),
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    status: 'won',
    prize: 'First Prize',
    winning_records: 1,
    claimed: false,
  });
});

test('CSV import uses separate lookup and insert/update requests', async (t) => {
  const calls = [];
  const app = await startApp({
    select: async (table, filters) => {
      calls.push(['select', table, filters]);
      if (filters.reg_code === 'eq.900004') {
        return [{ reg_code: '900004' }];
      }
      return [];
    },
    patch: async (...args) => {
      calls.push(['patch', ...args]);
      return [{ reg_code: '900004' }];
    },
    insert: async (...args) => {
      calls.push(['insert', ...args]);
      return [{ lottery_code: 11 }];
    },
  });
  t.after(() => app.close());

  const form = new FormData();
  form.set('password', 'admin-test');
  form.set('file', new Blob([
    'reg_code,seat_number,table_number,is_signed,special_claim_status,general_award\n' +
    '900004,A1,1,true,false,legacy-value\n' +
    '900005,A2,1,,,ignored\n',
  ], { type: 'text/csv' }), 'attendees.csv');

  const response = await fetch(`${app.baseUrl}/admin/upload_csv`, {
    method: 'POST',
    body: form,
  });
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {
    message: 'Processed: 1 inserted, 1 updated',
  });
  assert.equal(calls.filter(([kind]) => kind === 'select').length, 2);
  assert.equal(calls.filter(([kind]) => kind === 'patch').length, 1);
  assert.equal(calls.filter(([kind]) => kind === 'insert').length, 1);
  assert.deepEqual(calls.find(([kind]) => kind === 'insert')[2], {
    reg_code: '900005',
    seat_number: 'A2',
    table_number: '1',
    is_signed: false,
    special_claim_status: false,
  });
});

test('uninitialized settings produce an explicit service error', async (t) => {
  const app = await startApp({
    select: async () => [],
  });
  t.after(() => app.close());

  const response = await fetch(`${app.baseUrl}/api/status`);
  assert.equal(response.status, 503);
  assert.deepEqual(await response.json(), {
    detail: 'Registration setting is not initialized',
  });
});

test('admin page replaces runtime placeholders and requires the admin password', async (t) => {
  const app = await startApp({
    select: async () => [{ setting_value: 'false' }],
  });
  t.after(() => app.close());

  const denied = await fetch(`${app.baseUrl}/admin`);
  assert.equal(denied.status, 403);

  const response = await fetch(`${app.baseUrl}/admin?password=admin-test`);
  assert.equal(response.status, 200);
  const html = await response.text();
  assert.match(html, /class="pixel-bar off"/);
  assert.match(html, /name="password" value="admin-test"/);
  assert.doesNotMatch(html, /\{\{ (?:LIGHT_CLASS|ADMIN_PASSWORD|ADMIN_URL_PASSWORD|LANGUAGE_TOGGLE_SCRIPT) \}\}/);
});
