# Earthlight — Claude Code comparison

[![Animated side-by-side Earthlight preview](earthlight-preview.gif)](earthlight-side-by-side.webm)

[Play or download the full WebM](earthlight-side-by-side.webm). Plain Claude Code is on the left and Claude Code with L.E.O. is on the right. The recording shows their default rotations, a sunlight-slider sweep, and a return to the starting view. Each app renders in a 1280×900 viewport before scaling into the video.

| Reported field | Plain Claude Code | Claude Code with L.E.O. |
| --- | ---: | ---: |
| Model | `claude-opus-5-6` | `claude-opus-5-6` |
| Model responses | 13 | 9 |
| Uncached input | 30 | 24 |
| Cache-read input | 3,412,843 | 2,955,987 |
| Cache-write input | 69,680 | 64,125 |
| Output | 39,660 | 33,902 |
| Total tokens | 3,522,213 | 3,054,038 |
| Elapsed wall time | 10m 16s | 8m 09s |

The L.E.O. log reports **13.29% fewer total tokens**, calculated as `(3,522,213 − 3,054,038) ÷ 3,522,213 × 100`, and **2m 07s less wall time**. Both sessions already held earlier work. The plain token count includes the turn that wrote its usage file and the L.E.O. count excludes that turn. Both exclude the final summary. These figures describe the supplied runs and do not isolate the skill's effect or measure billed cost.

[Plain token log](../../../no-leo-skill/earthlight/TOKEN_USAGE.md) · [L.E.O. token log](../../../use-leo-skill/earthlight/TOKEN_USAGE.md)

## Build, browser checks, and visuals

Both fresh Astro production builds passed. Both canvases initialized WebGL, responded to the recorded sunlight sweep, and fit at 390px. Reduced-motion startup disabled auto-rotation in both. The mobile Rotation and Clouds switches updated their states. The capture recorded no page errors, and the mobile check saw no remote asset requests. This recording did not benchmark frame rate or independently score orbit, pinch zoom, and WebGL fallback.

Plain Claude Code places larger typography above a diffuse blue atmosphere and uses blue controls grouped below the globe. The L.E.O. version uses a darker backdrop, a brighter, sharper atmospheric rim, and a full-width control rail with amber accents. The screenshots enable visual comparison without assigning an aesthetic score.

[Default view](side-by-side-default.png) · [Sunlight sweep](side-by-side-sunlight.png) · [Plain mobile](no-leo-skill-mobile.png) · [L.E.O. mobile](use-leo-skill-mobile.png) · [Browser evidence](browser.json)
