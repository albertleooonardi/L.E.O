# Last Train to Aonami — Claude Code comparison

[![Dusk scene side by side](side-by-side-dusk.png)](aonami-side-by-side.webm)

[Play or download the side-by-side recording](aonami-side-by-side.webm). Plain Claude Code is on the left. Claude Code with L.E.O. is on the right. The clip uses the same 1280×900 site viewport for each build and steps through Dusk, Night, and Dawn together.

| Reported field | Plain Claude Code | Claude Code with L.E.O. |
| --- | ---: | ---: |
| Model | `claude-opus-5-6` | `claude-opus-5-6` |
| Model responses | 11 | 4 |
| Uncached input | 24 | 10 |
| Cache-read input | 2,176,272 | 1,115,700 |
| Cache-write input | 69,247 | 43,879 |
| Output | 41,277 | 25,954 |
| Total tokens | 2,286,820 | 1,185,543 |
| Elapsed time | 9m 46s | 4m 13s |

The reported L.E.O. total is **48.16% lower**, calculated as `(2,286,820 − 1,185,543) ÷ 2,286,820 × 100`. The recorded time is **5m 33s shorter**. These are descriptive differences. Both sessions carried earlier work. The L.E.O. run followed an earlier build of the same brief and reused browser tests and lettering. The plain total includes the turn that wrote its usage file. The L.E.O. total excludes that turn. Both exclude the final summary. This comparison does not isolate the effect of L.E.O. or measure billed cost.

[Plain usage record](../../../no-leo-skill/last-train-to-aonami/TOKEN_USAGE.md) · [L.E.O. usage record](../../../use-leo-skill/last-train-to-aonami/TOKEN_USAGE.md)

## Rendering and controls

Both supplied projects passed a fresh Astro build. Chrome confirmed each scene changed the active selection, both layouts fit at 390px, and both started paused under reduced motion and responded to Play and Pause. The recorded desktop pages and mobile checks had no page errors. The mobile runs detected no requests for remote assets. The recording is for comparing visual treatment, without a scored aesthetic ranking.

Plain Claude Code uses a broad coastal panorama, outlined headline, and bottom controls. The L.E.O. version frames the station and trestle against a larger sun, with heavier print texture and a separate vertical lettering and control rail.

[Dusk](side-by-side-dusk.png) · [Night](side-by-side-night.png) · [Dawn](side-by-side-dawn.png) · [Plain mobile](no-leo-skill-mobile.png) · [L.E.O. mobile](use-leo-skill-mobile.png) · [Browser evidence](browser.json)
