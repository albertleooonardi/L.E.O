# Build decision

## Before implementation (30 December 2026, 22:15 WIB)

**Choice: solo, no workers.**

The workflow active in this session has no scoring rubric for delegation, so no
scores or difficulty label are given here. The 0–2 scores in the app belong to
its simulated examples, not to this build.

### Reasoning

- **What the task needs.** One static page: a Three.js room, a 2D graph, a
  scoring panel, and browser checks. The volume of code is moderate and the
  stack is familiar.
- **Where it could be split.** The two candidates were (1) the 3D room and
  (2) the 2D graph with its panel.
- **Why it was not split.** Both read the same example data and must change
  together when an example is selected. Role colours, labels, and the wall
  display have to match the 2D graph. The data shape will move while the room
  is being composed, so two people editing against it would mostly be
  coordinating.
- **Why not a separate tester.** The checks depend on looking at the running
  room and adjusting it, which is the same loop as building it.
- **Host rule.** This session's instructions also say to start agents only
  when the user asks. The brief permits workers but does not require them.

### Availability

Workers were available: the host has an Agent tool. None is planned.

### Evidence expected

With no workers, all evidence comes from the lead: unit tests for the scoring
rules, a production build, and browser checks at 1440px and 390px.

## What actually happened

- **Workers started: 0.** The allocation did not change, so workers
  contributed no checks.
- The lead ran every check:
  - 6 unit tests on the scoring rules and example data passed.
  - The type check and production build passed.
  - 27 browser checks on the production build passed in Google Chrome. They
    cover all four examples at 1440px and 390px, camera controls, reduced
    motion, and pages opened with WebGL turned off.
  - The lead looked at desktop and phone screenshots and frames from the clip.
- The first browser run failed 2 of 27 checks. After a drag, leftover momentum
  kept moving the camera once Reset had finished. The room now clears it first.
- Looking at screenshots led to four more fixes: the room was cropped, a
  worker lamp spilled too far, the page without WebGL left a large empty area,
  and the scores panel was out of line.
- The coupling was real. Role names, colors, and example data were shared by
  the room, wall display, and 2D graph, and one check script covers them all.
