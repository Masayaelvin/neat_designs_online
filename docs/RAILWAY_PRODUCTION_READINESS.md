# Neat Designs — Railway Production Readiness Audit

Audit date: 2026-12-28

Repository: `Masayaelvin/neat_designs_online`

Branch: `master`

Audited commit: `e22ba20 Merge pull request #1 from Masayaelvin/dev_storefront`

Scope: repository audit and planning only. No application source, configuration, dependencies, schema, or Git history was changed.

## A. Executive summary

### Current readiness

The application has some useful deployment foundations, but staging is **not yet ready for a first Railway deployment**. The repository has a production settings module, Gunicorn in requirements, a Procfile-style start command, MySQL configuration, and static configuration. It also has important gaps:

- `config/settings/base.py` hard-codes `ALLOWED_HOSTS` and can import an absent secret key safely enough for base/development use, but production settings require the secret key and a hosts/CSRF configuration.
- Production settings do not configure `SECURE_PROXY_SSL_HEADER`, a proxy-trusted HTTPS setting, or a clearly documented Railway header contract.
- Static files have `STATIC_ROOT` and `STATICFILES_DIRS`, and WhiteNoise is in middleware. Production settings do not configure Django 5.2's static `STORAGES` for an explicit WhiteNoise manifest/compression backend.
- Uploaded media is filesystem-backed (`MEDIA_ROOT = BASE_DIR / "media"`). Production URLs are not served in `config/urls.py` when `DEBUG=False`, and Railway service storage is ephemeral unless a volume/bucket/external object service is configured.
- Railway MySQL and private networking are available, but no project/host-specific Railway service variables or provisioning state is present. The application consumes `MYSQL_*`, while Railway MySQL also exposes `MYSQLHOST`, `MYSQLPORT`, `MYSQLUSER`, `MYSQLPASSWORD`, and `MYSQLDATABASE`.
- The Procfile's Gunicorn command is compatible with `$PORT`, but there is no repository deployment manifest, collectstatic command, or pre-deploy/migration command. A Nixpacks/Railpack build may be possible, but the exact Railway build result requires verification.
- No Dockerfile, `railway.toml`, `railway.json`, or Nixpacks config is present. These are not inherently required; Procfile/Railpack should not be combined unnecessarily.
- Daraja is implemented and sandbox/test-safe in tests, but staging and callback public-HTTPS configuration must be provisioned and verified. Live/staging environment isolation must be enforced operationally.
- Google OAuth has Allauth provider configuration, but credentials and a `django.contrib.sites` SocialApp/database setup are not established in source and may require verification in deployed data.
- Test settings use a separate test MySQL account/database and locmem or dummy providers. The audit did not run the suite because an isolated test database is not provisioned in the repository environment and tests may create/migrate a test database; explicit migration execution was excluded.

### Major blockers

1. Confirm/prepare an environment-specific production settings and secret-variable contract.
2. Provision MySQL and map Railway variables to the application's `MYSQL_*` names.
3. Decide and implement uploaded-media serving and persistence.
4. Configure static collection/WhiteNoise and verify it.
5. Configure Railway start/pre-deploy commands and health check.
6. Configure Daraja sandbox callback and confirm public HTTPS.
7. Configure Google OAuth/SocialApp and email only if those features are required for the staging acceptance scope.

### Recommended architecture

For staging: one Django application service, one Railway MySQL service, Railway private networking, WhiteNoise for application static assets, and a chosen persistent media solution. Railway private network MySQL is preferred over public TCP access. Uploaded media should use an external S3/R2-compatible provider or a Railway/private/proxied object-storage design for production; a Railway volume is a lower-complexity demo option only if its replica, serving, backup, and migration constraints are acceptable. It is not sufficient to mount `MEDIA_ROOT` and assume it is publicly served.

The application **can proceed to staging once** critical database, environment, static, media, and callback decisions are implemented and validated. It should not be treated as production-ready until the production launch rows in the roadmap are complete.

### Risk and trust labels

- “Available on Railway” below is based on the cited Railway documentation current at audit time.
- “Available in project” is based on repository evidence.
- Details specific to an actual Railway project, plan, database template state, domain, variables, and volumes are `UNKNOWN / REQUIRES VERIFICATION`.
- No `.env` or `.env.test` contents were read.

## B. Current project inventory

| File | Exists? | Purpose | Current state | Required action |
|---|---|---|---|---|
| `config/settings/base.py` | Yes | Shared settings | Environment-backed DB/Darja/Paystack; hard-coded `ALLOWED_HOSTS`; filesystem media/static | Production split review; hosts and proxy contract |
| `config/settings/development.py` | Yes | Local/development settings | Debug and SMTP/console overrides; hard-coded ngrok host | Keep non-production only |
| `config/settings/test.py` | Yes | Test settings | Separate test MySQL variables; dummy provider values; locmem email | Verify isolated test DB and suite |
| `config/settings/production.py` | Yes | Production settings | Debug false, secret/hosts validation, secure cookies and SSL/HSTS env controls | Complete proxy, proxy trust, static and environment validation |
| `config/wsgi.py` | Yes | WSGI entrypoint | Defaults production settings | Suitable for Gunicorn |
| `config/asgi.py` | Yes | ASGI entrypoint | Defaults production settings | No ASGI-only need found; WSGI sufficient unless async features added |
| `manage.py` | Yes | Django CLI | Test command uses test settings; other commands use development | Deployment commands should set production explicitly |
| `requirements.txt` | Yes | Dependencies | Django 5.2.19, Gunicorn, MySQL, WhiteNoise, Pillow, Allauth, dotenv | Verify a clean Railway build and lock reproducibility |
| `runtime.txt` | Yes | Runtime hint | `Python 3.12.3` | Verify Railway/Railpack support; not necessarily required |
| `Procfile` | Yes | Start command | Gunicorn binds `0.0.0.0:$PORT` | Verify `$PORT` expansion and use one authoritative start command |
| `docker-compose.yml` | Yes | Local MySQL | MySQL 8.4, volume and healthcheck | Local/development only |
| `Dockerfile` | No | Container build | Railpack can build; Docker not needed solely for Docker availability | Not required initially |
| `railway.toml` / `railway.json` | No | Railway config | Railpack/Procfile can be used | Only add if UI or Procfile cannot express required commands |
| Nixpacks/Railpack config | No | Build config | No custom config found | Determine via a build test; not required automatically |
| `.env.example` | Yes | Environment template | Core, DB, email, Daraja, Paystack variables | Expand missing variables only if source requires them |
| `.github/workflows/*` | No | CI/CD | No workflow found | Optional now; add later for deployment gates |
| `docs/` | Created for audit | Documentation | Previously absent | Maintain this report |

Deployment-related source should not be interpreted as “configured” merely because a file exists. Railway project provisioning and environment-variable references remain unknown.

## C. Availability matrix

| Component | Available in project? | Available on Railway? | Currently configured? | Missing work | Can provision later? | Required by |
|---|---|---|---|---|---|---|
| Django application service | WSGI/Procfile | Yes | Repository/Procfile, project state unknown | Project service, build/start settings, env | No | Staging |
| Python 3.12 runtime | runtime and requirements | UNKNOWN / REQUIRES VERIFICATION | Runtime hint present | Verify Railpack/build support and actual runtime | No | Staging |
| Gunicorn | Dependency and Procfile | Yes (application dependency) | Start command present | Verify settings module and `$PORT` | No | Staging |
| MySQL 8.4 | docker compose and Django | Yes, template | Local compose only | Provision project database/private references | No | Staging |
| Private networking | Not project-specific | Yes | UNKNOWN | Attach app and DB and reference private variables | No | Staging |
| Public domain/HTTPS | No | Yes | UNKNOWN | Generate or configure domain and callback hostname | No | Staging |
| Environment/secrets | `.env.example` | Yes | UNKNOWN | Populate Railway variables | No | Staging |
| Static assets | Source/static and WhiteNoise | Railway app delivery | Middleware/static paths partially configured | collectstatic and storage policy | No | Staging |
| Uploaded media | Local `MEDIA_ROOT` | Volume/bucket/external | Not production-configured | Choose/persist/serve storage | Demo could use volume; production should not wait indefinitely | Staging demo |
| Railway Volume | No mount in project | Yes | UNKNOWN | Mount and set `MEDIA_ROOT` or externalize | Yes, but for staged MVP only | Demo if chosen |
| Railway Storage Bucket | No Django backend | Yes, private S3-compatible | UNKNOWN | Django S3 backend/public delivery design | Yes | Production (alternative) |
| External R2/S3 | No | External service required | Not configured | Backend credentials/public delivery/CDN | Yes | Production (recommended alternative) |
| Database backups/PITR | Not project-specific | Yes/native options | UNKNOWN | Enable/test backup/restore | No | Production |
| Pre-deploy migrations | No | Yes | Not configured | Choose safe command/one-off/release workflow | No | Staging |
| Health check | No | Yes | UNKNOWN | Add application endpoint/check | No | Staging |
| Logs/metrics | No project config | Yes | UNKNOWN | Verify and choose alerting | No | Staging |
| Rollback | Git/deployment history | Yes; plan/version dependent | UNKNOWN | Document redeploy/rollback procedure | Yes | Production |
| Scheduled jobs/cron | No jobs identified | Yes | UNKNOWN | Reconcile payment may need scheduling | Before automated reconciliation |
| Daraja sandbox | Provider implementation | External | Credentials UNKNOWN | Sandbox env/callback | No for sandbox payment | Staging |
| Daraja live | Provider implementation | External | UNKNOWN | Separate live credentials and approval | Yes | Production |
| Email SMTP | Django settings | External | UNKNOWN | Provision sender/provider | Feature-dependent | Staging acceptance |
| Google OAuth | Allauth provider | External | Credentials/SocialApp UNKNOWN | OAuth app, redirect, SocialApp/sites | Feature-dependent | Staging if in scope |
| Paystack | Provider implementation/settings | External | Not live; test dummy | Decide staging/production enablement | Yes | Production/future |
| Error monitoring | No | External/optional | UNKNOWN | Sentry or equivalent | Yes | Production |

Status labels: `AVAILABLE AND CONFIGURED`, `AVAILABLE BUT NOT CONFIGURED`, `PARTIALLY CONFIGURED`, `NOT AVAILABLE`, `EXTERNAL SERVICE REQUIRED`, `UNKNOWN / REQUIRES VERIFICATION`, and `NOT REQUIRED` are used in the findings and roadmap where appropriate.

## D. Infrastructure provisioning plan

### Must exist before staging

- Django application service and build/start configuration.
- Accessible MySQL 8.4 service and private-network mapping to `MYSQL_*`.
- Railway/public HTTPS domain or other public HTTPS hostname.
- `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, database variables and settings module.
- Static asset build/collection and upload-media persistence/serving decision.
- Health check and log access.
- Daraja sandbox credentials/callback if M-Pesa acceptance is in scope.

### Must exist before production

- Production database backup/restore and tested procedure.
- Production media/object storage and public delivery.
- Final proxy/header/HTTPS settings and `check --deploy`.
- Live Daraja credentials and callback; live environment isolation.
- Email/Google OAuth/SocialApp as applicable.
- Monitoring/error reporting and alert ownership.
- Admin/security hardening and acceptance evidence.

### Can follow launch

- CI/CD workflow.
- Advanced observability.
- Scheduled reconciliation (if not required for initial launch).
- High-availability database (recommended earlier for critical production, but not necessarily first demo).

## E. Environment variable checklist

Source: repository settings and `.env.example`; `.env` and `.env.test` values were not read.

| Variable | Current usage | Staging | Production | Provisioned by | Sensitive |
|---|---|---|---|---|---|
| `DJANGO_SETTINGS_MODULE` | WSGI/ASGI defaults production; can be set to production explicitly | Yes | Yes | Railway | No |
| `DJANGO_SECRET_KEY` | Required in production | Yes | Yes | Railway secret | Yes |
| `DJANGO_ALLOWED_HOSTS` | Production comma-separated list | Yes | Yes | Railway | No |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Production comma-separated origins; production derives HTTPS origins if absent | Recommended explicit | Yes | Railway | No |
| `DJANGO_DEBUG` | Base default and/or production override | False | False | Railway | No |
| `DJANGO_SECURE_SSL_REDIRECT` | Production; default true | Verify | Verify | Railway | No |
| `DJANGO_SECURE_HSTS_SECONDS` | Production; default 3600 | Conservative | Planned | Railway | No |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | Production; default false | False initially | Risk-based | Railway | No |
| `DJANGO_SECURE_HSTS_PRELOAD` | Production; default false | False initially | Risk-based | Railway | No |
| `MYSQL_DATABASE` | Django DB name | Yes | Yes | Railway MySQL reference or alias | No |
| `MYSQL_USER` | Django DB user | Yes | Yes | Railway MySQL reference or alias | Yes |
| `MYSQL_PASSWORD` | Django DB password | Yes | Yes | Railway MySQL reference or alias | Yes |
| `MYSQL_HOST` | Django DB private host | Yes | Yes | Railway MySQL reference or alias | No |
| `MYSQL_PORT` | Django DB port; default 3306 | Yes | Yes | Railway MySQL reference or alias | No |
| `DARAJA_BASE_URL` | Provider API root; sandbox default | Yes for payments | Yes | Staging/live provider config | No |
| `DARAJA_CONSUMER_KEY` | OAuth credentials | Yes for payments | Yes | Daraja/Railway secret | Yes |
| `DARAJA_CONSUMER_SECRET` | OAuth credentials | Yes for payments | Yes | Daraja/Railway secret | Yes |
| `DARAJA_BUSINESS_SHORTCODE` | STK payload | Yes | Yes | Daraja/Railway | No |
| `DARAJA_TILL_NUMBER` | Buy Goods config | Yes | Yes | Daraja/Railway | No |
| `DARAJA_TRANSACTION_TYPE` | STK payload | Yes | Yes | Daraja/config | No |
| `DARAJA_PARTY_B` | STK payload fallback till | Usually | Usually | Daraja/config | No |
| `DARAJA_PASSKEY` | STK password | Yes | Yes | Daraja/Railway secret | Yes |
| `DARAJA_CALLBACK_URL` | Explicit public callback | Yes | Yes | Railway public HTTPS/domain | No |
| `EMAIL_BACKEND` | Django email backend | Feature-dependent | Yes if email | Railway/config | No |
| `EMAIL_HOST` | SMTP host | Feature-dependent | Yes if SMTP | Railway/provider | No |
| `EMAIL_PORT` | SMTP port | Feature-dependent | Yes if SMTP | Railway/provider | No |
| `EMAIL_HOST_USER` | SMTP account | Feature-dependent | Yes if SMTP | Railway/provider | Yes |
| `EMAIL_HOST_PASSWORD` | SMTP password | Feature-dependent | Yes if SMTP | Railway/provider | Yes |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | SMTP transport | Feature-dependent | Yes if SMTP | Railway/config | No |
| `DEFAULT_FROM_EMAIL` | Base sender default | Feature-dependent | Yes | Railway/config | No |
| Google OAuth client variables/app | No direct environment usage found | Feature-dependent | Feature-dependent | Google Console + Allauth/SocialApp DB | Yes |
| `PAYSTACK_PUBLIC_KEY`, `SECRET_KEY`, `BASE_URL` | Paystack provider | Optional/future | Planned | Railway secrets/config | Secret sensitive |
| `SESSION_CART_KEY` | Cart session key; code default `"cart"` | Optional | Optional | Railway/config | No |
| `TEST_DB_*` | Test settings only | CI/test | No | CI test service | Password sensitive |

Railway MySQL exposes names such as `MYSQLHOST`, `MYSQLPORT`, `MYSQLUSER`, `MYSQLPASSWORD`, and `MYSQLDATABASE`, but the project consumes `MYSQL_*`. Aliasing/referencing must be deliberate and verified; do not assume those names are interchangeable.

Unsafe defaults:

- Base `SECRET_KEY` can be `None`, and production raises if absent.
- Daraja and Paystack credentials default empty, but providers should fail closed before live use.
- DARAJA base URL defaults sandbox.
- Production SMTP variables default empty and the sender default contains a Gmail address in `base.py`; verify sender and provider before relying on email.
- Base `ALLOWED_HOSTS` is hard-coded and unsuitable for Railway domain rotation. The base/development ngrok hostname must not be copied into production without intentional review.
- `ACCOUNT_EMAIL_VERIFICATION = "optional"` is explicitly not production-hardened and should be an environment or production policy decision.

Google OAuth credentials in this repository were not found as direct settings/environment variables. Allauth normally requires provider/SocialApp configuration; because deployed database state is unknown, this is `UNKNOWN / REQUIRES VERIFICATION`, not “configured.”

## F. Recommended Railway architecture

```mermaid
flowchart LR
  U[Users/public domain] -->|HTTPS| R[Railway public routing]
  R --> D[Django/Gunicorn application - existing]
  D -->|private MYSQL_*| M[Railway MySQL - proposed]
  D -->|WhiteNoise| S[Static assets - existing app, proposed collectstatic]
  D -->|media backend| MS[Persistent uploaded media - proposed<br/>Railway Volume, private Bucket/proxy, or R2/S3]
  D -->|sandbox/production API + HTTPS callback| MP[M-Pesa Daraja - external existing]
  D -->|SMTP| E[Email provider - external proposed]
  D -. feature .-> G[Google OAuth - external + SocialApp proposed]
```

Static application assets are built into/static from the app and served by WhiteNoise. Uploaded media is separate and must not be inferred from the static diagram. Railway private buckets are private and require presigned URLs or backend proxying; public storefront delivery must be designed, not assumed.

## G. Production-readiness gaps

### Critical blockers

1. **Railway DB and environment mapping**
   - Reference: `config/settings/base.py`; Railway MySQL variables.
   - Current: environment-driven `MYSQL_*`, no Railway project state.
   - Problem: deployment cannot be verified and variable names may differ.
   - Solution: provision MySQL/private networking and explicitly alias Railway variables.
   - Dependencies: application service.
   - Risk: build/deploy failure or unintended DB target.

2. **Uploaded media**
   - Reference: `base.py`, `config/urls.py`, catalogue `ImageField`s.
   - Current: filesystem `MEDIA_ROOT`; media URL pattern only with DEBUG.
   - Problem: ephemeral/non-public production media.
   - Solution: choose volume for constrained demo or S3/R2/private proxy for robust production.
   - Dependencies: media backend and public URL policy.
   - Risk: broken/lost storefront images.

3. **Proxy/HTTPS contract**
   - Reference: `production.py`.
   - Current: secure cookies, redirect and HSTS, but no explicit `SECURE_PROXY_SSL_HEADER`.
   - Problem: redirect/canonical URL behavior behind Railway's proxy may be incorrect; exact header trust must be verified.
   - Solution: verify Railway forwarded-header behavior and configure only the trusted proxy contract.
   - Dependencies: Railway service routing.
   - Risk: redirect loops, incorrect callback URLs, CSRF.

4. **Daraja callback**
   - Reference: `payment_service.py`, Daraja settings/provider.
   - Current: explicit callback or request-derived HTTPS callback.
   - Problem: public route/domain and sandbox credentials must exist.
   - Solution: configure public HTTPS callback, test sandbox, enforce sandbox/live separation.
   - Dependencies: public domain and provider credentials.
   - Risk: live staging transactions or failed callbacks.

### High priority

- Production static storage/WhiteNoise manifest policy is only partial.
- Production pre-deploy migrations and health checks are not repository-configured.
- Database backup/restore and no public DB access have to be verified.
- Google OAuth/SocialApp and email are unknown.
- Paystack and future/live provider controls require environment separation.
- Secret scanning and `.env` access policy should be validated.

### Medium priority

- `ACCOUNT_EMAIL_VERIFICATION = "optional"` should be an explicit launch policy.
- Production logging/error reporting and external API timeout/retry/alert policies need operational owners.
- Upload restrictions and malware/type validation should be reviewed.
- Static and media backup/migration procedures are absent.
- MySQL persistent connection/transaction configuration should be load-tested.

### Low priority

- Remove/avoid duplicate template context processor entries.
- Consolidate development ngrok values.
- Add CI/CD and deployment runbook.
- Add Railway metrics/observability dashboards.

## H. Step-by-step implementation roadmap

The roadmap is a later implementation guide. “Exact files affected” are planning targets; it does not prescribe code that would make assumptions not established by the audit.

### Stage 1 – Application preparation

#### RD-1.1 — Establish settings contract

- **Objective:** Make the production settings contract unambiguous.
- **Exact files affected:** `config/settings/base.py`, `config/settings/production.py`, `.env.example`.
- **What needs to change:** Verify production secret/hosts/origins/proxy requirements, remove/avoid unsafe production defaults, and document no-value placeholders.
- **Why:** Prevent startup failure and proxy/host misconfiguration.
- **Dependencies:** Railway domain and proxy-header verification.
- **Risk:** Redirect/CSRF failures.
- **Verification:** `DJANGO_SETTINGS_MODULE=config.settings.production python manage.py check --deploy`
- **Acceptance:** Production settings load only from controlled variables; no startup or deploy checks are hidden.

#### RD-1.2 — Confirm build/runtime

- **Objective:** Select Railpack or Docker and verify Python/dependency build.
- **Exact files affected:** `requirements.txt`, `runtime.txt`, optionally build config/Dockerfile.
- **What needs to change:** Railway build should be tested; do not add Docker or Railpack config unnecessarily.
- **Why:** Avoid unsupported runtime or missing system packages (MySQL client).
- **Dependencies:** Railway project.
- **Risk:** Build failure.
- **Verification:** successful Railway build log and `gunicorn --check-config config.wsgi:application`.
- **Acceptance:** Reproducible build and correct Python/Django versions.

### Stage 2 – Database provisioning

#### RD-2.1 — Provision MySQL

- **Objective:** Create staging MySQL.
- **Exact files affected:** Railway project variables; no repository file required for provision alone.
- **What needs to change:** Create MySQL 8.4 private service and map `MYSQL*` to `MYSQL_*`.
- **Why:** Django's engine and settings require MySQL variables.
- **Dependencies:** MySQL template/project.
- **Risk:** wrong database or credentials.
- **Verification:** private-network-only connection check and Django database check.
- **Acceptance:** app connects; public DB access disabled unless explicitly required.

#### RD-2.2 — Migration/pre-deploy policy

- **Objective:** Establish a safe migration process.
- **Exact files affected:** Railway pre-deploy/start configuration; optionally operational script docs.
- **What needs to change:** Configure migrations as a pre-deploy/controlled one-off command after DB availability.
- **Why:** Prevent every replica and concurrent deploy from running migrations unsafely.
- **Dependencies:** database.
- **Risk:** migration races/schema drift.
- **Verification:** run in staging and inspect migration plan/status.
- **Acceptance:** schema migrations complete before traffic and can be rolled back operationally.

### Stage 3 – Static-file configuration

#### RD-3.1 — WhiteNoise/static policy

- **Objective:** Serve collected static assets reliably.
- **Exact files affected:** `config/settings/base.py`, `config/settings/production.py`, possibly requirements.
- **What needs to change:** Explicit Django static storage policy appropriate to Django 5.2/WhiteNoise; verify collectstatic under production settings.
- **Why:** Static assets are required for UI/admin.
- **Dependencies:** settings and build.
- **Risk:** missing assets or hash/manifest failures.
- **Verification:** `python manage.py collectstatic --noinput --settings=config.settings.production`, inspect static response and browser console.
- **Acceptance:** CSS/JS and application logos load over HTTPS.

### Stage 4 – Uploaded-media storage

#### RD-4.1 — Choose MVP media

- **Objective:** Select staging persistence.
- **Exact files affected:** settings, media model/storage backend as needed.
- **What needs to change:** For demo, mount/point a volume to `MEDIA_ROOT` only after public serving strategy is implemented. Prefer object storage for externally durable/public media.
- **Why:** Local filesystem is ephemeral/not automatically public in production.
- **Dependencies:** volume/object provider and Django backend.
- **Risk:** broken/lost uploads.
- **Verification:** upload, redeploy, retrieve image, replacement/deletion test.
- **Acceptance:** image survives redeploy and renders publicly via the chosen URL policy.

### Stage 5 – Railway application configuration

#### RD-5.1 — Authoritative build/start/predeploy

- **Objective:** Configure Railway service.
- **Exact files affected:** Railway UI or one manifest/Procfile; avoid redundant build systems.
- **What needs to change:** set build, pre-deploy, and Gunicorn start commands; bind `0.0.0.0:$PORT`; set healthcheck.
- **Why:** Procfile alone may not express pre-deploy behavior.
- **Dependencies:** database/static/media.
- **Risk:** startup failure.
- **Verification:** logs, HTTP `/`, and configured health endpoint.
- **Acceptance:** active deployment survives restart/redeploy.

### Stage 6 – Security and production settings

#### RD-6.1 — HTTPS/proxy/secrets

- **Objective:** Finalize proxy and security settings.
- **Exact files affected:** `config/settings/production.py`, Railway variables.
- **What needs to change:** verify forwarded headers, configure proxy SSL only when trusted, explicit hosts/origins, HSTS staged safely.
- **Why:** secure cookies/redirects depend on Railway proxy behavior.
- **Dependencies:** public domain.
- **Risk:** redirect loops and session/CSRF issues.
- **Verification:** `check --deploy`, HTTPS callbacks and login/csrf smoke tests.
- **Acceptance:** no proxy/redirect loop and secure cookies/callback behavior pass.

### Stage 7 – Daraja staging configuration

#### RD-7.1 — Sandbox environment

- **Objective:** Configure isolated Daraja sandbox.
- **Exact files affected:** Railway variables and Daraja dashboard only; application code/URLs audit only.
- **What needs to change:** set sandbox base URL, credentials, shortcode/till/passkey, public callback.
- **Why:** callback and STK tests require public HTTPS.
- **Dependencies:** public domain and DB.
- **Risk:** accidental live initiation.
- **Verification:** STK sandbox request, callback, query/reconciliation tests.
- **Acceptance:** callback and payment state reconcile; no live credentials/base URL present.

### Stage 8 – Demo deployment

#### RD-8.1 — Deploy and smoke test

- **Objective:** Bring staging online.
- **Exact files affected:** Railway service configuration; no source unless smoke test exposes defects.
- **What needs to change:** provision variables and deploy.
- **Why:** validate end-to-end.
- **Dependencies:** stages 1–7.
- **Risk:** incomplete configuration.
- **Verification:** logs, health, homepage, static, login, database operations.
- **Acceptance:** app active and core smoke test passes.

### Stage 9 – Staging acceptance testing

Run non-production-credential tests and manual flows:

- registration/login/logout and password flows;
- catalogue/category/product/variants;
- product/category images;
- cart and checkout;
- delivery;
- order creation/inventory reservation/deduction;
- Daraja sandbox STK/callback/query/reconciliation;
- email notifications;
- dashboard/admin.

**Verification:** existing test suite (run in isolated test DB/CI), plus staging smoke suite.

**Acceptance:** no high-risk functional regressions and the claimed 266 tests are independently measured.

Test suite caveat: static source scan found 303 test-related `def test_`/test class matches, but this is not an authoritative test count; parametrization/subclasses/imported test classes and duplicate matches can differ. It was not run.

### Stage 10 – Production launch preparation

#### RD-10.1 — Production gates

- **Objective:** Complete launch gates.
- **Exact files affected:** production settings, media, DB, monitoring, provider dashboards, runbooks.
- **What needs to change:** separate DB/env/credentials, backups/restore test, object media/CDN, live Daraja approval, email/OAuth, monitoring.
- **Why:** staging is not production.
- **Dependencies:** completed staging acceptance.
- **Risk:** data loss/payment/customer impact.
- **Verification:** deploy checklist and restore exercise.
- **Acceptance:** named owner signs off every critical/high gap.

### Stage 11 – Production deployment

#### RD-11.1 — Controlled launch

- **Objective:** Deploy and verify.
- **Exact files affected:** Railway production service/variables, DNS/provider callbacks.
- **What needs to change:** deploy a pinned revision, migrate safely, start traffic, monitor.
- **Why:** final cutover.
- **Dependencies:** stage 10.
- **Risk:** downtime/data/payment impact.
- **Verification:** health, logs, metrics, HTTPS, login, catalogue/media, Daraja controlled live test, email.
- **Acceptance:** rollback/redeploy and incident contacts available; no critical alerts.

## I. Testing and release readiness

- Test settings load `.env.test`, but base `load_dotenv` skips `.env` for test settings. Test settings explicitly load `.env.test` and override database/provider values.
- Test database variables are `TEST_DB_NAME`, `TEST_DB_USER`, `TEST_DB_PASSWORD`, `TEST_DB_HOST`, `TEST_DB_PORT`.
- Test settings use dummy Daraja/Paystack values and locmem email.
- External APIs are likely mocked in provider tests, but external integration behavior must be verified in staging.
- No `.env.test` or test DB was provisioned in the audited workspace evidence.
- The suite was not run because it would require a test database and could create/migrate a test database, excluded by the audit rules.
- Migration consistency should be checked with Django's migration plan in an isolated database before deployment.

Recommended pre-deployment validation:

1. `python manage.py check --settings=config.settings.production`
2. `python manage.py check --deploy --settings=config.settings.production`
3. `python manage.py makemigrations --check --dry-run --settings=config.settings.production`
4. `python manage.py migrate --plan --settings=config.settings.production`
5. `python manage.py collectstatic --noinput --settings=config.settings.production`
6. Isolated test database: `python manage.py test`
7. Gunicorn and HTTP/health smoke tests.

Do not use Railway production variables or live payment providers for test runs unless a deliberately controlled staging environment is intended.

## J. Documentation sources

Official sources used:

- Railway MySQL: https://docs.railway.com/databases/mysql
- Railway deployments: https://docs.railway.com/deployments
- Railway deployment reference: https://docs.railway.com/deployments/reference
- Railway volumes: https://docs.railway.com/volumes
- Railway Storage Buckets: https://docs.railway.com/storage-buckets
- Django deployment checklist: https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/
- Django static files: https://docs.djangoproject.com/en/5.2/howto/static-files/
- Django WSGI: https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
- Django ASGI: https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/

Additional exact project/plan state must be verified in the actual Railway project. Official Railway/ Django documentation should be rechecked at deployment time because platform capabilities and variable names can change.
