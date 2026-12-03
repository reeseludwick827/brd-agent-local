# Product Brief — NorthWind Loyalty Rewards Program

**Author:** VP of Customer Experience
**Date:** 2026-11-28
**Target release:** NorthWind Retail Platform, R2027_Q2

## Executive Summary

NorthWind Retail does not currently have a customer loyalty program. Our two
largest competitors (Harbour Goods and Pine & Pebble) both launched tiered
loyalty programs in the past 18 months and we have measurable churn to each of
them in our analytics. The CMO has approved building a tiered loyalty program,
internally called **LoyaltyPlus**, to close this gap. The goal of this brief
is to request a BRD for the first production release.

## Business Goals

1. Grow repeat-purchase rate from the current 31% to 40% within 12 months of launch.
2. Increase enrolled-customer AOV (average order value) by at least 15% versus
   non-enrolled baseline, measured on a rolling 90-day window.
3. Reduce year-over-year customer churn from 22% to 17%, specifically among
   customers with 2+ lifetime orders.
4. Produce a measurable, auditable points liability on the balance sheet that
   Finance can report quarterly.

## In Scope for R2027_Q2

- Tiered membership with four tiers: **Bronze, Silver, Gold, Platinum**.
- Earning rule: 1 point per $1 spent on qualifying purchases, excluding tax,
  shipping, and gift cards.
- Tier qualifying spend thresholds (trailing 12 months):
  - Bronze: enrollment to $249
  - Silver: $250–$749
  - Gold: $750–$1,999
  - Platinum: $2,000+
- Tier multipliers applied at order time:
  - Bronze: 1.0x
  - Silver: 1.25x
  - Gold: 1.5x
  - Platinum: 2.0x
- Redemption at checkout in 500-point increments. Every 500 points equals $5 off
  the order subtotal. Points cannot pay for tax, shipping, or gift cards.
- Points expire after 24 months of account inactivity (no qualifying purchase).
- Birthday bonus: 500 points credited on the customer's birth-month 1st, once per year.
- Referral bonus: referrer and new customer each receive 750 points when the
  new customer places their first qualifying order of $50 or more.
- Customer-facing dashboard showing current balance, tier, points earned this year,
  and a visible countdown to the next tier.
- Transactional emails for: enrollment, tier upgrade, points earned, points about
  to expire (30 and 7 days out), and redemption confirmation.

## Out of Scope for R2027_Q2 (plan for future releases)

- Mobile-app-specific earning multipliers (planned R2027_Q4).
- Partner-brand point earning (e.g., airline, hotel partnerships).
- Gift-card purchase with points.
- B2B / wholesale customer accounts (different contract).

## Primary Actors

- **Enrolled Customer** — can earn, redeem, and view balance.
- **Guest Customer** — cannot earn or redeem; sees enrollment CTA at checkout.
- **Customer Service Representative (CSR)** — can manually adjust a customer's
  points balance with reason-code (e.g., goodwill, dispute resolution).
- **Marketing Manager** — can create limited-time category multipliers
  (e.g., 3x points on Home & Kitchen during November).
- **Finance Controller** — needs a monthly points-liability report with aging.

## Confirmed Dependencies

- Checkout Service (existing, do not rewrite — extend via plugin interface).
- Customer Profile Service (owns email, birthday, consent flags).
- Payment Service (nets final payable after points redemption).
- Email Notification Service (templated transactional sends).
- Data Warehouse (daily snapshot of all points transactions for Finance reporting).

## Hard Constraints

- Points balance must never be negative. Any operation that would result in a
  negative balance must be rejected with a specific error code.
- Earned points on a qualifying order are **pending** for 14 days after order
  delivery (return window). They become **confirmed** on day 15.
- If a customer returns an item, the portion of pending points attributable to
  that item is reversed. If the points are already confirmed and the customer
  has spent them, the balance may go to zero but not negative; the remaining
  reversal is written off and flagged in the Finance report.
- All personal data handling must satisfy GDPR (EU customers), CCPA (California),
  and the new 2026 Canadian consumer privacy amendments.
- Birthday field is optional for the customer; if absent, no birthday bonus and
  no prompts asking them to supply it (consent sensitivity).
- Program enrollment is opt-in. A clear "Leave the program" control must exist
  and must liquidate pending points in favor of the customer (confirm immediately).

## Success Metrics (how we will measure)

- Monthly Active Members (defined: earned or redeemed at least once in last 30 days).
- Enrollment rate on eligible checkouts.
- Redemption rate (redeemed points / earned points, rolling 90 days).
- Tier distribution over time.
- Repeat purchase rate (90-day) for enrolled vs. non-enrolled cohorts.
- Points liability (total confirmed outstanding points × $0.01).

## Known Risks

- **Finance risk:** uncontrolled points liability growth if redemption rate stays
  below plan. Must have a lever to adjust earn multipliers without a code deploy.
- **Fraud risk:** referral abuse — same household / same payment instrument
  creating multiple accounts. Need deduplication rules.
- **UX risk:** confusion between pending and confirmed points during the 14-day
  window. Dashboard must separate them clearly.
- **Operational risk:** CSR manual adjustments without audit trail. Every CSR
  action must be logged with reason-code, agent ID, and before/after balance.

## Notes for the BRD team

Please produce acceptance criteria that explicitly cover:
- The negative-balance invariant.
- The pending-to-confirmed transition at day 15.
- Return-triggered reversals in both pending and confirmed states.
- CSR audit trail.

Treat anything not stated here as an **open question** for clarification.
