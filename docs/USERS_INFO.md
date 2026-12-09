# Demo users

> **Development and testing only.** These accounts and passwords are public. Never run
> `scripts/seed_demo.py` against a production database, and delete these accounts before going live.

Regenerate at any time with `python scripts/seed_demo.py` (or `.\scripts\start.ps1 -Seed`). Re-running
resets each demo account to the password shown here and adds nothing twice. None of the demo accounts has
two-factor sign-in (TOTP) enabled. Credentials from `.env` (API keys, SMTP) are never written here.

## Secure Token workspace

Sign in at the main app (http://localhost:5173). Your own account (**sam**) is the **organization owner**: the OWNER of every demo project and the only account that can create projects. Everything below is visible when you sign in as yourself; its password is never changed. Each project also has three admins, who see and manage only the projects they are assigned to.

Every demo project has exactly **one owner** (sam, the organization owner) and **three admins**; the
other people are reviewers, members and viewers, and most of them belong to more than one project with different
roles. People see only the projects they belong to. Use the project switcher in the sidebar to move between them.

| Name | Email | Password | Roles in the demo projects |
|---|---|---|---|
| Demo Owner | `owner@demo.securetoken.local` | `Demo-Owner-Pass-2026` | Admin in Demo Shop API; Admin in Demo Web App; Admin in Demo Payments Service; Admin in Demo Mobile Backend; Admin in Demo Data Pipeline |
| Avery Admin | `admin@demo.securetoken.local` | `Demo-Admin-Pass-2026` | Admin in Demo Shop API; Admin in Demo Web App; Admin in Demo Payments Service; Admin in Demo Mobile Backend; Admin in Demo Data Pipeline |
| Blake Admin | `admin2@demo.securetoken.local` | `Demo-Admin2-Pass-2026` | Admin in Demo Shop API; Admin in Demo Data Pipeline |
| Cameron Admin | `admin3@demo.securetoken.local` | `Demo-Admin3-Pass-2026` | Admin in Demo Web App |
| Dana Admin | `admin4@demo.securetoken.local` | `Demo-Admin4-Pass-2026` | Admin in Demo Payments Service |
| Ellis Admin | `admin5@demo.securetoken.local` | `Demo-Admin5-Pass-2026` | Admin in Demo Mobile Backend |
| Robin Reviewer | `reviewer@demo.securetoken.local` | `Demo-Reviewer-Pass-2026` | Reviewer in Demo Shop API; Reviewer in Demo Web App; Reviewer in Demo Payments Service; Reviewer in Demo Mobile Backend; Reviewer in Demo Data Pipeline |
| Sasha Reviewer | `reviewer2@demo.securetoken.local` | `Demo-Reviewer2-Pass-2026` | Reviewer in Demo Shop API; Reviewer in Demo Data Pipeline |
| Taylor Reviewer | `reviewer3@demo.securetoken.local` | `Demo-Reviewer3-Pass-2026` | Reviewer in Demo Web App |
| Uma Reviewer | `reviewer4@demo.securetoken.local` | `Demo-Reviewer4-Pass-2026` | Reviewer in Demo Payments Service |
| Val Reviewer | `reviewer5@demo.securetoken.local` | `Demo-Reviewer5-Pass-2026` | Reviewer in Demo Mobile Backend |
| Morgan Member | `member@demo.securetoken.local` | `Demo-Member-Pass-2026` | Member in Demo Shop API; Member in Demo Web App; Member in Demo Payments Service; Member in Demo Mobile Backend; Member in Demo Data Pipeline |
| Riley Member | `member2@demo.securetoken.local` | `Demo-Member2-Pass-2026` | Member in Demo Shop API; Member in Demo Web App; Member in Demo Payments Service; Member in Demo Mobile Backend; Member in Demo Data Pipeline |
| Jordan Member | `member3@demo.securetoken.local` | `Demo-Member3-Pass-2026` | Member in Demo Shop API; Member in Demo Mobile Backend |
| Kai Member | `member4@demo.securetoken.local` | `Demo-Member4-Pass-2026` | Member in Demo Shop API; Member in Demo Mobile Backend |
| Lee Member | `member5@demo.securetoken.local` | `Demo-Member5-Pass-2026` | Member in Demo Web App; Member in Demo Data Pipeline |
| Noa Member | `member6@demo.securetoken.local` | `Demo-Member6-Pass-2026` | Member in Demo Web App; Member in Demo Data Pipeline |
| Oakley Member | `member7@demo.securetoken.local` | `Demo-Member7-Pass-2026` | Member in Demo Payments Service |
| Peyton Member | `member8@demo.securetoken.local` | `Demo-Member8-Pass-2026` | Member in Demo Payments Service |
| Vic Viewer | `viewer@demo.securetoken.local` | `Demo-Viewer-Pass-2026` | Viewer in Demo Shop API; Viewer in Demo Web App; Viewer in Demo Payments Service; Viewer in Demo Mobile Backend; Viewer in Demo Data Pipeline |
| Wren Viewer | `viewer2@demo.securetoken.local` | `Demo-Viewer2-Pass-2026` | Viewer in Demo Shop API |
| Xan Viewer | `viewer3@demo.securetoken.local` | `Demo-Viewer3-Pass-2026` | Viewer in Demo Web App |
| Yael Viewer | `viewer4@demo.securetoken.local` | `Demo-Viewer4-Pass-2026` | Viewer in Demo Payments Service |
| Zion Viewer | `viewer5@demo.securetoken.local` | `Demo-Viewer5-Pass-2026` | Viewer in Demo Mobile Backend |
| Quinn Viewer | `viewer6@demo.securetoken.local` | `Demo-Viewer6-Pass-2026` | Viewer in Demo Data Pipeline |

What each role can do:
- **Organization owner**: the only account that creates projects; OWNER of every project; assigns each
  project's admins.
- **Owner** (of a project): everything there, including ownership transfer, team, agents, approvals, usage and
  insurance claims.
- **Admin**: manages only the projects they are assigned to: adds reviewers, members and viewers (not other
  admins), agents, approvals, usage, security and insurance claims.
- **Reviewer**: reviews and approves specs, snapshots and agent changes; answers task questions in the task's
  thread. Cannot start work, manage people or file claims.
- **Member**: starts tasks and works on their own; reviews others' work.
- **Viewer**: read-only; can follow task threads and give "Not satisfied" feedback.

## Insurance provider portal

Sign in at the provider portal (http://localhost:5173/provider). Organization: **Demo Insurance Pool**
(25 people, every human provider role).

| Name | Email | Password | Role |
|---|---|---|---|
| Pat Pool-Owner | `pool-owner@demo.securetoken.local` | `Demo-PoolOwner-Pass-2026` | PROVIDER_ORG_OWNER |
| Alex Pool-Admin | `pool-admin@demo.securetoken.local` | `Demo-PoolAdmin-Pass-2026` | POOL_ADMIN |
| Bailey Pool-Admin | `pool-admin2@demo.securetoken.local` | `Demo-PoolAdmin2-Pass-2026` | POOL_ADMIN |
| Corey Pool-Admin | `pool-admin3@demo.securetoken.local` | `Demo-PoolAdmin3-Pass-2026` | POOL_ADMIN |
| Parker Policy-Author | `policy-author@demo.securetoken.local` | `Demo-PolicyAuthor-Pass-2026` | POLICY_AUTHOR |
| Rowan Policy-Author | `policy-author2@demo.securetoken.local` | `Demo-PolicyAuthor2-Pass-2026` | POLICY_AUTHOR |
| Quinn Policy-Approver | `policy-approver@demo.securetoken.local` | `Demo-PolicyApprover-Pass-2026` | POLICY_APPROVER |
| Sage Policy-Approver | `policy-approver2@demo.securetoken.local` | `Demo-PolicyApprover2-Pass-2026` | POLICY_APPROVER |
| Robin Reviewer | `reviewer@demo.securetoken.local` | `Demo-Reviewer-Pass-2026` | CLAIM_REVIEWER |
| Skyler Reviewer | `reviewer2@demo.securetoken.local` | `Demo-Reviewer2-Pass-2026` | CLAIM_REVIEWER |
| Tatum Reviewer | `reviewer3@demo.securetoken.local` | `Demo-Reviewer3-Pass-2026` | CLAIM_REVIEWER |
| Umber Reviewer | `reviewer4@demo.securetoken.local` | `Demo-Reviewer4-Pass-2026` | CLAIM_REVIEWER |
| Vesper Reviewer | `reviewer5@demo.securetoken.local` | `Demo-Reviewer5-Pass-2026` | CLAIM_REVIEWER |
| Wynn Reviewer | `reviewer6@demo.securetoken.local` | `Demo-Reviewer6-Pass-2026` | CLAIM_REVIEWER |
| Sam Senior-Reviewer | `senior-reviewer@demo.securetoken.local` | `Demo-SeniorReviewer-Pass-2026` | SENIOR_REVIEWER |
| Toby Senior-Reviewer | `senior-reviewer2@demo.securetoken.local` | `Demo-SeniorReviewer2-Pass-2026` | SENIOR_REVIEWER |
| Uri Senior-Reviewer | `senior-reviewer3@demo.securetoken.local` | `Demo-SeniorReviewer3-Pass-2026` | SENIOR_REVIEWER |
| Ash Auditor | `auditor@demo.securetoken.local` | `Demo-Auditor-Pass-2026` | POOL_AUDITOR |
| Brook Auditor | `auditor2@demo.securetoken.local` | `Demo-Auditor2-Pass-2026` | POOL_AUDITOR |
| Casey Claimant | `claimant@demo.securetoken.local` | `Demo-Claimant-Pass-2026` | CLAIMANT |
| Drew Claimant | `claimant2@demo.securetoken.local` | `Demo-Claimant2-Pass-2026` | CLAIMANT |
| Emery Claimant | `claimant3@demo.securetoken.local` | `Demo-Claimant3-Pass-2026` | CLAIMANT |
| Finley Claimant | `claimant4@demo.securetoken.local` | `Demo-Claimant4-Pass-2026` | CLAIMANT |
| Gray Claimant | `claimant5@demo.securetoken.local` | `Demo-Claimant5-Pass-2026` | CLAIMANT |
| Harper Claimant | `claimant6@demo.securetoken.local` | `Demo-Claimant6-Pass-2026` | CLAIMANT |

## Demo data

Five demo projects, each with a small git repository you can open in an editor. Owner of all five: sam.

| Project | Admins | Local repository |
|---|---|---|
| Demo Shop API | Avery Admin, Blake Admin, Demo Owner | `D:\The journey\Projects\ongoing\Secure Tokens\ST\Secure_Token_Final_Engineering_Docs_v2.0\.st_repositories\demo-shop` |
| Demo Web App | Avery Admin, Cameron Admin, Demo Owner | `D:\The journey\Projects\ongoing\Secure Tokens\ST\Secure_Token_Final_Engineering_Docs_v2.0\.st_repositories\demo-web` |
| Demo Payments Service | Avery Admin, Dana Admin, Demo Owner | `D:\The journey\Projects\ongoing\Secure Tokens\ST\Secure_Token_Final_Engineering_Docs_v2.0\.st_repositories\demo-payments` |
| Demo Mobile Backend | Avery Admin, Ellis Admin, Demo Owner | `D:\The journey\Projects\ongoing\Secure Tokens\ST\Secure_Token_Final_Engineering_Docs_v2.0\.st_repositories\demo-mobile` |
| Demo Data Pipeline | Avery Admin, Blake Admin, Demo Owner | `D:\The journey\Projects\ongoing\Secure Tokens\ST\Secure_Token_Final_Engineering_Docs_v2.0\.st_repositories\demo-pipeline` |

Each project has the same set of tasks, so every screen and KPI has data:

| Task | State | Use it to try |
|---|---|---|
| A question | Answered in chat | Chat replies, "Not satisfied" feedback |
| A fix in review | Spec waiting, one open question | Answering a question in the task's thread, approving a spec |
| A change ready to run | Approved | Snapshot approval, planning, the live agent feed |
| A finished change | Done, passed | Agent activity (tool calls, the commit), exact token counts |
| A failed build | Failed after 3 attempts (same model twice, then another) | Internal evaluation (owners/admins), filing a claim |
| A failed fix | Failed (model timeout) | Filing a claim |
| A failed change | Failed (suspected cause) | Manual review on the provider side |

Each project also has stored workspace conversations with task cards, "Not satisfied" feedback reports and a
custom agent that follows written instructions (Agents page).

### Insurance claims

Filed through the real flow: signed export, the claimant files, a reviewer decides, the ledger settles, and the
signed status callbacks (including each client's pool balance) come back to Secure Token.

| Project | Task | Status | Approved credits | Settled |
|---|---|---|---|---|
| Demo Data Pipeline | Build a CSV export of daily totals | SETTLED | 45000 | 45000 |
| Demo Data Pipeline | Fix duplicate rows when the import is re-run | SETTLEMENT_PENDING | 24500 | 0 |
| Demo Data Pipeline | Stream the CSV instead of loading it into memory | REJECTED | 17600 | 0 |
| Demo Mobile Backend | Build a profile update endpoint with validation | SETTLED | 45000 | 45000 |
| Demo Mobile Backend | Fix sessions expiring early across time zones | SETTLEMENT_PENDING | 24500 | 0 |
| Demo Mobile Backend | Cache profile reads for one minute | REJECTED | 17600 | 0 |
| Demo Payments Service | Build a webhook receiver for payment status changes | SETTLED | 45000 | 45000 |
| Demo Payments Service | Fix double refunds when the webhook is retried | SETTLEMENT_PENDING | 24500 | 0 |
| Demo Payments Service | Batch refunds into one database transaction | REJECTED | 17600 | 0 |
| Demo Shop API | Build a /orders endpoint with pagination | MORE_INFO_REQUESTED | 0 | 0 |
| Demo Shop API | Fix rounding in checkout totals | REJECTED | 0 | 0 |
| Demo Shop API | Speed up the cart total for large carts | REJECTED | 0 | 0 |
| Demo Web App | Build a checkout page with form validation | SETTLED | 45000 | 45000 |
| Demo Web App | Fix currency symbol for EUR prices | SETTLEMENT_PENDING | 24500 | 0 |
| Demo Web App | Lazy-load the cart widget | APPEAL_REVIEW | 17600 | 0 |

**Try it:**
- As **Demo Owner**, **Avery Admin** or yourself, open a demo project > Insurance: the pool balance, settled and
  approved credits, every claim and what was sent.
- As **Morgan Member**, start several requests in a row in the workspace: each becomes a task card with its own
  progress bar; open a card to continue in that task's thread.
- As **Robin Reviewer**, open Review queue, then a task thread, answer its question and approve.
- In the provider portal, **Alex Pool-Admin** sees the pool balance per client and can add funds and manage people;
  **Robin Reviewer** works the review queue; **Casey Claimant** sees the claims from the claimant side.
