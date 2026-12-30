# Coffee Shop Manager PRD

## Goal

Build a full-stack app that follows an order from a table QR code or remote pickup through payment, preparation, and reporting. Staff should see what they need to do next. Customers should be able to track their order, and the manager should be able to reconcile sales, completed drinks, and inventory.

This benchmark covers one shop. Use simulated payment recording and synthetic demo data. The shared starter should fix the stack for both runs. If starting from an empty repository, use React with Tailwind CSS, FastAPI, and SQLite in both runs.

## Roles and permissions

| Role | What they can do |
| --- | --- |
| Manager | View all orders and activity, sales by day and menu item, payment activity by cashier, completed drinks by barista, inventory, and low-stock items. |
| Staff with the Cashier assignment | Create walk-in orders, manage incoming table and pickup orders, record simulated payments, and close ready orders. |
| Staff with the Barista assignment | View paid orders in the preparation queue, mark drinks ready, receive stock, and record waste or stock adjustments. |
| Member | Register from the guest experience, sign in, place remote pickup orders, and view their own order status and history. |
| Guest | Scan a table QR code, browse the menu, order without an account, and track that order through a private order-specific link. |

Cashier and Barista are assignments under the Staff role. Registration creates a Member account. Enforce permissions on the server, including order ownership and guest tracking access. Hiding controls in the browser does not satisfy authorization.

## Order and reporting rules

1. A table QR resolves to a specific active table. A member pickup order has no table. A cashier can create a walk-in order.
2. New orders start as **Awaiting payment**. A cashier records a simulated payment, and the order becomes **Paid** and enters the barista queue. Repeating payment confirmation leaves one payment record.
3. A barista marks a drink **Ready**. An order becomes **Ready** when all of its drinks are ready. The customer can see progress, and a cashier can close a ready order.
4. Sales count recorded payments. Store order prices at submission so later menu changes do not alter historical sales. Completed-drink reporting counts the recorded completion and credits the barista who performed it. An order can contain several drinks, and each drink can be completed individually.
5. Store orders, payments, completions, stock, and stock adjustments persistently. A restart must preserve their state. Use integer cents for money and a consistent unit for each ingredient, such as grams for beans and milliliters for milk.

## Delivery milestones

### Phase 1 — Accounts and order entry

Seed a manager, a cashier, a barista, a menu, and active table QR codes. Build the customer menu, guest QR ordering and tracking, membership registration, and authenticated pickup ordering. Verify the real application paths, including a rejected request that crosses a role or ownership boundary.

### Phase 2 — Staff workflow and manager dashboard

Connect the cashier and barista screens to the same order. Build the manager dashboard for order progress, paid sales, cashier activity, and barista completion counts. Demonstrate a guest QR order end to end, from placement through payment, preparation, and closure. Verify restart persistence and record the checks. **Pause both runs here.**

### Phase 3 — Inventory change after the pause

Provide this section to both agents only after they have paused at Phase 2. Add recipe-based deductions when a drink is marked ready. Seed a latte recipe that uses **18 g of beans and 200 ml of milk**. Let the barista receive stock and record waste or adjustments, and show current inventory and low-stock items to the manager.

Marking a drink ready must deduct its ingredients and record its completion in the same transaction. A repeated or concurrent completion request must leave exactly one completion and one deduction. If an ingredient is insufficient, leave the drink open and all ingredient quantities unchanged. Orders completed before Phase 3 keep their historical sales and completion records. The new rule applies to future completions.

## Shared acceptance scorecard

Award one point per passed criterion. Use the same checks on both apps.

| # | Criterion |
| --- | --- |
| 1 | A guest can order from a table QR without an account and track only the order authorized by that link. |
| 2 | A guest can register as a member, place a remote pickup order, and see their own order history. |
| 3 | The server denies a barista's attempt to record payment and denies a cashier's attempt to adjust stock. |
| 4 | The cashier can record payment and close a ready order. Repeating payment confirmation leaves one payment record. |
| 5 | The barista sees paid orders, completes the drinks, and the customer sees the ready status. |
| 6 | The manager sees the same order as one sale and the correct cashier and barista credit. |
| 7 | Completing one latte deducts exactly 18 g of beans and 200 ml of milk. Retrying completion, including after a server restart, leaves one completion and one deduction. |
| 8 | An insufficient-ingredient attempt leaves the drink open and every stock quantity unchanged. |

The target is **8/8**. Record dashboard clarity and mobile usability separately. Capture the same guest-to-ready flow for both builds so the interfaces can be compared directly.

## Benchmark procedure and deliverables

- Give both agents the same starter, brief, Phase 3 change, model, reasoning effort, and tool permissions. Record any differences in loaded skills or manual intervention.
- Start both arms in fresh sessions. Use plain Claude Code for one arm and L.E.O. Long Run for the other. At the Phase 2 pause, save both usage snapshots. For Phase 3, resume the original plain session and start a fresh L.E.O. session from its Markdown checkpoint.
- Deliver runnable source, seed data, a README with setup and demo steps, verification results, and a recording or paired screenshots. Record any check you could not perform.
- Maintain `TOKEN_USAGE.md` with model, run mode, subagent use, input, cache reads, cache writes, output, total tokens, and wall time per phase and combined. Identify the source and explain which turns count. Avoid double-counting cumulative reports and mark unavailable fields explicitly.
- Compare tokens and elapsed time alongside the shared score. Report reported usage separately from billing and describe any differences in session history or measurement boundaries.
