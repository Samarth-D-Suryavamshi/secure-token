# Demo users

> **Development and testing only.** These accounts and passwords are public. Never run
> `scripts/seed_demo.py` against a production database, and delete these accounts before going live.

Regenerate at any time with `python scripts/seed_demo.py` (or `.\scripts\start.ps1 -Seed`). Re-running
resets each demo account to the password shown here. None of the demo accounts has two-factor sign-in (TOTP)
enabled.

## Secure Token workspace

Sign in at the main app (http://localhost:5173). Project: **aegis flow** (`71c5ea7f-6934-4971-b7db-b941686e99b7`).
The project owner is **the person who created it** (their own account; not listed here, and its password is unchanged). The Demo Owner account joins the project as an ADMIN, because a project has exactly one owner.

| Name | Email | Password | Role |
|---|---|---|---|
| Demo Owner | `owner@demo.securetoken.local` | `Demo-Owner-Pass-2026` | ADMIN |
| Avery Admin | `admin@demo.securetoken.local` | `Demo-Admin-Pass-2026` | ADMIN |
| Morgan Member | `member@demo.securetoken.local` | `Demo-Member-Pass-2026` | MEMBER |
| Riley Member | `member2@demo.securetoken.local` | `Demo-Member2-Pass-2026` | MEMBER |
| Vic Viewer | `viewer@demo.securetoken.local` | `Demo-Viewer-Pass-2026` | VIEWER |

What each role can do: **Owner** - everything, including ownership transfer and insurance; **Admin** -
team, agents, approvals and usage; **Member** - create and work their own tasks; **Viewer** - read-only.

## Insurance provider portal

Sign in at the provider portal (http://localhost:5173/provider). Organization: **Demo Insurance Pool**.

| Name | Email | Password | Role |
|---|---|---|---|
| Pat Pool-Owner | `pool-owner@demo.securetoken.local` | `Demo-PoolOwner-Pass-2026` | PROVIDER_ORG_OWNER |
| Alex Pool-Admin | `pool-admin@demo.securetoken.local` | `Demo-PoolAdmin-Pass-2026` | POOL_ADMIN |
| Casey Claimant | `claimant@demo.securetoken.local` | `Demo-Claimant-Pass-2026` | CLAIMANT |
| Robin Reviewer | `reviewer@demo.securetoken.local` | `Demo-Reviewer-Pass-2026` | CLAIM_REVIEWER |
| Sam Senior-Reviewer | `senior-reviewer@demo.securetoken.local` | `Demo-Senior-Pass-2026` | SENIOR_REVIEWER |
| Parker Policy-Author | `policy-author@demo.securetoken.local` | `Demo-Author-Pass-2026` | POLICY_AUTHOR |
| Quinn Policy-Approver | `policy-approver@demo.securetoken.local` | `Demo-Approver-Pass-2026` | POLICY_APPROVER |
| Ash Auditor | `auditor@demo.securetoken.local` | `Demo-Auditor-Pass-2026` | POOL_AUDITOR |

## Demo data

Two demo projects are owned by **Demo Owner**. Admin, both members and the viewer belong to both, and so do
you (as ADMIN) if you already had an account. Each project has a small git repository you can open in an editor.

| Project | ID | Local repository |
|---|---|---|
| Demo Shop API | `a2160682-0712-4f92-a210-64671eb902a9` | `.st_repositories\demo-shop` |
| Demo Web App | `4e1078df-fddb-4268-a276-ad11c7d00e50` | `.st_repositories\demo-web` |

Each project has seven tasks:

| Task | State | Use it to try |
|---|---|---|
| A question ("How does checkout apply coupons?") | ANSWERED | Chat replies, "Not satisfied" feedback |
| A fix in review (TypeError in `shop/cart.py`) | REVIEW_PENDING, with an open question | Answering questions, approving a spec |
| A change ready to run (SAVE20 coupon) | READY_FOR_EXECUTION | Snapshot approval, planning, the live agent feed |
| A finished change (rename `Cart.add`) | COMPLETED, PASS | Usage by stage, exact token counts |
| A failed build (`/orders` endpoint) | COMPLETED, FAIL (schema) | Filing an insurance claim |
| A failed fix (checkout rounding) | COMPLETED, FAIL (timeout) | Filing an insurance claim |
| A failed change (cart speed-up) | COMPLETED, FAIL (suspected) | Manual review on the provider side |

There are also three "Not satisfied" feedback reports (Governance > Feedback).

### Insurance claims

These were filed through the real flow: signed export, then the claimant files, a reviewer decides and the
ledger settles. Status callbacks then came back to Secure Token.

| Project | Task | Claim | Status | Approved credits | Settled |
|---|---|---|---|---|---|
| Demo Shop API | Build a /orders endpoint with pagination | `4cb6de75` | MANUAL_REVIEW | 0 | 0 |
| Demo Shop API | Fix rounding in checkout totals | `662bba2c` | REJECTED | 0 | 0 |
| Demo Shop API | Speed up the cart total for large carts | `24167b97` | REJECTED | 0 | 0 |
| Demo Web App | Build a checkout page with form validation | `737bae9f` | SETTLED | 45000 | 45000 |
| Demo Web App | Fix currency symbol for EUR prices | `9602c7d3` | SETTLEMENT_PENDING | 24500 | 0 |
| Demo Web App | Lazy-load the cart widget | `c8349e74` | REJECTED | 17600 | 0 |

**Try it:**
- As **Demo Owner** or **Avery Admin**, open Demo Web App > Insurance to see the claims, their status and the
  settled credits. Click a claim to see exactly what was sent and its status history.
- As **Morgan Member**, open the same page: you can follow the claims on your own tasks, but you cannot file one.
- As **Casey Claimant** in the provider portal, see the same claims from the provider side.
- As **Robin Reviewer** or **Sam Senior-Reviewer**, work the review queue.
- As **Alex Pool-Admin**, see the ledger and reserves.
