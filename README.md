# Oma & Sons Dynamics API

This repository contains the Django REST API for the Oma & Sons storefront. It provides catalog browsing, customer accounts, guest and authenticated carts, checkout, order tracking, promo codes, and Paystack/Flutterwave payment integration.

The API is designed to be consumed by a React storefront. Django also serves the admin site and, during local development, uploaded media and collected static files.

## Contents

- [Technology](#technology)
- [Local setup](#local-setup)
- [Environment variables](#environment-variables)
- [Base URLs and conventions](#base-urls-and-conventions)
- [Authentication](#authentication)
- [Images, media, and static files](#images-media-and-static-files)
- [API reference](#api-reference)
- [Recommended React integration](#recommended-react-integration)
- [Checkout and payment flow](#checkout-and-payment-flow)
- [Errors and frontend behavior](#errors-and-frontend-behavior)
- [Admin workflow](#admin-workflow)
- [Production checklist](#production-checklist)

## Technology

- Python and Django 6.1
- Django REST Framework with token and session authentication
- SQLite for the current local database
- `django-cors-headers` for React development and deployed frontend origins
- Paystack and Flutterwave payment services

## Local setup

From the repository root:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

The API is then available at `http://127.0.0.1:8000` and the admin at `http://127.0.0.1:8000/admin/`.

Optional seed data is available through the management command:

```powershell
python manage.py seed_oma_data
```

Run the built-in checks with:

```powershell
python manage.py check
```

## Environment variables

Create a `.env` file in the repository root. Do not commit real secrets.

```env
SECRET_KEY=replace-with-a-long-random-value
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost

# Required for payment initialization and verification
PAYSTACK_SECRET_KEY=sk_test_...
PAYSTACK_PUBLIC_KEY=pk_test_...
FLUTTERWAVE_SECRET_KEY=FLWSECK_TEST-...
FLUTTERWAVE_PUBLIC_KEY=FLWPUBK_TEST-...
FLUTTERWAVE_SECRET_HASH=replace-with-webhook-secret

# Where a provider sends the customer after checkout
PAYMENT_CALLBACK_URL=http://localhost:5173/checkout/verify

# Required when DEBUG=False. Use the deployed React origin(s), comma-separated.
CORS_ALLOWED_ORIGINS=https://shop.example.com
```

`PAYMENT_CALLBACK_URL` is also accepted per request by the payment initialization endpoint as `callback_url`.

## Base URLs and conventions

Use the `/api/` prefix from React:

```js
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api';
```

Every API route is also exposed without the prefix for backward compatibility. For example, both `/api/products/` and `/products/` work. New frontend code should use the `/api/` form consistently.

The root endpoints return a small service description:

- `GET /` or `GET /api/`
- `GET /admin/` for Django staff administration

JSON requests should send:

```http
Content-Type: application/json
Accept: application/json
```

Prices and totals are returned as decimal values/strings. Treat them as currency amounts and format them as Nigerian naira (`NGN`) in the UI; do not recalculate the final order total on the client.

## Authentication

Registration and login return a DRF token:

```json
{
	"token": "abc123...",
	"user": {
		"id": 1,
		"first_name": "Ada",
		"last_name": "Example",
		"email": "ada@example.com"
	}
}
```

Store the token using the React application's chosen secure strategy and send it on protected requests:

```http
Authorization: Token abc123...
```

Available account endpoints:

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/accounts/register/` | Public | Create an account and return a token |
| `POST` | `/api/accounts/sign-up/` | Public | Alias for registration |
| `POST` | `/api/accounts/login/` | Public | Authenticate with `email` and `password` |
| `POST` | `/api/accounts/logout/` | Required | Delete the current token |
| `GET`, `PATCH`, `PUT` | `/api/accounts/profile/` | Required | Read or update the current profile |
| `GET` | `/api/accounts/wishlist/` | Required | Return saved IDs and saved product records |
| `POST` | `/api/accounts/wishlist/` | Required | Toggle a product using `product_id` or `slug` |

Registration fields are `first_name`, `last_name`, `email`, `phone_number`, and `password` (minimum six characters). The account email is the login identifier.

## Images, media, and static files

### Current product image behavior

Product images are currently represented by the `image` string on `ProductVariant`. The field is a URL or asset path, not a Django `ImageField`. The API does **not** currently expose a multipart upload endpoint.

In the admin, staff enter the image value directly while editing a product variant. Examples:

```text
https://cdn.example.com/products/mixer.webp
/media/products/mixer.webp
```

The product and cart serializers return that same value. Do not assume it is always an absolute URL.

### Resolving image URLs in React

Use absolute URLs unchanged and resolve relative paths against the Django origin:

```js
const API_ORIGIN = import.meta.env.VITE_API_ORIGIN ?? 'http://127.0.0.1:8000';

export function resolveAssetUrl(value) {
	if (!value) return '';
	if (/^https?:\\/\\//i.test(value)) return value;
	return `${API_ORIGIN}${value.startsWith('/') ? value : `/${value}`}`;
}
```

Use it for `product.image`, `variant.image`, cart item `image`, and order item `image`.

### Django media and static paths

The project settings define:

```text
MEDIA_URL=/media/
MEDIA_ROOT=<project>/media/
STATIC_URL=static/
STATICFILES_DIRS=<project>/static/
STATIC_ROOT=<project>/staticfiles/
```

With `DEBUG=True`, Django appends development routes for both media and static files. This means local files can be requested from the React app as:

```text
http://127.0.0.1:8000/media/<path>
http://127.0.0.1:8000/static/<path>
```

`media/` is for user-managed uploads/assets. `static/` is for source static assets used by Django and admin tooling. `staticfiles/` is the deployment output created by `collectstatic`; it is not the source directory.

The React app normally serves its own bundled assets. It should use Django `/static/` only when it intentionally needs a Django/admin static asset. Never import Django admin CSS or JavaScript into the customer storefront as a substitute for React styling.

### If real uploads are required later

The current model must be extended before React can upload images. The backend work should add an `ImageField` (or a dedicated upload model), expose a staff-only multipart endpoint, validate file type and size, store the file under `MEDIA_ROOT`, and return its URL. The React request would then use `FormData` and must not set `Content-Type` manually:

```js
const form = new FormData();
form.append('image', selectedFile);

await fetch(`${API_BASE_URL}/admin/product-images/`, {
	method: 'POST',
	headers: { Authorization: `Token ${token}` },
	body: form,
});
```

That endpoint does not exist in the current codebase, so the snippet is an implementation target, not a currently callable route. For now, upload/manage files through the server or configured object storage, then save the resulting URL/path in the admin's `image` field.

## API reference

### Products

All product endpoints are public.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/products/` | List products |
| `GET` | `/api/products/<slug>/` | Product detail and recommendations; numeric IDs are also accepted |
| `GET` | `/api/products/categories/` | List categories |
| `GET` | `/api/products/trending-deals/` | Up to eight products marked as deals |
| `GET` | `/api/products/new-arrivals/` | New-arrival products |

Product list query parameters include:

- `search` or `q`
- `category` as a category slug, name, or ID
- `min_price` / `minPrice`
- `max_price` / `maxPrice`
- `is_new_arrival` / `new_arrival`
- `is_featured` / `featured`
- `sort=featured`, `low`, `high`, or `newest`

Products include `variants`. Add to cart using a variant ID when the shopper selected a specific variant; a product ID/slug can be used as a fallback to select its first variant.

### Cart

Cart routes are public and support both guests and authenticated customers.

| Method | Endpoint | Body/query | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/cart/` | `X-Cart-Session` for a guest | Get or create the current cart |
| `POST` | `/api/cart/items/` | `variant_id` or `product_id`, `quantity` | Add/increment an item |
| `PATCH` | `/api/cart/items/<id>/` | `quantity`, or `delta` | Set or adjust quantity |
| `DELETE` | `/api/cart/items/<id>/` | Optional product ID | Remove an item |
| `POST` | `/api/cart/clear/` | None | Empty the cart |

For a guest, persist the returned `session_key` and send it on every cart request:

```js
headers: { 'X-Cart-Session': sessionKey }
```

If no header is sent, Django may use its session cookie. An explicit stored `sessionKey` is easier for a separate React origin and avoids losing a guest cart between requests.

Cart responses contain both `items` and the compatibility alias `lines`, plus `total_items` and `subtotal`.

### Orders and checkout

| Method | Endpoint | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/orders/checkout/` | Public | Create an order from `items`, `cartLines`, or the current cart |
| `GET` | `/api/orders/` | Required | List the authenticated user's orders |
| `GET` | `/api/orders/<order_number>/` | Required | View a full owned order |
| `GET`, `POST` | `/api/orders/track/` | Public | Track an order using order number and email |
| `POST` | `/api/orders/validate-promo/` | Public | Validate a promo code against a subtotal |

Example checkout request:

```json
{
	"email": "buyer@example.com",
	"phone": "+2348000000000",
	"firstName": "Ada",
	"lastName": "Example",
	"fulfillment": "ship",
	"deliveryMethod": "standard",
	"address": "1 Example Street",
	"city": "Lagos",
	"state": "Lagos",
	"discountCode": "OMAWHITE",
	"items": [
		{ "variant_id": 3, "quantity": 2 }
	]
}
```

Allowed fulfillment values are `ship` and `pickup`. Delivery methods are `standard`, `express`, and `pickup`. The server calculates subtotal, delivery fee, five percent tax, discounts, and total from database values. The response includes an `order` object and a `payment_reference`.

Guest tracking requires both `order_number` (or `number`) and `email`. It intentionally returns sanitized tracking data without phone number or delivery address. Authenticated order detail is restricted to the owning account.

### Payments

Only the supported providers below should be exposed as checkout options in React:

- `PAYSTACK`
- `FLUTTERWAVE`

| Method | Endpoint | Body | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/payments/initialize/` | `order_number` or `order_id`, optional `email`, `provider`, `callback_url` | Create a provider checkout session |
| `POST` | `/api/payments/verify/` | `reference`, optional `provider`, `transaction_id` | Verify the provider transaction |

Initialization returns `checkout_url`, `payment_reference`, `amount`, `currency` (`NGN`), provider, and order number. Redirect the browser to the returned provider URL. Do not collect or send card details to this Django API.

After the provider redirects to the React callback route, call `/api/payments/verify/` with the payment reference. The backend verifies the transaction with the provider, checks currency and amount, and only then marks the payment successful and order confirmed.

The webhook routes are for payment providers, not React:

- `POST /api/payments/webhooks/paystack/`
- `POST /api/payments/webhooks/flutterwave/`

Configure these URLs in the respective provider dashboards. They require the provider signature/hash and should never be simulated by the browser.

## Recommended React integration

Create one API client so the base URL, JSON headers, token, cart session, and error handling are consistent:

```js
export async function apiFetch(path, options = {}) {
	const token = localStorage.getItem('authToken');
	const sessionKey = localStorage.getItem('cartSessionKey');
	const headers = new Headers(options.headers);

	if (!(options.body instanceof FormData)) {
		headers.set('Content-Type', 'application/json');
	}
	headers.set('Accept', 'application/json');
	if (token) headers.set('Authorization', `Token ${token}`);
	if (sessionKey) headers.set('X-Cart-Session', sessionKey);

	const response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
	const data = await response.json().catch(() => null);
	if (!response.ok) {
		const error = new Error(data?.detail || data?.error || 'Request failed');
		error.status = response.status;
		error.data = data;
		throw error;
	}
	return data;
}
```

Suggested frontend state boundaries:

1. Fetch catalog data from products endpoints and keep the selected `variant.id` with each cart line.
2. Keep the guest `session_key` returned by cart responses and migrate to the authenticated cart after login according to the product decision for cart merging.
3. On checkout, send line items and customer details. Display totals from the server response.
4. Initialize payment, redirect to `checkout_url`, then verify on the callback route.
5. Refresh the order from the verification response before showing the confirmation screen.

Use `401` to clear stale authentication and return the user to login, `403` for permission failures, `404` for missing products/orders, and `400` to show field-level validation or checkout errors.

## Checkout and payment flow

```text
React catalog
		-> cart (guest X-Cart-Session or authenticated token)
		-> POST /api/orders/checkout/
		-> order PENDING + payment_reference
		-> POST /api/payments/initialize/
		-> redirect to Paystack or Flutterwave checkout_url
		-> provider redirects to React callback
		-> POST /api/payments/verify/
		-> confirmed order returned to React
```

The server is authoritative for inventory lookup, prices, taxes, delivery, discounts, payment amount, currency, and order status.

## Errors and frontend behavior

Common status codes:

| Status | Meaning | React behavior |
| --- | --- | --- |
| `200` | Successful read/update/action | Update local state |
| `201` | Resource created | Store returned resource/token |
| `400` | Invalid input or business rule | Show returned `error`, `errors`, or field messages |
| `401` | Missing/invalid authentication | Clear token and require login |
| `404` | Resource not found or unauthorized order | Show not-found state; do not expose details |
| `500` | Server/provider failure | Show retryable payment/server error |

Do not display raw `details` values from payment errors in a customer-facing UI in production. Log them only in a protected observability system.

## Admin workflow

1. Create a superuser with `python manage.py createsuperuser`.
2. Open `/admin/` on the Django origin.
3. Create categories, products, and product variants.
4. Enter a variant image URL or path in the `image` field.
5. Set price, stock, availability, badges, and featured/new-arrival flags.
6. Manage users, promo codes, orders, and payments through their registered admin screens.

The admin is a Django server-rendered application. It is not a React route and should remain on the backend origin. The `static/` source directory and `collectstatic` output support the admin's CSS and JavaScript; they are separate from React's `public/` or bundled assets.

## Production checklist

- Set `DEBUG=False` and a strong `SECRET_KEY`.
- Set `ALLOWED_HOSTS` to the API host.
- Set `CORS_ALLOWED_ORIGINS` to the exact React origin(s); do not use allow-all CORS.
- Serve `/media/` from durable storage or an object-storage/CDN domain.
- Run `python manage.py collectstatic` and serve `STATIC_ROOT` through the web server or CDN.
- Configure HTTPS and secure proxy headers.
- Configure Paystack and Flutterwave webhook URLs and secrets.
- Keep provider secret keys on the backend only; expose public keys only when the chosen provider's browser SDK requires them.
- Replace SQLite with a production database appropriate for the deployment.
- Add a real validated multipart upload endpoint before asking React to upload files directly.
- Test the complete checkout redirect, callback verification, and webhook paths in provider test mode.

## Verification

The repository includes `verify_api.py` for a broader API smoke test against seeded data. Run it from the activated virtual environment after migrations and seed data are available:

```powershell
python verify_api.py
```

---

## WhatsApp orders and Google Drive product images (static storefront additions)

This section documents two additions made to support the separate plain-HTML
storefront (`oma-static/`, hosted on GitHub Pages), alongside the React
storefront this backend was originally built for. Nothing in the sections
above was changed by these additions — the React integration, payments,
accounts, cart, and products apps behave exactly as documented above.

### Why a separate `whatsapp_orders` app

The static storefront's cart lives in the browser (`localStorage`) and its
checkout opens WhatsApp with a pre-filled message instead of using the
existing Paystack/Flutterwave flow. To give the business a server-side
record of these WhatsApp orders, a **new, separate** Django app named
`whatsapp_orders` was added.

It is a separate app — not folded into the existing `orders` app — for two
concrete reasons:

1. **Naming/label collision.** A WhatsApp-order proposal (see
   `oma-django-additions/orders/` in the project root, kept for reference)
   was also named `orders`. Installing it as-is would collide with this
   backend's existing `orders` app (same Python module name, same Django
   app label, same migration numbering `0001_initial`). Renaming it to
   `whatsapp_orders` avoids this entirely.
2. **Routing collision.** The existing `orders/urls.py` ends with a
   catch-all route, `path('<str:order_number>/', OrderDetailView.as_view())`,
   used for customer order lookups like `/api/orders/OS-2611-000123/`.
   Adding a sibling path such as `orders/whatsapp/` under the same prefix
   risks being captured by that catch-all depending on route ordering. A
   dedicated URL prefix — `/api/whatsapp-orders/` — avoids the collision
   with zero ambiguity, with no change to the existing `orders/urls.py`.

The existing `Order`, `OrderItem`, `PromoCode`, and `Payment` models, their
migrations, views, and the Paystack/Flutterwave flow are **completely
unmodified**.

### What `whatsapp_orders` does

`POST /api/whatsapp-orders/` (also at `/whatsapp-orders/` without the `/api`
prefix, matching this backend's existing dual-routing convention) records a
**pending** order. It does not require authentication (the static storefront
supports guest checkout) and does not decrement stock or mark anything as
paid. The business reviews these in Django Admin under "WhatsApp Orders"
and manually updates the `status` field to `PAID` after receiving payment
over WhatsApp.

Request body:
```json
{
  "order_reference": "WA-20261210-ABCD",
  "delivery_method": "standard",
  "total_amount": "17500.00",
  "items": [
    {
      "product_slug": "classic-oxford-shoes",
      "variant_id": 7,
      "name": "Classic Oxford Shoes",
      "variant": "Size 42",
      "price": "7500.00",
      "quantity": 1,
      "line_total": "7500.00"
    }
  ]
}
```

Validation performed server-side:
- Each item's `line_total` must equal `price × quantity` (±₦0.01 tolerance).
- `total_amount` must be within the item sum and item sum + ₦5,000 (the
  maximum delivery fee), catching obvious tampering or frontend bugs.
- `order_reference`, if it collides with an existing one, is silently
  replaced with a freshly generated reference — this models the real race
  condition where two requests might pass a client-side check simultaneously.
- A genuine database uniqueness collision on `order_reference` triggers
  exactly one retry with a new reference. The whole order + its items are
  created inside `transaction.atomic()`, so a failure partway through never
  leaves an order with missing items.
- Any other `IntegrityError` (e.g. a malformed item) is **not** retried —
  it is logged and returns a generic `500` with no internal details exposed.
- The endpoint is rate-limited to 20 requests/hour per IP
  (`REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['whatsapp_order']`).

**Known limitation:** submitted prices are not cross-checked against
`ProductVariant.price`, because `whatsapp_orders` intentionally does not
import the `products` app (keeping the two apps decoupled). If this
validation becomes necessary, `whatsapp_orders/serializers.py` documents
the exact query to add — note the real field name on `ProductVariant` is
`available`, not `is_available`.

### Frontend → backend sequence (important: order matters)

1. Customer clicks "Proceed to Checkout" on `cart.html`.
2. `proceedToWhatsApp()` in `js/app.js` generates the reference client-side
   and calls `window.open()` **synchronously**, inside the click handler,
   with no feature-flag string (neither `noopener` nor `noreferrer` — both
   cause some browsers to return `null` even on a successful open, which
   would make popup-blocked detection unreliable; the opener relationship is
   severed manually instead via `newWin.opener = null`).
3. Only once the tab is confirmed open does the cart get cleared.
4. `tryRecordOrder()` then fires a background `POST` to
   `/api/whatsapp-orders/` — **after** WhatsApp has already opened. This
   backend response is never used to replace the reference already shown to
   the customer in the WhatsApp message.
5. If the popup was blocked, the cart is preserved and a fallback link is
   shown; the backend call only fires if/when the customer clicks that link,
   using `fetch(..., { keepalive: true })` so the request can complete even
   if the browser is about to navigate away.
6. No notice in the storefront ever claims the order was "confirmed" or that
   payment was received — only that WhatsApp opened with the message
   pre-filled, and that the customer should tap Send.

### Google Drive product images

`ProductVariant.image` (the existing `CharField`) is **left completely
untouched** — every existing product record and every existing API field
continues to work exactly as before.

A new, optional field was added: `ProductVariant.drive_image`, an
`ImageField` backed by `gdrive_storage.storage.GoogleDriveStorage`. When an
admin uploads an image through Django Admin into this new field, it is
uploaded to a configured Google Drive folder via a service account, made
public (if `GDRIVE_PUBLIC_SHARE=true`), and the Drive file ID is stored in
the database. `Product.primary_image` now checks `drive_image` first and
falls back to the legacy `image` string field — so products that have not
been re-uploaded keep displaying exactly as before.

`ProductVariantSerializer` now also exposes `drive_image` (the resolved
Drive URL, or `''` if not set) alongside the existing `image` field — no
existing field was renamed or removed.

#### Why Google Drive rather than converting `image` to an `ImageField`

Converting the existing `CharField` in place would require a data migration
for every existing product row and would risk breaking any code that reads
`variant.image` as a plain string. Adding a second, optional field is fully
backward-compatible and lets products be migrated to Drive storage one at a
time, by simply re-uploading through Admin, with no forced cutover.

#### Required environment variables

```
GDRIVE_SERVICE_ACCOUNT_JSON  = <entire contents of the service-account JSON key>
GDRIVE_FOLDER_ID             = <Google Drive folder ID to upload into>
GDRIVE_PUBLIC_SHARE           = true
```

Never commit the service-account JSON key to the repository. Set it as an
environment variable in the Vercel project dashboard (or `.env.local`,
already gitignored, for local development).

#### Google Cloud / Drive setup

1. Create (or reuse) a project at console.cloud.google.com.
2. Enable the **Google Drive API** for that project.
3. Create a **Service Account**, then create and download a JSON key for it.
4. In Google Drive, create a folder for product images.
5. Share that folder with the service account's email address (found in
   the JSON key as `client_email`), with **Editor** permission.
6. Copy the folder's ID from its Drive URL
   (`https://drive.google.com/drive/folders/<FOLDER_ID>`).
7. Set the three environment variables above using that folder ID and the
   full JSON key contents.

#### Vercel / deployment notes

- Vercel's serverless filesystem is ephemeral — `GoogleDriveStorage._save()`
  never writes to local disk; it uploads directly to Drive and stores only
  the returned file ID in the database. This is safe on Vercel.
- `Pillow` is required because Django's `ImageField` uses it for image
  validation; it has been added to `requirements.txt`.
- `google-api-python-client` and `google-auth` have been added to
  `requirements.txt` for the Drive API client.
- If `GDRIVE_SERVICE_ACCOUNT_JSON` is unset, any attempt to save a new
  `drive_image` raises a clear `RuntimeError` naming the missing variable —
  it does not silently fail or save a broken reference. Existing products
  that only use the legacy `image` field are completely unaffected either
  way.

### Testing

Executed in this sandbox using a real Django environment (SQLite) —
**not merely source-code pattern matching**:

```bash
cd oma_and_sons-main
pip install -r requirements.txt
export DEBUG=True SECRET_KEY=... ALLOWED_HOSTS=localhost,127.0.0.1
python manage.py migrate
python manage.py test                         # full regression suite
python manage.py test whatsapp_orders         # new WhatsApp order tests only
python manage.py test products.tests_gdrive   # new Google Drive tests only
```

Results obtained when this integration was built (see the implementation
report for the full breakdown): **71 tests total, 70 executed, 1 skipped
(requires live Google Drive credentials), 0 failed.** This includes every
pre-existing test in `accounts`, `cart`, `products`, `orders`, and
`payments` — confirming nothing already working was broken.

A second test, `LiveGoogleDriveIntegrationTest`, performs a genuine
end-to-end upload against a real Drive folder. It is gated behind
`GDRIVE_LIVE_TEST=true` plus real credentials and is **never** run by the
plain `python manage.py test` command:

```bash
export GDRIVE_LIVE_TEST=true
export GDRIVE_SERVICE_ACCOUNT_JSON="$(cat path/to/service-account-key.json)"
export GDRIVE_FOLDER_ID=<your-real-folder-id>
python manage.py test products.tests_gdrive.LiveGoogleDriveIntegrationTest
```

This was **not executed** as part of this delivery — no real Google Cloud
project or credentials were available in the sandbox.

### Remaining manual steps before this goes live

1. Create the Google Cloud project, service account, and Drive folder as
   described above, and set the three `GDRIVE_*` environment variables in
   the Vercel dashboard.
2. Add the GitHub Pages domain (e.g.
   `https://digital-poppa-enterprises.github.io`) to the
   `CORS_ALLOWED_ORIGINS` environment variable, alongside the existing React
   frontend's origin.
3. Deploy, then run `python manage.py migrate` in the Vercel/production
   environment to apply `whatsapp_orders.0001_initial` and
   `products.0003_productvariant_drive_image`.
4. Manually verify one real product-image upload through Django Admin
   using real Drive credentials, and confirm the resulting URL renders in
   the static storefront.
5. Manually test the full WhatsApp checkout flow from `oma-static/cart.html`
   against the deployed backend, including the popup-blocked fallback path.
