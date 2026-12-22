# Annual Party - CloudBase Function V2

This folder contains the Node.js 24 HTTP service that replaces the FastAPI
backend when deploying to a CloudBase Function V2 environment. It uses the
CloudBase PostgreSQL REST gateway; it does not use a TCP PostgreSQL connection,
`pg`, Redis, or a VPC.

## Database setup

The existing `attendees` table and its columns remain unchanged. The admin
open/close check-in switch must be persistent across function instances, so run
[`cloudbase-settings-migration.sql`](./cloudbase-settings-migration.sql) once
in the CloudBase PostgreSQL SQL console. This creates `app_settings`, grants
`service_role` access, and initializes registration as open.

## Function configuration

Create an **HTTP Cloud Function V2** using Node.js 24. Configure:

- `CLOUDBASE_RDB_REST_URL`: HTTPS base URL ending in
  `/v1/rdb/rest` (for example,
  `https://<environment-id>.api.tcloudbasegateway.com/v1/rdb/rest`).
- `ADMIN_PASSWORD`: a strong, unique admin password.
- `RAFFLE_SERVICE_API_KEY`: a separate random key shared only with the raffle
  service.
- `CORS_ORIGINS`: optional comma-separated origins for local development. For
  the bundled production frontend, same-origin requests need no CORS entry.
- In the function's **API Key Settings**, select the key with the required
  `service_role` database permissions. CloudBase injects it as
  `CLOUDBASE_APIKEY`; do not put it in source code or the frontend.

The function must be created as an **HTTP** function. The bootstrap starts the
server on `0.0.0.0:9000`, which is required by Function V2. The database key
only travels in server-side HTTPS requests to the REST gateway.

## Build and deploy

From the repository root:

```powershell
npm --prefix .\vue-checkin ci
npm --prefix .\cloudbase-function-v2 ci
npm --prefix .\cloudbase-function-v2 run build:frontend
npm --prefix .\cloudbase-function-v2 test
```

The root `cloudbaserc.json` declares this folder as a public HTTP function
using Node.js 24. Deploy it with the CloudBase CLI from the repository root:

```powershell
tcb fn deploy annual-party-api -e <environment-id>
```

The frontend build is copied into the generated `public` folder and is served
from the same function domain. It can be rebuilt independently with
`npm run build:frontend`.

## API compatibility and migration notes

The existing check-in, raffle eligibility, prize result/claim, admin, seating,
CSV import/export, and registration status routes keep their current paths.
Registration state now lives in `app_settings`, rather than process memory, so
all scaled instances use the same value. Prize claims and check-ins use
conditional REST `PATCH` operations to avoid duplicate concurrent updates.
Redis was removed; check-in reads and writes go directly through the database
REST gateway.

The REST gateway does not support upsert, so CSV import checks for each
registration code and then inserts or updates it. Rows are processed
individually; a failure can leave earlier rows from the same CSV applied. The
admin "delete all" route removes attendee rows but cannot reset the generated
`lottery_code` identity sequence through the REST API.

## Tradeoffs

- Function V2 only runs Node.js 24, so this is a parallel Node implementation;
  the original FastAPI backend is retained for rollback/reference.
- Function V2 has no VPC or fixed egress IP. The public CloudBase REST gateway
  works without either, but private services and IP-allowlisted destinations
  cannot be reached directly.
- Removing Redis simplifies consistency but adds a REST request for each
  check-in and can increase latency under load.
- CSV import performs multiple REST requests per row and is not transactional.
- Function V2 bills by instance runtime (including warm idle retention), not
  per function invocation. Sparse traffic can incur the one-minute minimum;
  cold starts are documented at roughly 1-2 seconds.
- The frontend and backend are deployed together when using the bundled
  `public` directory, so a frontend release also requires updating the
  function.

The CloudBase Function V2 constraints and deployment details are documented in
the [official V2 overview](https://docs.cloudbase.net/cloud-function/v2) and
[HTTP function guide](https://docs.cloudbase.net/cloud-function/v2/http-function).
