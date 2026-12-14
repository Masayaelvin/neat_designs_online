# Neat Designs Staff Dashboard — Implementation Report

## What was built

A new Django app, `apps.dashboard`, that re-implements the Neat Designs admin UI as Django templates and wires it to the existing backend services. The dashboard is read-only for most views; writes are delegated to the existing catalogue and fulfilment services so no backend business logic was changed.

### Pages delivered

| URL | Template | Purpose |
|-----|----------|---------|
| `/dashboard/` | `overview.html` | KPI cards, revenue area chart, category donut, recent orders, activity feed |
| `/dashboard/orders/` | `orders.html` | Order list with tabs, search, sort, pagination, kanban board |
| `/dashboard/orders/<uuid>/` | `order_detail.html` | Order line items, customer/delivery details, payments |
| `/dashboard/orders/<uuid>/advance/` | POST only | Calls `transition_order_status` (paid → processing → dispatched → delivered) |
| `/dashboard/customers/` | `customers.html` | Customer grid with segments and lifetime value |
| `/dashboard/analytics/` | `analytics.html` | Combo chart, source donut, top products, regional breakdown, funnel |
| `/dashboard/marketing/` | `marketing.html` | Placeholder page for campaigns & email performance |
| `/dashboard/reviews/` | `reviews.html` | Placeholder page for product reviews |
| `/dashboard/products/` | `products/list.html` | Inventory list with stock state, filters, add-product link |
| `/dashboard/products/new/` | `products/create.html` | Step 1 of the product wizard — name, brand, price, description, status |
| `/dashboard/products/<uuid>/edit/details/` | `products/create.html` | Re-edit product details |
| `/dashboard/products/<uuid>/edit/categories/` | `products/categories.html` | Assign categories (nested tree, active-only) |
| `/dashboard/products/<uuid>/edit/images/` | `products/images.html` | Upload up to 5 images, set primary, delete |
| `/dashboard/products/<uuid>/edit/options/` | `products/options.html` | Create options/values, generate variants, finish & publish |
| `/dashboard/products/<uuid>/` | `products/detail.html` | Product read-only detail with variants |
| `/dashboard/products/<uuid>/activate/` | POST only | Publishes a product via `activate_product()` |
| `/dashboard/products/<uuid>/delete/` | POST only | Soft-deletes a product via `delete_product()` |
| `/dashboard/products/<uuid>/images/<uuid>/primary/` | POST only | Sets a primary image |
| `/dashboard/products/<uuid>/images/<uuid>/delete/` | POST only | Deletes an image |

### Product creation wizard

The wizard follows the backend's required order of operations:

1. **Details** — create `Product` (name, slug auto-generated, brand, description, base price, status, featured).
2. **Categories** — assign active categories via `assign_product_categories()`; enforces same root, no parent+child pairs.
3. **Images** — upload ≤5 images via `create_product_image()`; generates WebP display/thumbnail derivatives.
4. **Options & stock** — create `ProductOption` + `ProductOptionValue`s, add extra values to an existing option ("New option value" panel), then generate `ProductVariant`s (one permitted value per assigned option) via `create_product_variant()`. Each variant row carries its own **Image** slot (create/replace/remove), stored through `create_product_image()` / `update_product_image()` / `delete_product_image()` with `variant=` set.
5. **Finish** — activate the product via `activate_product()` (requires ≥1 image).

## Files added

### New Django app

```
apps/dashboard/
├── __init__.py
├── apps.py                 # DashboardConfig
├── forms.py                # ProductDetailsForm, OptionValueChoiceForm, NewOptionForm, NewOptionValueForm, VariantRowForm
├── permissions.py          # @staff_required decorator
├── queries.py              # Aggregations and filtered querysets
├── services.py             # Formatters, KPIs, chart data helpers
├── urls.py                 # dashboard URLconf
├── views.py                # All dashboard views + wizard logic
└── templatetags/
    ├── __init__.py
    └── dash.py             # safe_json, money_filter, abs_value, pct_width
```

### Templates

```
templates/dashboard/
├── base.html
├── overview.html
├── orders.html
├── order_detail.html
├── customers.html
├── analytics.html
├── marketing.html
├── reviews.html
└── products/
    ├── list.html
    ├── detail.html
    ├── create.html
    ├── categories.html
    ├── images.html
    ├── options.html
    └── _wizard.html
```

### Includes

```
templates/dashboard/includes/
├── icon.html
├── messages.html
└── modal.html
```

### Static assets

```
static/css/
├── core.css                # Neat Designs design tokens + base components (copied from reference)
├── dashboard.css           # Layout, sidebar, topbar, view blocks (copied from reference)
└── admin_dash.css          # New wizard, forms, image grid, matrices, detail grids, toasts, modals

static/js/
├── charts.js               # SVG area/donut/funnel/spark helpers (extracted from reference)
└── dashboard.js            # Shell behaviour + chart bootstrapping + wizard interactivity

static/img/
├── brand/logo-mark.png
├── brand/logo-mark.webp
├── favicon.png
└── products/*.jpg          # Reference product imagery
```

## Backend adjustments

Only two minimal changes were made to the existing project:

1. **`config/settings/base.py`** — registered the new app:
   ```python
   INSTALLED_APPS = [
       ...
       'apps.notifications.apps.NotificationsConfig',
       # Staff dashboard (templates + read-only aggregations over the apps above).
       'apps.dashboard.apps.DashboardConfig',
       'phonenumber_field',
       ...
   ]
   ```

2. **`config/urls.py`** — mounted the dashboard before the catch-all storefront include:
   ```python
   urlpatterns = [
       # Staff dashboard. Declared before the storefront include so
       # /dashboard/ is never swallowed by the catch-all storefront routes.
       path("dashboard/", include("apps.dashboard.urls")),
       path("checkout/", include("apps.orders.urls")),
       path("", include("apps.storefront.urls")),
       ...
   ]
   ```

No models, services, or existing views were modified.

### Options-step additions (follow-up)

Three things were added to the Options & stock step; all writes still go through the existing catalogue services:

- **Variant image slot** — the variants matrix has an **Image** column. Each row accepts a JPEG/PNG/WebP (≤2 MB) at creation (`image_<combo_key>` in the same multipart submit) or later via `variant_image` / `variant_image_remove`. Images are stored with `variant=` set through `create_product_image()` → `update_product_image()` → `delete_product_image()`. The product detail page shows a thumbnail per variant.
  - New routes: `products/<product_id>/variants/<variant_id>/image/` (`dashboard:variant_image`) and `.../image/remove/` (`dashboard:variant_image_remove`).
- **New option value panel** — sits directly under "New option". Pick any existing `ProductOption`, enter comma-separated values (e.g. Red), and they're added to that option's value list (duplicates and already-present values are skipped). The form uses `NewOptionValueForm` and the `create_option_value` action.
- **"Select" label** — each option card's header now shows an uppercase **Select** hint beside the option checkbox.

Note: `create_product_image()` caps a product at 5 images *in total* (product + variant images), so variant uploads report that limit clearly if reached.

## What remains unwired

These UI elements are rendered in place but have no backend model/action yet:

- **Marketing** — campaigns list, "New campaign" button, email performance bars.
- **Reviews** — reviews table, star ratings, "Reply" action.
- **Orders** — "Export CSV" button, "Cancel" button on order rows, direct status changes outside the sanctioned paid→processing→dispatched→delivered flow.
- **Notifications bell** — currently links to `/dashboard/orders/?status=attention`; no notifications model or unread count.
- **Analytics** — source/channel donut and funnel use aggregated order data where possible, but true channel attribution is not stored.

## How to run and test

### 1. Install dependencies

```bash
cd neat_designs_online
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements/base.txt
```

### 2. Configure the environment

Copy or create the `.env` file with your MySQL credentials, then ensure `DJANGO_SETTINGS_MODULE=config.settings.development`.

### 3. Run checks

```bash
.venv\Scripts\python.exe manage.py check
```

Expected output: `System check identified no issues (0 silenced).`

### 4. Run migrations and create a staff user

```bash
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py createsuperuser
```

### 5. Start the dev server

```bash
.venv\Scripts\python.exe manage.py runserver
```

### 6. Access the dashboard

Open `http://127.0.0.1:8000/dashboard/` and sign in with the staff/superuser account. Non-staff users will receive a 403.

### 7. Test the product creation flow

1. From `/dashboard/products/` click **Add product**.
2. Fill in details → **Create & continue**.
3. Select categories → **Save & continue**.
4. Upload one or more images → **Save & continue**.
5. Create an option (e.g. "Size" with values "S, M, L"), generate variants, enter SKUs/stock/prices → **Save & continue**.
6. Choose status and whether to feature → **Finish & publish**.

The product should become active and visible in the inventory list.

### 8. Test order fulfilment

1. Create or locate an order with status `paid`.
2. On `/dashboard/orders/` or `/dashboard/orders/<uuid>/`, click **Advance**.
3. Confirm the modal. The status should move to `processing` (then `dispatched`, then `delivered`) through repeated clicks.

## Verification summary

During development the project passed `manage.py check` with no issues and a 33-check smoke test was run end to end against a temporary SQLite configuration. The smoke test verified:

- All 8 dashboard pages load (200).
- Staff-only access enforced (403 for non-staff).
- Product creation wizard completes successfully.
- Categories, images, options, variants, and activation are persisted.
- WebP display and thumbnail derivatives are generated.
- Order detail loads and the `advance` action transitions status correctly.
- Overview and analytics render with seeded data.

Temporary verification files (`config/settings/verify.py`, `verify_dashboard.py`, and related SQLite/media artifacts) have been removed from the project.

## Notes

- The dashboard uses the existing `User` model's `is_staff` flag for access (`@staff_required`).
- Currency formatting defaults to `KSh` because the backend default is `KES`; the templates are currency-agnostic.
- `MEDIA_URL` is not in template context, so media paths are rendered as `/media/…` literals (valid for `DEBUG=True` with the default media serving route).
- The storefront is intentionally untouched and should not be served at `/dashboard/` because the dashboard URLs are registered first.
