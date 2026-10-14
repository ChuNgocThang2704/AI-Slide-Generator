# Billing: Automatic Renewal, Invoice and Receipt

## Purpose

This document describes the additive billing module for `subscription-service`.
The module provides the foundations for automatic subscription renewal, invoice
issuance and payment receipts without changing the existing subscription flow.

The implementation is intentionally split into four commits. Every commit keeps
the existing controllers, services, entities and repositories intact so the new
module can be removed independently if required.

## Four-commit delivery plan

### Commit 1 — Billing domain foundation

Status: implemented.

Adds:

- `AutoRenewalAgreement` to store renewal consent, provider token reference,
  retry state and the next renewal time.
- `BillingInvoice` as an immutable price snapshot for a billing period.
- `BillingReceipt` as retained proof of a successful payment.
- Explicit enum states instead of numeric billing states.
- Domain transition methods and unit tests.

This commit does not expose endpoints, start a scheduler or call a payment
provider. Hibernate can discover the entities, but no billing record is created
until the services from later commits are invoked.

### Commit 2 — Persistence and document services

Status: implemented.

- Add repositories for agreements, invoices and receipts.
- Add collision-safe invoice and receipt number generation.
- Add invoice issue, payment recording and receipt issue services.
- Add idempotent lookup by provider transaction ID and order code.
- Add DTOs for invoice and receipt responses.

The document service owns financial-document state transitions. Repeating an
invoice command with the same order code returns the original invoice when the
business identity matches. Repeating a payment command with the same provider
transaction returns the original receipt. Reusing either identifier for a
different invoice is rejected as a billing conflict.

### Commit 3 — Automatic-renewal engine

Status: implemented.

- Add a payment-provider gateway dedicated to off-session renewal.
- Add due-agreement polling with row locking.
- Add retry policy and terminal failure handling.
- Extend subscription expiry only after confirmed payment.
- Generate a paid invoice and receipt in the same business operation.
- Add a scheduler configuration isolated inside the billing module.

The scheduler is disabled by default. Enable it only after Stripe customer and
payment-method references have been collected and validated:

```text
BILLING_AUTO_RENEWAL_ENABLED=true
```

The corresponding Spring property is `billing.auto-renewal.enabled`. Stripe is
the first off-session provider. PayOS remains unsupported for automatic debit
because its current checkout flow requires user interaction.

### Commit 4 — API, observability and completion tests

Status: implemented.

- Add authenticated user APIs to enable, pause and cancel auto-renewal.
- Add invoice and receipt listing/detail APIs.
- Add internal callback reconciliation endpoint.
- Add admin search and retry endpoints.
- Add structured billing logs, metrics and integration tests.
- Complete this document with API examples and operational instructions.

## Billing API

All user endpoints require the existing JWT authentication:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/billing/auto-renewal` | Read the current renewal agreement |
| `POST` | `/billing/auto-renewal` | Enable or replace renewal payment references |
| `POST` | `/billing/auto-renewal/pause` | Pause automatic renewal |
| `DELETE` | `/billing/auto-renewal` | Cancel automatic renewal |
| `GET` | `/billing/invoices` | List the current user's invoices |
| `GET` | `/billing/invoices/{id}` | Read one owned invoice |
| `GET` | `/billing/receipts` | List the current user's receipts |
| `GET` | `/billing/receipts/{id}` | Read one owned receipt |

Example enable request:

```json
{
  "paymentProvider": "STRIPE",
  "providerCustomerReference": "cus_provider_reference",
  "paymentMethodReference": "pm_provider_reference",
  "maxRetryCount": 3
}
```

Payment references must come from Stripe's tokenized setup flow. Raw card
numbers and CVV values must never pass through this API.

Admin endpoints require `ROLE_ADMIN`:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/billing/admin/auto-renewals` | Paginated agreement inspection |
| `POST` | `/billing/admin/auto-renewals/{id}/retry` | Retry an agreement immediately |
| `GET` | `/billing/admin/users/{userId}/invoices` | Inspect a user's invoices |
| `GET` | `/billing/admin/users/{userId}/receipts` | Inspect a user's receipts |

The reconciliation endpoint is intentionally outside the legacy public
`/internal/**` matcher and requires `ROLE_SERVICE` or `ROLE_ADMIN`:

```text
POST /billing/internal/payments/reconcile
```

## Runtime configuration

```env
BILLING_AUTO_RENEWAL_ENABLED=true
BILLING_AUTO_RENEWAL_BATCH_SIZE=25
BILLING_AUTO_RENEWAL_POLL_DELAY_MS=60000
STRIPE_SECRET_KEY=sk_live_or_test_key
```

Keep automatic renewal disabled until existing users have valid Stripe customer
and payment-method references. Enabling the scheduler does not create agreements
automatically; users must explicitly opt in through the billing API.

## Metrics

When the Actuator metrics endpoint is enabled, the module records:

- `billing.renewal.claimed`
- `billing.renewal.succeeded{provider=...}`
- `billing.renewal.failed{provider=...,reason=...}`

Logs use the `[billing-renewal]` prefix and never include payment method tokens
or Stripe secret keys.

## Deployment checklist

1. Back up the subscription database.
2. Deploy with automatic renewal disabled.
3. Confirm Hibernate created the three billing tables and their constraints.
4. Exercise invoice and receipt reads with an authenticated test account.
5. Configure a Stripe test customer and reusable payment method.
6. Enable the scheduler in a non-production environment.
7. Verify one renewal, its invoice, receipt and subscription expiry.
8. Enable production scheduling only after reconciliation succeeds.

## Domain model

### Auto-renewal agreement

One agreement belongs to exactly one subscription. Its
`paymentMethodReference` is an opaque token supplied by the payment provider.
Raw card data, CVV values, bank credentials and provider secrets must never be
stored in the subscription database.

Supported states:

| State | Meaning |
|---|---|
| `ACTIVE` | Eligible for processing at `nextRenewalAt` |
| `PAUSED` | Temporarily disabled by the user or administrator |
| `RETRY_SCHEDULED` | Previous attempt failed and another attempt is planned |
| `EXHAUSTED` | Retry limit reached; manual action is required |
| `CANCELLED` | Permanently disabled for the current subscription |

The entity uses optimistic locking so two workers cannot safely overwrite each
other's renewal result. Commit 3 will also add database-level claiming of due
rows before provider calls are made.

### Invoice

An invoice snapshots package identity, price components, currency and billing
period. A later package-price change therefore does not rewrite financial
history.

The calculated amount follows:

```text
total = subtotal - discount + tax
```

Negative totals are rejected. A draft invoice can be issued, an open invoice
can be paid, and an unpaid invoice can be voided or marked uncollectible. A paid
invoice cannot be voided; refunds will be represented by a separate adjustment
in a future extension.

### Receipt

A receipt is produced only after confirmed payment. It has a one-to-one
relationship with an invoice at the database constraint level. Receipt rows are
never deleted as part of ordinary billing operations. If correction is needed,
the receipt is marked `VOID` with a timestamp and reason.

## Data integrity rules

- One active persistence row per subscription agreement.
- Invoice numbers and receipt numbers are globally unique.
- An order code can belong to at most one invoice.
- One receipt can be issued for one invoice.
- Money uses `BigDecimal` with database precision `19,2`.
- Currency is saved on each financial document.
- Financial provider references are saved for reconciliation.
- Optimistic versions prevent silent concurrent overwrites.
- Financial records use UTC `Instant` timestamps.

## Security rules

- Store only tokenized payment-method references.
- Never log payment tokens or complete provider payloads containing secrets.
- Verify provider signatures before marking an invoice paid.
- Require an idempotency key for renewal and payment callbacks.
- Protect all billing internal endpoints with service authentication.
- Limit invoice and receipt access to their owner or an administrator.

## Current limitations after Commit 1

- No renewal is executed yet.
- No invoice or receipt API exists yet.
- No payment method is collected by this module.
- No scheduled job is enabled.
- No migration tool is introduced; the project currently relies on Hibernate
  schema update behavior.
- Existing purchase and callback code remains unchanged and does not yet create
  the new billing records.

These limitations are intentional and will be addressed in Commits 2–4.

## Test scope in Commit 1

The new unit tests verify:

- Retry scheduling and retry exhaustion.
- Resetting retry state after a successful renewal.
- Invoice total calculation.
- Valid invoice state transitions.
- Rejection of a negative invoice total.
- Receipt voiding while retaining the audit record.

The tests are isolated domain tests and do not require PostgreSQL, Redis,
RabbitMQ, payment credentials or any running service.

## Removal boundary

Until later commits deliberately connect the module, Commit 1 can be removed by
deleting only these paths:

```text
src/main/java/com/backend/subscriptionservice/billing/domain/
src/test/java/com/backend/subscriptionservice/billing/domain/
docs/BILLING_AUTO_RENEWAL_INVOICE_RECEIPT.md
```

No existing source file needs to be reverted to remove this foundation.
