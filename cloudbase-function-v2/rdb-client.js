'use strict';

class RdbError extends Error {
  constructor(status, responseBody) {
    super(`CloudBase RDB REST request failed with status ${status}`);
    this.name = 'RdbError';
    this.status = status;
    this.responseBody = responseBody;
  }
}

class RdbClient {
  constructor({ baseUrl, apiKey, fetchImpl = globalThis.fetch }) {
    if (!baseUrl) {
      throw new Error('CLOUDBASE_RDB_REST_URL is required');
    }
    if (!apiKey) {
      throw new Error('CLOUDBASE_APIKEY is required');
    }

    const parsedUrl = new URL(baseUrl);
    if (parsedUrl.protocol !== 'https:' &&
        !['localhost', '127.0.0.1'].includes(parsedUrl.hostname)) {
      throw new Error('CloudBase RDB REST URL must use HTTPS');
    }
    if (!parsedUrl.pathname.replace(/\/+$/, '').endsWith('/v1/rdb/rest')) {
      throw new Error('CLOUDBASE_RDB_REST_URL must end with /v1/rdb/rest');
    }

    this.baseUrl = baseUrl.replace(/\/+$/, '');
    this.apiKey = apiKey;
    this.fetchImpl = fetchImpl;
  }

  async request(table, {
    method = 'GET',
    filters = {},
    params = {},
    body,
    prefer,
  } = {}) {
    const url = new URL(`${this.baseUrl}/${encodeURIComponent(table)}`);
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value));
      }
    }
    for (const [key, value] of Object.entries(filters)) {
      if (value !== undefined && value !== null) {
        url.searchParams.set(key, String(value));
      }
    }

    const headers = {
      Accept: 'application/json',
      Authorization: `Bearer ${this.apiKey}`,
    };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
    }
    if (prefer) {
      headers.Prefer = prefer;
    }

    const response = await this.fetchImpl(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const responseText = await response.text();

    if (!response.ok) {
      throw new RdbError(response.status, responseText);
    }
    if (!responseText) {
      return [];
    }

    return JSON.parse(responseText);
  }

  select(table, filters = {}, params = {}) {
    return this.request(table, { filters, params });
  }

  insert(table, row) {
    return this.request(table, {
      method: 'POST',
      body: row,
      prefer: 'return=representation',
    });
  }

  patch(table, filters, changes) {
    return this.request(table, {
      method: 'PATCH',
      filters,
      body: changes,
      prefer: 'return=representation',
    });
  }

  delete(table, filters) {
    return this.request(table, {
      method: 'DELETE',
      filters,
    });
  }
}

function quoteFilterValue(value) {
  return `"${String(value).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
}

module.exports = {
  RdbClient,
  RdbError,
  quoteFilterValue,
};
