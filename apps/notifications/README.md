# Notifications

## Architecture

Transactional notifications use Django's `django.core.mail` abstraction through
`apps.notifications.services.email_service.send_email`. Central notification
functions catch delivery exceptions and log the relevant order or account
context. They never re-raise email delivery errors.

All notification templates, including Allauth verification, password-reset,
password-change, and email-change overrides, are stored under
`apps/notifications/templates/`.

Active notifications:

- Order received
- Order cancelled, where a cancellation workflow exists
- Order expired
- Processing, dispatched, and delivered fulfilment transitions
- Welcome email after Allauth registration
- Allauth email verification
- Allauth password reset
- Allauth password-changed notification
- Allauth email-changed notification, when the Allauth email-change flow is used

There is currently no order-cancellation workflow in the application, so no
cancellation status transition invokes this email.

## Post-commit delivery

Order, fulfilment, and expiration callbacks are registered with
`transaction.on_commit()`. Nested transactions therefore deliver only after
the outermost transaction commits. Invalid transitions, skipped expirations,
and rolled-back transactions do not schedule emails.

## Configuration

Development preserves the console email backend. Set `EMAIL_BACKEND` to another
Django backend if needed.

Production defaults to SMTP and supports:

- `EMAIL_HOST`
- `EMAIL_PORT`
- `EMAIL_HOST_USER`
- `EMAIL_HOST_PASSWORD`
- `EMAIL_USE_TLS`
- `EMAIL_USE_SSL`
- `DEFAULT_FROM_EMAIL`

Do not store credentials in source control.

## Payment notifications

Payment-successful, failed, under-review, and refunded templates and callable
functions exist, but `PAYMENT_NOTIFICATIONS_ENABLED` remains `False`. They are
deliberately disconnected from Paystack verification, callbacks, and webhooks.

## Adding a notification

Add plain-text and, for branded templates, HTML templates under
`apps/notifications/templates/emails/`. Add a service function that uses
`send_email`, expose it through `notification_service.py`, and register it with
`transaction.on_commit()` from the successful business workflow.

## Testing

Run notification tests with:

`python manage.py test apps.notifications`

Tests use Django's locmem email backend and `django.core.mail.mail.outbox`.
