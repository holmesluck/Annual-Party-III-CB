'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const express = require('express');
const multer = require('multer');
const { parse: parseCsv } = require('csv-parse/sync');
const { RdbClient, RdbError, quoteFilterValue } = require('./rdb-client');
const { escapeHtml, renderAdminPage, renderRowsPage } = require('./admin-views');

const ATTENDEE_COLUMNS = [
  'lottery_code',
  'reg_code',
  'seat_number',
  'table_number',
  'is_signed',
  'result',
  'special_claim_status',
].join(',');

const CSV_COLUMNS = [
  ['lottery_code', '抽奖码'],
  ['reg_code', '注册码'],
  ['table_number', '桌号'],
  ['seat_number', '座位号'],
  ['is_signed', '已签到'],
  ['result', '中奖结果'],
  ['special_claim_status', '特殊奖领取'],
];

class HttpError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

function asyncRoute(handler) {
  return (req, res, next) => Promise.resolve(handler(req, res, next)).catch(next);
}

function safeEqual(left, right) {
  if (typeof left !== 'string' || typeof right !== 'string') {
    return false;
  }
  const leftBuffer = Buffer.from(left);
  const rightBuffer = Buffer.from(right);
  return leftBuffer.length === rightBuffer.length &&
    crypto.timingSafeEqual(leftBuffer, rightBuffer);
}

function checkRegCode(value) {
  const code = String(value ?? '').trim();
  if (!/^\d{6}$/.test(code)) {
    throw new HttpError(400, 'reg_code must be 6 digits');
  }
  return code;
}

function parseBoolean(value, fieldName = 'boolean') {
  if (typeof value === 'boolean') {
    return value;
  }
  const normalized = String(value ?? '').trim().toLowerCase();
  if (['true', '1', 'yes', 'on'].includes(normalized)) {
    return true;
  }
  if (['false', '0', 'no', 'off'].includes(normalized)) {
    return false;
  }
  throw new HttpError(400, `${fieldName} must be true or false`);
}

function classifyAwardResult(result) {
  if (result === null || result === undefined ||
      (typeof result === 'string' && !result.trim())) {
    return { status: 'pending', prize: null };
  }
  if (typeof result === 'boolean') {
    return { status: result ? 'won' : 'not_won', prize: null };
  }

  const resultText = String(result).trim();
  if (['false', '0', 'no'].includes(resultText.toLowerCase())) {
    return { status: 'not_won', prize: null };
  }
  if (['true', '1', 'yes'].includes(resultText.toLowerCase())) {
    return { status: 'won', prize: null };
  }
  return { status: 'won', prize: resultText };
}

function attendeeQuery(db, filters = {}, params = {}) {
  return db.select('attendees', filters, {
    select: ATTENDEE_COLUMNS,
    ...params,
  });
}

async function getRegistrationOpen(db) {
  const rows = await db.select(
    'app_settings',
    { setting_key: 'eq.registration_open' },
    { select: 'setting_value', limit: '1' },
  );
  if (!rows.length) {
    throw new HttpError(503, 'Registration setting is not initialized');
  }
  return rows[0].setting_value === 'true';
}

async function setRegistrationOpen(db, isOpen) {
  const rows = await db.patch(
    'app_settings',
    { setting_key: 'eq.registration_open' },
    { setting_value: String(isOpen) },
  );
  if (!rows.length) {
    throw new HttpError(503, 'Registration setting is not initialized');
  }
}

function getPassword(req) {
  return String(req.body?.password ?? req.query.password ?? '');
}

function requireAdmin(req, res, next) {
  const expected = req.app.locals.adminPassword;
  if (!expected || !safeEqual(getPassword(req), expected)) {
    return res.status(403).type('html').send('<h1>Access Denied</h1>');
  }
  return next();
}

function formValue(req, key, fallback = '') {
  const value = req.body?.[key];
  return value === undefined || value === null ? fallback : String(value);
}

function createFiltersFromForm(body, forceWinners = false) {
  const allowed = new Set([
    'lottery_code',
    'reg_code',
    'table_number',
    'seat_number',
    'is_signed',
    'result',
    'special_claim_status',
  ]);
  const filters = {};

  for (const [column, rawValue] of Object.entries(body || {})) {
    if (!allowed.has(column) || column === 'password' || column === 'export') {
      continue;
    }
    const value = String(rawValue ?? '').trim();
    if (!value) {
      continue;
    }
    if (value === '__null' || value === '__notnull') {
      filters[column] = value === '__null' ? 'is.null' : 'not.is.null';
    } else if (column === 'lottery_code') {
      if (!/^\d+$/.test(value)) {
        throw new HttpError(400, 'lottery_code must be numeric');
      }
      filters[column] = `eq.${value}`;
    } else if (column === 'is_signed' || column === 'special_claim_status') {
      filters[column] = `eq.${parseBoolean(value, column)}`;
    } else {
      filters[column] = `ilike.${quoteFilterValue(`*${value}*`)}`;
    }
  }

  if (forceWinners) {
    filters.result = 'not.is.null';
  }
  return filters;
}

function csvEscape(value) {
  const text = String(value ?? '');
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function renderCsv(rows) {
  const lines = [
    CSV_COLUMNS.map(([, title]) => csvEscape(title)).join(','),
    ...rows.map((row) => CSV_COLUMNS.map(([key]) => {
      if (key === 'is_signed' || key === 'special_claim_status') {
        return csvEscape(row[key] ? '是' : '否');
      }
      return csvEscape(row[key] ?? '');
    }).join(',')),
  ];
  return `\uFEFF${lines.join('\r\n')}`;
}

function sendCsv(res, rows, filename) {
  res
    .status(200)
    .set('Content-Type', 'text/csv; charset=utf-8')
    .set('Content-Disposition', `attachment; filename="${filename}"`)
    .send(renderCsv(rows));
}

function createApp({ db, env = process.env } = {}) {
  const rdb = db || new RdbClient({
    baseUrl: env.CLOUDBASE_RDB_REST_URL,
    apiKey: env.CLOUDBASE_APIKEY,
  });
  const app = express();
  const upload = multer({
    storage: multer.memoryStorage(),
    limits: { fileSize: 5 * 1024 * 1024 },
  });

  app.disable('x-powered-by');
  app.locals.adminPassword = env.ADMIN_PASSWORD || '';
  app.use((req, res, next) => {
    const origin = req.get('origin');
    const allowedOrigins = (env.CORS_ORIGINS ||
      'http://localhost:3000,http://localhost:3001,http://139.224.133.69,http://139.224.133.69:80')
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean);

    if (origin && allowedOrigins.includes(origin)) {
      res.set('Access-Control-Allow-Origin', origin);
      res.set('Vary', 'Origin');
      res.set('Access-Control-Allow-Credentials', 'true');
      res.set('Access-Control-Allow-Headers', 'Content-Type,X-API-Key');
      res.set('Access-Control-Allow-Methods', 'GET,POST,OPTIONS');
    }
    if (req.method === 'OPTIONS') {
      return res.sendStatus(204);
    }
    return next();
  });
  app.use(express.json({ limit: '2mb' }));
  app.use(express.urlencoded({ extended: false, limit: '2mb' }));

  app.post('/api/checkin', asyncRoute(async (req, res) => {
    const code = checkRegCode(req.body?.reg_code);
    const rows = await attendeeQuery(
      rdb,
      { reg_code: `eq.${code}` },
      { limit: '1' },
    );
    const attendee = rows[0];
    if (!attendee) {
      return res.json({ status: 'not_found' });
    }
    if (attendee.is_signed) {
      return res.json({
        status: 'already_signed',
        seat_number: attendee.seat_number,
        table_number: attendee.table_number,
        lottery_code: code,
      });
    }

    const registrationOpen = await getRegistrationOpen(rdb);
    if (!registrationOpen) {
      throw new HttpError(403, 'Registration closed');
    }

    const preview = String(req.query.preview ?? '0') === '1';
    if (preview) {
      return res.json({
        status: 'found',
        seat_number: attendee.seat_number,
        table_number: attendee.table_number,
        lottery_code: code,
      });
    }

    const updated = await rdb.patch(
      'attendees',
      { reg_code: `eq.${code}`, is_signed: 'eq.false' },
      { is_signed: true },
    );
    if (!updated.length) {
      const currentRows = await attendeeQuery(
        rdb,
        { reg_code: `eq.${code}` },
        { limit: '1' },
      );
      if (currentRows[0]?.is_signed) {
        return res.json({
          status: 'already_signed',
          seat_number: currentRows[0].seat_number,
          table_number: currentRows[0].table_number,
          lottery_code: code,
        });
      }
      throw new HttpError(409, 'Check-in state changed; please retry');
    }

    return res.json({
      status: 'found',
      seat_number: attendee.seat_number,
      table_number: attendee.table_number,
      lottery_code: code,
    });
  }));

  app.get('/api/raffle/eligibility/:reg_code', asyncRoute(async (req, res) => {
    const expectedKey = env.RAFFLE_SERVICE_API_KEY || '';
    if (!expectedKey) {
      throw new HttpError(503, 'Raffle eligibility API is not configured');
    }
    if (!safeEqual(req.get('x-api-key'), expectedKey)) {
      throw new HttpError(401, 'Invalid API key');
    }

    const code = checkRegCode(req.params.reg_code);
    const rows = await rdb.select(
      'attendees',
      { reg_code: `eq.${code}` },
      { select: 'is_signed', limit: '1' },
    );
    if (!rows.length) {
      throw new HttpError(404, 'Registration code not found');
    }
    return res.json({ eligible: Boolean(rows[0].is_signed) });
  }));

  app.get('/api/status', asyncRoute(async (_req, res) => {
    return res.json({ registration_open: await getRegistrationOpen(rdb) });
  }));

  app.post('/api/award/result', asyncRoute(async (req, res) => {
    const code = checkRegCode(req.body?.reg_code);
    const rows = await rdb.select(
      'attendees',
      { reg_code: `eq.${code}` },
      {
        select: 'result,is_signed,special_claim_status',
        limit: '1',
      },
    );
    if (!rows.length) {
      throw new HttpError(404, 'Registration code not found');
    }
    const attendee = rows[0];
    if (!attendee.is_signed) {
      throw new HttpError(403, 'Please check in before viewing lottery results');
    }

    const result = classifyAwardResult(attendee.result);
    return res.json({
      ...result,
      winning_records: result.status === 'won' ? 1 : 0,
      claimed: Boolean(attendee.special_claim_status),
    });
  }));

  app.post('/api/award/special-claim', asyncRoute(async (req, res) => {
    const code = checkRegCode(req.body?.reg_code);
    const rows = await rdb.select(
      'attendees',
      { reg_code: `eq.${code}` },
      {
        select: 'result,is_signed,special_claim_status',
        limit: '1',
      },
    );
    if (!rows.length) {
      throw new HttpError(404, 'Registration code not found');
    }

    const attendee = rows[0];
    if (!attendee.is_signed) {
      throw new HttpError(403, 'Please check in before claiming a prize');
    }
    if (classifyAwardResult(attendee.result).status !== 'won') {
      throw new HttpError(409, 'This registration code has no winning prize');
    }
    if (attendee.special_claim_status) {
      throw new HttpError(409, 'Prize already claimed');
    }

    const updated = await rdb.patch(
      'attendees',
      {
        reg_code: `eq.${code}`,
        is_signed: 'eq.true',
        special_claim_status: 'eq.false',
        result: `eq.${quoteFilterValue(attendee.result)}`,
      },
      { special_claim_status: true },
    );
    if (!updated.length) {
      const currentRows = await rdb.select(
        'attendees',
        { reg_code: `eq.${code}` },
        {
          select: 'result,is_signed,special_claim_status',
          limit: '1',
        },
      );
      const current = currentRows[0];
      if (current?.special_claim_status) {
        throw new HttpError(409, 'Prize already claimed');
      }
      if (!current || classifyAwardResult(current.result).status !== 'won') {
        throw new HttpError(409, 'This registration code has no winning prize');
      }
      throw new HttpError(409, 'Prize state changed; please query again');
    }

    return res.json({ claimed: true });
  }));

  app.get('/admin', requireAdmin, asyncRoute(async (req, res) => {
    const isOpen = await getRegistrationOpen(rdb);
    return res.type('html').send(renderAdminPage(app.locals.adminPassword, isOpen));
  }));

  app.get('/admin/seating', requireAdmin, asyncRoute(async (_req, res) => {
    const rows = await rdb.select(
      'attendees',
      { seat_number: 'not.is.null' },
      {
        select: 'table_number,seat_number,is_signed',
        order: 'table_number.asc,seat_number.asc',
      },
    );
    const seats = rows.filter((row) =>
      String(row.seat_number ?? '').trim().toLowerCase() !== 'ffff'
    );
    return res.json({
      seats: seats.map((row) => ({
        table_number: row.table_number,
        seat_number: row.seat_number,
        is_signed: Boolean(row.is_signed),
      })),
    });
  }));

  app.post('/admin/query_all', requireAdmin, asyncRoute(async (req, res) => {
    const rows = await attendeeQuery(
      rdb,
      {},
      { order: 'lottery_code.asc' },
    );
    return res.type('html').send(
      renderRowsPage(rows, '全部人员', app.locals.adminPassword),
    );
  }));

  app.post('/admin/query_remaining', requireAdmin, asyncRoute(async (req, res) => {
    const rows = await attendeeQuery(
      rdb,
      { is_signed: 'eq.false' },
      { order: 'lottery_code.asc' },
    );
    return res.type('html').send(
      renderRowsPage(rows, '剩余未签到人员', app.locals.adminPassword),
    );
  }));

  app.post('/admin/query', requireAdmin, asyncRoute(async (req, res) => {
    const lotteryCode = formValue(req, 'lottery_code');
    if (!/^\d+$/.test(lotteryCode)) {
      throw new HttpError(400, 'lottery_code must be numeric');
    }
    const rows = await attendeeQuery(
      rdb,
      { lottery_code: `eq.${lotteryCode}` },
      { limit: '1' },
    );
    const title = rows.length ? '单查结果' : '未找到该抽奖码';
    return res.type('html').send(
      renderRowsPage(rows, title, app.locals.adminPassword),
    );
  }));

  app.post('/admin/winners', requireAdmin, asyncRoute(async (_req, res) => {
    const rows = await attendeeQuery(
      rdb,
      { result: 'not.is.null' },
      { order: 'lottery_code.asc' },
    );
    return res.type('html').send(
      renderRowsPage(rows, '中奖名单', app.locals.adminPassword),
    );
  }));

  app.post('/admin/add', requireAdmin, asyncRoute(async (req, res) => {
    const regCode = checkRegCode(formValue(req, 'reg_code'));
    const seatNumber = formValue(req, 'seat_number').trim();
    const tableNumber = formValue(req, 'table_number').trim();
    if (!seatNumber || !tableNumber) {
      throw new HttpError(400, 'seat_number and table_number are required');
    }
    const rows = await rdb.insert('attendees', {
      reg_code: regCode,
      seat_number: seatNumber,
      table_number: tableNumber,
      is_signed: false,
    });
    return res.json({
      message: 'Added',
      lottery_code: rows[0]?.lottery_code ?? null,
    });
  }));

  app.post('/admin/update', requireAdmin, asyncRoute(async (req, res) => {
    const lotteryCode = formValue(req, 'lottery_code');
    if (!/^\d+$/.test(lotteryCode)) {
      throw new HttpError(400, 'lottery_code must be numeric');
    }

    const changes = {};
    for (const field of ['seat_number', 'table_number']) {
      const value = formValue(req, field).trim();
      if (value) {
        changes[field] = value;
      }
    }
    const signed = formValue(req, 'is_signed');
    if (signed !== '') {
      changes.is_signed = parseBoolean(signed, 'is_signed');
    }
    const result = formValue(req, 'result').trim();
    if (result) {
      changes.result = result;
    }
    const claimed = formValue(req, 'special_claim_status');
    if (claimed !== '') {
      changes.special_claim_status = parseBoolean(claimed, 'special_claim_status');
    }
    if (!Object.keys(changes).length) {
      return res.json({ message: 'No updates' });
    }

    await rdb.patch(
      'attendees',
      { lottery_code: `eq.${lotteryCode}` },
      changes,
    );
    return res.json({ message: 'Updated' });
  }));

  app.post('/admin/delete', requireAdmin, asyncRoute(async (req, res) => {
    const lotteryCode = formValue(req, 'lottery_code');
    if (!/^\d+$/.test(lotteryCode)) {
      throw new HttpError(400, 'lottery_code must be numeric');
    }
    const rows = await rdb.select(
      'attendees',
      { lottery_code: `eq.${lotteryCode}` },
      { select: 'reg_code', limit: '1' },
    );
    if (!rows.length) {
      return res.json({ message: 'Lottery code not found' });
    }
    await rdb.delete('attendees', { lottery_code: `eq.${lotteryCode}` });
    return res.json({ message: 'Deleted' });
  }));

  app.post('/admin/upload_csv', upload.single('file'), requireAdmin, asyncRoute(async (req, res) => {
    if (!req.file) {
      throw new HttpError(400, 'CSV file is required');
    }
    if (!req.file.originalname.toLowerCase().endsWith('.csv')) {
      throw new HttpError(400, 'Only CSV files allowed');
    }

    let records;
    try {
      records = parseCsv(req.file.buffer, {
        bom: true,
        columns: true,
        skip_empty_lines: true,
        trim: false,
      });
    } catch {
      throw new HttpError(400, 'Invalid CSV file');
    }

    let inserted = 0;
    let updated = 0;
    const mutableColumns = new Set([
      'seat_number',
      'table_number',
      'is_signed',
      'result',
      'special_claim_status',
    ]);

    for (const record of records) {
      const rawCode = String(record.reg_code ?? '').trim();
      if (!rawCode) {
        continue;
      }
      const regCode = checkRegCode(rawCode);
      const changes = {};
      for (const [column, rawValue] of Object.entries(record)) {
        if (!mutableColumns.has(column)) {
          continue;
        }
        const value = String(rawValue ?? '').trim();
        if (column === 'is_signed' || column === 'special_claim_status') {
          changes[column] = value ? parseBoolean(value, column) : false;
        } else {
          changes[column] = value || null;
        }
      }

      const existing = await rdb.select(
        'attendees',
        { reg_code: `eq.${regCode}` },
        { select: 'reg_code', limit: '1' },
      );
      if (existing.length) {
        if (Object.keys(changes).length) {
          await rdb.patch('attendees', { reg_code: `eq.${regCode}` }, changes);
        }
        updated += 1;
        continue;
      }

      try {
        await rdb.insert('attendees', { reg_code: regCode, ...changes });
        inserted += 1;
      } catch (error) {
        if (!(error instanceof RdbError) || error.status !== 409) {
          throw error;
        }
        const racedInsert = await rdb.select(
          'attendees',
          { reg_code: `eq.${regCode}` },
          { select: 'reg_code', limit: '1' },
        );
        if (!racedInsert.length) {
          throw error;
        }
        if (Object.keys(changes).length) {
          await rdb.patch('attendees', { reg_code: `eq.${regCode}` }, changes);
        }
        updated += 1;
      }
    }

    return res.json({ message: `Processed: ${inserted} inserted, ${updated} updated` });
  }));

  app.post('/admin/open', requireAdmin, asyncRoute(async (_req, res) => {
    await setRegistrationOpen(rdb, true);
    return res.redirect(302, `/admin?password=${encodeURIComponent(app.locals.adminPassword)}`);
  }));

  app.post('/admin/close', requireAdmin, asyncRoute(async (_req, res) => {
    await setRegistrationOpen(rdb, false);
    return res.redirect(302, `/admin?password=${encodeURIComponent(app.locals.adminPassword)}`);
  }));

  app.post('/admin/truncate', requireAdmin, asyncRoute(async (_req, res) => {
    await rdb.delete('attendees', { lottery_code: 'not.is.null' });
    return res.json({ message: 'All attendees deleted' });
  }));

  app.post('/admin/v2/query_all', requireAdmin, asyncRoute(async (req, res) => {
    const filters = createFiltersFromForm(req.body);
    const rows = await attendeeQuery(rdb, filters, { order: 'lottery_code.asc' });
    if (String(req.query.export ?? '0') === '1') {
      return sendCsv(res, rows, 'filtered_attendees.csv');
    }
    return res.type('html').send(
      renderRowsPage(rows, '高级查询 (全列过滤)', app.locals.adminPassword, {
        advanced: true,
      }),
    );
  }));

  app.post('/admin/v2/winners', requireAdmin, asyncRoute(async (req, res) => {
    const filters = createFiltersFromForm(req.body, true);
    const rows = await attendeeQuery(rdb, filters, { order: 'lottery_code.asc' });
    if (String(req.query.export ?? '0') === '1') {
      return sendCsv(res, rows, 'filtered_winners.csv');
    }
    return res.type('html').send(
      renderRowsPage(rows, '中奖名单（过滤版）', app.locals.adminPassword, {
        advanced: true,
      }),
    );
  }));

  app.get('/healthz', asyncRoute(async (_req, res) => {
    await getRegistrationOpen(rdb);
    return res.json({ status: 'ok' });
  }));

  const publicRoot = path.join(__dirname, 'public');
  app.use(express.static(publicRoot, { index: false, dotfiles: 'deny' }));
  app.get('/', (_req, res) => {
    const indexPath = path.join(publicRoot, 'index.html');
    if (!fs.existsSync(indexPath)) {
      return res.status(503).type('text').send('Frontend build is missing');
    }
    return res.sendFile(indexPath);
  });

  app.use((_req, res) => {
    return res.status(404).json({ detail: 'Not Found' });
  });

  app.use((error, _req, res, _next) => {
    if (error instanceof HttpError) {
      return res.status(error.status).json({ detail: error.detail });
    }
    if (error instanceof RdbError) {
      console.error('CloudBase RDB REST error:', error.status);
      return res.status(502).json({ detail: 'Database request failed' });
    }
    if (error?.code === 'LIMIT_FILE_SIZE') {
      return res.status(413).json({ detail: 'CSV file exceeds the 5 MB limit' });
    }
    if (error instanceof SyntaxError && 'body' in error) {
      return res.status(400).json({ detail: 'Invalid request body' });
    }
    console.error('Unhandled request error:', error?.message || error);
    return res.status(500).json({ detail: 'Internal server error' });
  });

  return app;
}

if (require.main === module) {
  const app = createApp();
  app.listen(9000, '0.0.0.0', () => {
    console.log('Annual party API listening on 0.0.0.0:9000');
  });
}

module.exports = {
  createApp,
  classifyAwardResult,
  checkRegCode,
  createFiltersFromForm,
  getRegistrationOpen,
  setRegistrationOpen,
};
