# Agent Studio — Actual allocation

```mermaid
flowchart TD
    A["Lead reads brief and inspects workspace"] --> B["ASO scores 2 scope + 1 uncertainty + 0 risk + 2 verification"]
    B --> C["Medium 5/8 · lead only · 0 workers"]
    C --> D["Lead builds shared scenario data"]
    D --> E["Lead implements 3D room, graph, and 2D fallback"]
    E --> F["Lead runs build and browser checks"]
    F --> G["Camera loop, mobile overlap, and fallback spacing defects"]
    G --> H["Lead fixes defects and reruns checks"]
    H --> I["67/67 browser checks passed in the saved run"]
```

The allocation stayed at zero workers. The room, controls, wall graph, and fallback all depended on a shared example model that was still taking shape. Delegating one of those views early could have introduced duplicate design work. An independent browser review would have been easier to scope after the model and controls stabilized. The lead's browser tests and screenshots caught the documented defects without a handoff.

| Metric | Recorded result |
| --- | ---: |
| Lead tokens | 1,937,940 |
| Worker tokens | 0 |
| Model calls | 15 |
| Wall time | 12m 37s |
| Browser checks | 67/67 |

Cache reads were 1,735,193 tokens, or 89.54% of the reported total. The log ends at the final browser check and excludes closing calls. With no matched worker or plain-Claude run, the result shows that ASO selected and maintained a solo allocation. It does not measure savings caused by that choice. The app's four illustrated allocations are simulations.

[Decision log](../../use-leo-skill/agent-studio/ASO_DECISION.md) · [Usage](../../use-leo-skill/agent-studio/TOKEN_USAGE.md) · [Browser evidence](../../use-leo-skill/agent-studio/evidence/results.json) · [Simulated two-worker graph](../../use-leo-skill/agent-studio/evidence/1440-graph-workspaces.png)

## Plain Claude Code comparison

Plain Claude also selected zero workers because the scene and graph shared a changing data model. It reported 1,790,546 tokens and 9m 12s, versus 1,937,940 tokens and 12m 37s with L.E.O. L.E.O. reported 8.23% more tokens. Plain Claude saved 27 passing browser checks and L.E.O. saved 67. These are different suites, so the counts cannot rank the output quality. A matched worker run is still needed to measure delegation.

[Plain decision log](../../no-leo-skill/agent-studio/ASO_DECISION.md) · [Plain usage](../../no-leo-skill/agent-studio/TOKEN_USAGE.md) · [Plain browser evidence](../../no-leo-skill/agent-studio/evidence/results.json)
