# Verification

Final acceptance run on 2026-12-30, after Phase 3, on macOS with Python 3.12, Node 24 and installed Google Chrome. Commands are in the [README](README.md#checks).

| Check | Result |
| --- | --- |
| Server tests (`backend/tests`) | 31 of 31 passed |
| Phase 1 in the browser (`e2e/phase1.py`) | 14 of 14 passed |
| Phase 2 in the browser (`e2e/phase2.py`) | 19 of 19 passed |
| Phase 3 in the browser (`e2e/phase3.py`) | 19 of 19 passed |

The first Phase 3 run passed 18 of 19. The failing check read the guest's page before its 3-second refresh. The check now waits for that refresh, and the app was not changed.

## Shared scorecard: 8 of 8

| # | Criterion | Result | Checked by |
| --- | --- | --- | --- |
| 1 | Guest QR order and private tracking | Pass | Phase 1 and 2 browser checks |
| 2 | Registration, pickup order, own history | Pass | Phase 1 browser check |
| 3 | Barista denied payment; cashier denied stock adjustment | Pass | Phase 3 browser check, plus every staff route against every role |
| 4 | Payment, closure, one payment on repeat | Pass | Phase 2 browser check |
| 5 | Barista queue, completion, customer sees ready | Pass | Phase 2 and 3 browser checks |
| 6 | One sale with correct cashier and barista credit | Pass | Phase 2 browser check |
| 7 | One latte takes 18 g and 200 ml, once, across retries and a restart | Pass | Phase 3 browser check |
| 8 | Insufficient stock leaves the drink open and all stock unchanged | Pass | Phase 3 browser check |

## Phase 3 in detail

| Rule | What was confirmed |
| --- | --- |
| Exact deduction | Finishing one latte in the browser moved stock from 2,000 g and 10,000 ml to 1,982 g and 9,800 ml |
| Retries | 20 simultaneous repeats left one completion and one deduction |
| Restart | After the server was killed (SIGKILL) and restarted, 20 more repeats changed nothing |
| Simultaneous first attempts | 20 at once on an unfinished drink left one completion and one deduction |
| One transaction | An injected failure while saving either the completion or the milk deduction undid both |
| Shortage | With 150 ml of milk, the latte stayed open and neither beans nor milk changed. It could be finished after a delivery |
| Competing drinks | Five lattes at once with milk for two: two finished, three were refused, and stock stayed exact |
| History | A database written by the Phase 2 build kept every user, order, payment and completion on upgrade. Its finished drinks were not deducted, and its open latte was deducted when finished |

## Guest-to-ready flow

1. [Menu](evidence/p3-1-guest-menu.png)
2. [Order placed](evidence/p3-2-guest-placed.png)
3. [Paid](evidence/p3-3-guest-paid.png)
4. [One of two ready](evidence/p3-4-guest-one-ready.png)
5. [Ready](evidence/p3-5-guest-ready.png)

## Manager and stock screens

- Manager dashboard: [final](evidence/p3-9-manager-dashboard.png), [low stock](evidence/p3-8-manager-low-stock.png), [phone](evidence/p3-10-manager-phone.png)
- Barista: [stock](evidence/p3-6-barista-stock.png), [shortage](evidence/p3-7-barista-shortage.png), [stock on a phone](evidence/p3-10-stock-phone.png)

Files starting `p1-` and `p2-` were captured at the Phase 2 pause and are unchanged.

## Not checked

- Scanning with a physical phone. The QR image was decoded by software instead.
- Safari and Firefox.
- A screen reader or a full accessibility audit.
- Server time zones other than this Mac's.
- Setup from a fresh copy was tested at Phase 2 and not repeated. Phase 3 added no dependencies.
- No video was recorded; the flow is captured as screenshots.
