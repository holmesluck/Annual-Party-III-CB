'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { RdbClient, RdbError, quoteFilterValue } = require('../rdb-client');

test('RDB requests use HTTPS credentials, query filters, and JSON bodies', async () => {
  let captured;
  const client = new RdbClient({
    baseUrl: 'https://example.test/v1/rdb/rest',
    apiKey: 'server-only-key',
    fetchImpl: async (url, options) => {
      captured = { url: new URL(url), options };
      return new Response('[{"lottery_code":12}]', {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  const rows = await client.patch(
    'attendees',
    { reg_code: 'eq.900004', is_signed: 'eq.false' },
    { is_signed: true },
  );

  assert.deepEqual(rows, [{ lottery_code: 12 }]);
  assert.equal(captured.url.pathname, '/v1/rdb/rest/attendees');
  assert.equal(captured.url.searchParams.get('reg_code'), 'eq.900004');
  assert.equal(captured.url.searchParams.get('is_signed'), 'eq.false');
  assert.equal(captured.options.method, 'PATCH');
  assert.equal(captured.options.headers.Authorization, 'Bearer server-only-key');
  assert.equal(captured.options.headers.Prefer, 'return=representation');
  assert.deepEqual(JSON.parse(captured.options.body), { is_signed: true });
});

test('RDB errors expose status for conflict handling without echoing credentials', async () => {
  const client = new RdbClient({
    baseUrl: 'https://example.test/v1/rdb/rest',
    apiKey: 'server-only-key',
    fetchImpl: async () => new Response('duplicate key', { status: 409 }),
  });

  await assert.rejects(
    client.insert('attendees', { reg_code: '900004' }),
    (error) => error instanceof RdbError && error.status === 409 &&
      !error.message.includes('server-only-key'),
  );
});

test('PostgREST filter literals escape quotes and backslashes', () => {
  assert.equal(quoteFilterValue('a,"b\\c'), '"a,\\"b\\\\c"');
});

test('RDB client rejects non-HTTPS production endpoints', () => {
  assert.throws(
    () => new RdbClient({
      baseUrl: 'http://db.example.test/v1/rdb/rest',
      apiKey: 'server-only-key',
    }),
    /must use HTTPS/,
  );
});
