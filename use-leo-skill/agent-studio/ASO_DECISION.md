# ASO decision: building Agent Studio

ASO (Agentic Swarm Optimization) is the scoring step in the L.E.O. skill that ran this build. This file covers the real build. The four examples inside the app are simulations and are unrelated to it.

## Initial decision

Recorded 2026-12-30, 21:51 WIB, after reading the brief, the skill's rubric, and the target folder, and before any app code was written.

**Medium 5/8 · 0 workers · the room, graph, and panel share one unsettled data model and must be judged together.**

| Factor | Score | Why |
| --- | ---: | --- |
| Scope | 2 | A 3D scene, an explanatory interface, a 2D fallback, and capture tooling |
| Uncertainty | 1 | The stack and requirements are clear; how the room reads from the opening camera needs trial and inspection |
| Risk | 0 | A new, self-contained folder with no stored data, permissions, or existing users |
| Verification | 2 | End-to-end browser checks at two widths, plus reduced motion and a no-WebGL run |
| **Total** | **5** | **Medium (3–5)** |

### Why solo

Two handoffs were considered:

- **Build the 3D room.** The desks, labels, wall display, and 2D graph all read the same example data, and that structure was not settled. A worker would have to wait for it or guess.
- **Write the browser checks.** These need the finished page's controls and state. Briefing a worker on them would take about as much effort as writing them.

Neither removed enough work to pay for the briefing and integration. Medium also defaults to the lead alone.

### Availability and expected evidence

- The host offered subagents and the brief allowed up to two, so solo was a choice.
- No worker evidence is expected. The lead expects its own: a clean production build, a scripted browser run covering every item in the brief, and screenshots inspected by eye.

## What actually happened

Updated 2026-12-30, after the final check run.

- **Final allocation:** Medium 5/8 · 0 workers. It did not change.
- **Workers started:** none, so no checks came from workers. The lead did all the building, checking, and visual review.
- **Was solo right?** Mostly. The shared example data settled quickly and every view was built against it. A second reader might have found the frame-loop bug below earlier, but the browser checks caught it on their first run.

### Checks the lead ran

| Check | Result |
| --- | --- |
| Production build with type checks | Passed, 0 errors |
| Clean install and build in a separate copy | Passed (before a final one-line style fix) |
| Scripted browser run on the production build | 67 of 67 passed; see `evidence/results.json` |
| Screenshots and frames from the clip, viewed by eye | Reviewed at 1440px and 390px |

### Defects found and fixed

- Camera buttons could start extra animation loops, which sent zoom the wrong way and froze the page. The browser checks found this.
- Labels covered each other, and the camera buttons covered the front desks on mobile. Found in screenshots.
- Without WebGL, the desktop page left a large gap and pushed the graph below the first screen. Found in screenshots; a check now covers it.

### Not checked

- Physical phones, and browsers other than Chrome. The 390px run used Chrome's mobile emulation.
- Pinch zoom with real fingers. The touch zoom button and Ctrl + scroll were checked.
- A screen reader.
