# Implementation Report — WhatsApp Orders & Google Drive Integration

This report documents the actual implementation made to `oma_and_sons-backend/`
(the existing Django REST Framework backend), integrating the WhatsApp order
recording and Google Drive product-image functionality proposed in
`oma-django-additions/`, while leaving `oma-static/` and
`oma-django-additions/` themselves as reference/proposal material.

All claims below were verified by actually running the relevant commands in
a real Python/Django environment built for this task. No test result is
reported without having been executed.

---

## 1. What was found before any code was written

A full read of every file in both projects (settings, models, serializers,
views, urls, migrations, requirements, vercel.json, and the existing test
files) established:

- The existing backend already has an app named `orders` (`Order`,
  `OrderItem`, `PromoCode`, full checkout/tracking/promo-code flow, 10
  existing passing tests).
- The proposed `oma-django-additions/orders/` also declares
  `name = "orders"` in `apps.py` and its own `migrations/0001_initial.py` —
  an unavoidable collision if installed as-is.
- `orders/urls.py` ends with a catch-all `path('<str:order_number>/', ...)`.
- `ProductVariant.image` is a plain `CharField(max_length=500)`, not a
  Django `ImageField` — `GoogleDriveStorage` (a `django.core.files.storage.
  Storage` subclass) cannot attach to it directly.
- `REST_FRAMEWORK` settings had no `DEFAULT_THROTTLE_RATES` entry for the
  proposed `WhatsAppOrderThrottle` scope.
- The proposed serializer's docstring referenced a model field
  `is_available`; the real field on `ProductVariant` is `available`.
- The static storefront's `js/app.js` posts to `/api/orders/whatsapp/`,
  which — given the catch-all above — needed a different, dedicated path.

## 2. What was implemented

### New Django app: `whatsapp_orders/`

Added directly inside `oma_and_sons-backend/`:

```
whatsapp_orders/
├── __init__.py
├── apps.py                        (name = "whatsapp_orders")
├── models.py                      (WhatsAppOrder, WhatsAppOrderItem)
├── serializers.py                 (validation, ref-collision handling)
├── views.py                       (RecordWhatsAppOrderView, throttle)
├── urls.py
├── admin.py
├── migrations/
│   ├── __init__.py
│   └── 0001_initial.py
└── tests/
    ├── __init__.py
    └── test_views.py              (25 tests)
```

This is a rename-and-adapt of the proposed `oma-django-additions/orders/`,
not a copy. Every file was rewritten to:
- Use `whatsapp_orders` as the app label throughout (models, migration,
  imports, test imports).
- Match this backend's actual coding conventions (tuple-based `choices`
  instead of `TextChoices`, `{'error': '...'}` response shape instead of
  `{'detail': '...'}`, `AllowAny` permission class used explicitly rather
  than only via empty `authentication_classes`).
- Fix the `is_available` → `available` field-name error in the catalogue
  validation note.
- Use `DEFAULT_THROTTLE_RATES['whatsapp_order']` from settings rather than
  a non-standard class-level `rate` attribute.

### New Google Drive storage module: `gdrive_storage/`

Copied from the proposal essentially unchanged (`storage.py` was already
correct and self-contained) into `oma_and_sons-backend/gdrive_storage/`.

### Modified existing files

| File | Change | Why |
|---|---|---|
| `oma_and_sons/settings.py` | Added `whatsapp_orders`, `gdrive_storage` to `INSTALLED_APPS`; added `DEFAULT_THROTTLE_RATES`; added 3 `GDRIVE_*` env-var reads | Register new apps, configure throttle, read Drive credentials safely |
| `oma_and_sons/urls.py` | Added `whatsapp-orders/` and `api/whatsapp-orders/` routes | Mount the new endpoint without touching `orders/urls.py` or its catch-all |
| `requirements.txt` | Added `google-api-python-client`, `google-auth`, `Pillow` | Drive API client + Django `ImageField` dependency (discovered only by actually running `manage.py check`) |
| `products/models.py` | Added `ProductVariant.drive_image` (new, optional `ImageField`); updated `Product.primary_image` to prefer it, falling back to the existing `image` string | Connects Drive storage to the real model without touching the existing field or any existing data |
| `products/serializers.py` | Added `drive_image` field + `get_drive_image()` to `ProductVariantSerializer` | Exposes the new field in the API; every existing field is untouched |
| `products/migrations/0003_productvariant_drive_image.py` | New migration | Adds the new column only — no data migration needed since nothing existing changes |

### Frontend fix

| File | Change | Why |
|---|---|---|
| `oma-static/js/app.js` | `tryRecordOrder()` now posts to `/api/whatsapp-orders/` instead of `/api/orders/whatsapp/` | Matches the actual mounted backend route (chosen specifically to avoid the `orders` catch-all) |
| `oma-static/tests/run_tests.js` | Added a test asserting the corrected endpoint path; updated stale skip-test descriptions to point at the now-executed Django tests | Keep the test suite accurate |

### `oma-static/` and `oma-django-additions/`

No other files in either folder were changed. Both folder structures are
preserved exactly as supplied.

## 3. Conflicts found and how each was resolved

| # | Conflict | Resolution |
|---|---|---|
| 1 | App-name collision: proposed `orders/` vs existing `orders` app | Renamed to `whatsapp_orders` throughout — app label, migration, imports, tests |
| 2 | Migration label collision (`0001_initial` in both) | Resolved automatically by the rename — `whatsapp_orders.0001_initial` has no relation to `orders.0001_initial` |
| 3 | URL catch-all risk (`<str:order_number>/`) | Mounted at a dedicated prefix, `/api/whatsapp-orders/`, never nested under `/api/orders/` |
| 4 | `GoogleDriveStorage` cannot attach to `CharField` | Added a new, optional `ImageField` (`drive_image`) rather than converting the existing field — zero risk to existing data or API shape |
| 5 | Missing `DEFAULT_THROTTLE_RATES` entry | Added `'whatsapp_order': '20/hour'` to `REST_FRAMEWORK` settings |
| 6 | `is_available` vs real field `available` | Corrected in the serializer's catalogue-validation docstring |
| 7 | Response-shape inconsistency (`detail` vs `error`) | Changed to `{'error': ...}` to match every other view in this backend |
| 8 | Missing `Pillow` dependency (only discovered by running `manage.py check`) | Added to `requirements.txt` |
| 9 | Frontend posting to a path the backend doesn't serve | Fixed `js/app.js` to use `/api/whatsapp-orders/` |

## 4. Bugs found and fixed *during actual test execution*

Two genuine defects were caught only because the tests were actually run,
not merely inspected:

**Bug A — `IntegrityErrorRetryTests` didn't exercise the real retry path.**
`WhatsAppOrderSerializer.validate_order_reference()` correctly replaces a
duplicate reference with a fresh one during validation — this is the
correct production behaviour. But it meant the test helper
`_make_validated_data()`, which ran the payload through that same
serializer, received an already-de-duplicated reference, so `_save()` never
actually collided with the database and the retry branch was never
exercised. Verified independently via `manage.py shell` before fixing.
**Fix:** the test helper now forces the original (colliding) reference back
into `validated_data` after serialization, faithfully simulating the real
race condition — two requests passing the pre-check simultaneously, with
the database itself rejecting the second insert.

**Bug B — `GoogleDriveStorageMockedUploadTests` false-failed on `assert_not_called()`.**
The test helper `_mock_drive_service()` configured
`service.permissions().create().execute.return_value = {}` — but calling
`.create()` to set up that return value is itself recorded as a call on the
mock. A later `assert_not_called()` then failed, because the mock had
already been "called" during its own setup, before the code under test
ever ran. **Fix:** added `service.reset_mock()` at the end of the helper so
only calls made by the actual `_save()` logic are counted.

Both fixes are in the test files only — no production code (`views.py`,
`storage.py`) needed any change once these were found; both pieces of
production logic were already correct.

## 5. Test results — actually executed

Environment: Python 3 virtualenv, `Django==6.1`, `djangorestframework==3.18.0`,
`django-cors-headers==4.9.0`, `google-api-python-client`, `google-auth`,
`Pillow`, `psycopg[binary]`, SQLite (no `DATABASE_URL` set).

```bash
cd oma_and_sons-backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export DEBUG=True SECRET_KEY=... ALLOWED_HOSTS=localhost,127.0.0.1,testserver
python manage.py check
python manage.py migrate
python manage.py test --verbosity=1
```

| Step | Result |
|---|---|
| `manage.py check` | **0 issues** (after adding Pillow and the two new apps) |
| `manage.py makemigrations --check --dry-run` | Flags one **pre-existing**, unrelated gap in `orders` (a text-label mismatch between `Order.DELIVERY_METHOD_CHOICES` and its own old migration) — confirmed present in the original, unmodified zip; **not touched**, per the instruction to avoid unrelated changes |
| `manage.py migrate` | **All migrations applied**, including the 2 new ones (`products.0003_productvariant_drive_image`, `whatsapp_orders.0001_initial`) |
| `manage.py test whatsapp_orders` | **25 passed, 0 failed** |
| `manage.py test products.tests_gdrive` | **13 passed, 1 skipped (live-credentials test, by design), 0 failed** |
| `manage.py test` (full suite) | **71 total tests, 70 run, 1 skipped, 0 failed** — includes every pre-existing test in `accounts`, `cart`, `products`, `orders`, `payments` |
| Manual end-to-end via `manage.py shell` | `POST /api/whatsapp-orders/` → `201`, correct JSON body, status `PENDING`; `GET /api/products/` → `200` (unaffected); `GET /api/accounts/profile/` (unauthenticated) → `401` (unaffected) |
| `oma-static/tests/run_tests.js` | **252 passed, 0 failed, 2 skipped** (both explicitly require live Google Drive credentials or a real browser; documented in `tests/MANUAL_TEST_CHECKLIST.md`) |

### Explicitly NOT executed (and why)

- `LiveGoogleDriveIntegrationTest` — requires a real Google Cloud project,
  service account, and Drive folder. Gated behind `GDRIVE_LIVE_TEST=true`;
  never runs under plain `manage.py test`. No such credentials exist in
  this sandbox.
- Real browser popup-blocker behaviour (Chrome/Firefox/Safari) — cannot be
  driven from this sandbox. The frontend code implementing the popup-safe
  `window.open()` pattern is unchanged from the prior delivery and was not
  modified in this task; see `oma-static/tests/MANUAL_TEST_CHECKLIST.md`
  for the manual steps to verify it.
- Actual Vercel deployment — not performed; the code changes were verified
  to pass `manage.py check` and the full test suite locally, which is the
  closest verification available without deploying.

## 6. Files changed / added / removed

### Added
```
oma_and_sons-backend/whatsapp_orders/__init__.py
oma_and_sons-backend/whatsapp_orders/apps.py
oma_and_sons-backend/whatsapp_orders/models.py
oma_and_sons-backend/whatsapp_orders/serializers.py
oma_and_sons-backend/whatsapp_orders/views.py
oma_and_sons-backend/whatsapp_orders/urls.py
oma_and_sons-backend/whatsapp_orders/admin.py
oma_and_sons-backend/whatsapp_orders/migrations/__init__.py
oma_and_sons-backend/whatsapp_orders/migrations/0001_initial.py
oma_and_sons-backend/whatsapp_orders/tests/__init__.py
oma_and_sons-backend/whatsapp_orders/tests/test_views.py
oma_and_sons-backend/gdrive_storage/__init__.py
oma_and_sons-backend/gdrive_storage/storage.py
oma_and_sons-backend/products/migrations/0003_productvariant_drive_image.py
oma_and_sons-backend/products/tests_gdrive.py
```

### Modified
```
oma_and_sons-backend/oma_and_sons/settings.py
oma_and_sons-backend/oma_and_sons/urls.py
oma_and_sons-backend/requirements.txt
oma_and_sons-backend/products/models.py
oma_and_sons-backend/products/serializers.py
oma_and_sons-backend/README.md                  (appended, nothing removed)
oma-static/js/app.js                             (one endpoint path string)
oma-static/tests/run_tests.js                    (one new test, two descriptions corrected)
```

### Removed
```
(nothing)
```

### Untouched (confirmed by diff-equivalent inspection)
```
accounts/*, cart/*, orders/* (existing), payments/*  — entirely unmodified
oma-static/*.html, styles.css, all other js/*.js files
oma-django-additions/*  — left exactly as supplied, for reference
```

## 7. Required environment variables

```
# Already existing in the backend — unchanged
SECRET_KEY
DEBUG
ALLOWED_HOSTS
DATABASE_URL
CORS_ALLOWED_ORIGINS        (must add the GitHub Pages origin — manual step)
PAYSTACK_SECRET_KEY / PAYSTACK_PUBLIC_KEY
FLUTTERWAVE_SECRET_KEY / FLUTTERWAVE_PUBLIC_KEY / FLUTTERWAVE_SECRET_HASH
PAYMENT_CALLBACK_URL

# New — required for Google Drive image storage
GDRIVE_SERVICE_ACCOUNT_JSON   (full JSON key contents; never commit this)
GDRIVE_FOLDER_ID
GDRIVE_PUBLIC_SHARE            (default 'true' if unset)
```

No new environment variable is required for the WhatsApp order endpoint
itself — it has no credentials of its own.

## 8. Manual steps remaining before production deployment

1. Create the Google Cloud project, enable the Drive API, create a service
   account, download its JSON key, create a Drive folder, and share it with
   the service account's email — then set the three `GDRIVE_*` variables in
   the Vercel dashboard.
2. Add the GitHub Pages origin to `CORS_ALLOWED_ORIGINS` in the Vercel
   dashboard (alongside the existing React frontend origin — do not remove
   that one).
3. Deploy, then run `python manage.py migrate` against the production
   database (PostgreSQL) to apply the two new migrations there.
4. Manually upload one real product image through Django Admin with live
   Drive credentials, and confirm the returned URL is reachable and renders
   correctly in `oma-static/product.html`.
5. Manually exercise the full WhatsApp checkout flow (`cart.html` →
   WhatsApp opens → background record call) against the deployed backend,
   in at least one real browser, including the popup-blocked fallback path.
6. Optionally run `LiveGoogleDriveIntegrationTest` once real credentials are
   available, to confirm actual upload/retrieval against the real Drive API
   rather than the mocked tests already executed here.

## 9. Coding conventions followed

Confirmed by reading the existing codebase before writing any new file:

- Tuple-based model `choices` (not `TextChoices`) — matches `Order`,
  `Payment` exactly.
- `{'error': '...'}` response shape for error cases — matches every
  existing view.
- `APIView` subclasses with explicit `permission_classes` — matches
  `CheckoutView`, `TrackOrderView`.
- `logger.warning(...)` / `logger.error(...)` pattern, never printing raw
  exception text back to the client.
- Dual URL mounting (`path/` and `api/path/`) for every new app, matching
  the existing `urls.py` structure exactly.
- `TabularInline` + `list_display`/`list_filter`/`search_fields` in admin
  classes, matching `OrderAdmin`.
- Test method naming (`test_<action>_<condition>`) and `setUp()`-built
  fixtures, matching `orders/tests.py`.
