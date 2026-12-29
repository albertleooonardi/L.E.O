# Choose checks that match the work

| Work | Evidence that earns a pass |
| --- | --- |
| Small bug | Reproduce the issue, confirm the fix, and run adjacent regression checks if the change affects shared behavior. |
| Backend or stateful app | Check the API contract and the state after successful and failed operations. When the behavior depends on it, exercise retries, concurrent requests, rollback, or persistence through the real entry point. |
| UI or landing page | Set a visible target for the first screen, the primary action, and mobile behavior. Use a shared browser or build check and inspect the rendered result where possible. Choose specific fixes from what you see, then recheck the affected behavior. |
| Migration | Verify each meaningful cutover step against representative existing data. Capture affected dependencies and recovery evidence when they matter to the target. |

Keep evidence compact enough to reuse. Preserve the command, its outcome, and the inputs or code it covered. Rerun checks when those dependencies change, and do a combined check when separate changes meet at a shared interface. For UI results, distinguish browser-verified behavior from visual judgment. For sandboxed HTTP work, an in-process request can verify a routing contract while leaving network startup unverified.
