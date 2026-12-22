# Annual-Party-III
This is version III of the online registration platform for our company's annual party,deployed to cloudbase of tencent

## Local setup

### Backend

1. Create a PostgreSQL database and run `fastapi-checkin/init.sql` in it.
2. Copy `fastapi-checkin/.env.example` to `fastapi-checkin/.env` and set
   `DATABASE_URL`, `REDIS_URL`, a strong `ADMIN_PASSWORD`, and a separate
   `RAFFLE_SERVICE_API_KEY`.
3. From `fastapi-checkin`, install `requirements.txt` and start the API:

   ```powershell
   python -m pip install -r requirements.txt
   python -m uvicorn main:app --host 0.0.0.0 --port 8000
   ```

### Frontend

From `vue-checkin`, install dependencies and build the static site:

```powershell
npm ci
npm run build
```

The generated `dist/` directory can be deployed to a static web host. Configure
the production web server to proxy `/api` requests to the backend. Do not expose
the development Vite server or the admin endpoints directly to the public
internet.

### Existing database migration

Back up the database, then run `fastapi-checkin/drop_obsolete_attendee_columns.sql`
once against the existing database. It drops the retired `general_award`,
`claim_status`, and `verify_hash_code` columns; those stored values cannot be
recovered after the migration.

### Raffle-service eligibility API

The deployed raffle service can check a registration code server-to-server:

```http
GET /api/raffle/eligibility/900004
X-API-Key: <RAFFLE_SERVICE_API_KEY>
```

The response is `{"eligible": true}` only after check-in (`is_signed = true`);
an unregistered code returns 404. Keep the API key only in the raffle service's
server-side configuration, and use HTTPS.

## CloudBase Function V2

The Node.js 24 HTTP-function migration, CloudBase PostgreSQL REST setup, and
deployment steps are documented in
[`cloudbase-function-v2/README.md`](./cloudbase-function-v2/README.md).

## Simulate a prize claim

Import `fastapi-checkin/test_attendees.csv` from the admin page. The test data
includes signed-in winners `900004` (first prize), `900008` (second prize), and
`900010` (grand prize). Re-importing the CSV resets special-prize claim status.

On the check-in page, enter `900004`, then select **Check lottery result**.
Verify that it shows one winning record and the first prize, then choose
**Confirm prize claim**. Query the result again to verify that the prize is
marked as claimed. The other two signed-in winners can be used to repeat the
flow.
