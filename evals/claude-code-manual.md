# Manual Claude Code comparison

Compare **plain Claude Code against Claude Code with L.E.O.** in two fresh repositories. The [ASCII koi pond brief](fixtures/koi-pond.md) gives you both observable behaviors and a visual result to compare.

## Set up and run

From the L.E.O. repository root:

```sh
test_dir=$(mktemp -d)
mkdir -p "$test_dir/plain" "$test_dir/leo/.claude/skills"
git -C "$test_dir/plain" init -q
git -C "$test_dir/leo" init -q
cp evals/fixtures/koi-pond.md "$test_dir/plain/BRIEF.md"
cp evals/fixtures/koi-pond.md "$test_dir/leo/BRIEF.md"
cp -R skills/leo "$test_dir/leo/.claude/skills/"
printf 'Plain: %s/plain\nL.E.O.: %s/leo\n' "$test_dir" "$test_dir"
```

1. In each directory start a fresh `claude` session. Use the same Claude Code version, model, effort, permissions, browser access, and worker policy. Ensure the plain session cannot discover a globally installed L.E.O. skill. Start both runs without the other build's output or conversation. [Claude Code skill discovery](https://code.claude.com/docs/en/skills)
2. In the plain session, send `Read BRIEF.md and complete the task in it.` In the L.E.O. session, send `/leo Long Run. Read BRIEF.md and complete the task in it.`
3. For a controlled pair, let both sessions work without additional coaching and approve equivalent requests consistently. If you prefer to steer Claude manually, save the prompts and record that as a separate human-guided condition. Include all of its turns in the usage and time.
4. When a session ends, run `/usage` and save the Session figures shown for that run. Record uncached input, cache reads, cache writes, output, and wall time separately. Add those four token categories once when all are available. Keep estimated cost separate. Record whether worker usage is included. If your setup does not show a session token breakdown, mark it unavailable. [Claude Code usage documentation](https://code.claude.com/docs/en/costs#using-the-usage-command)

## Compare the actual output

Open both HTML files at the same viewport sizes and test the same controls. For the koi pond, check one minute of movement, feeding, fast pointer response, pause and resume, count changes, resize, reduced motion, console errors, and external requests. Record anything you could not verify. Grade fish readability, animation smoothness, and scene composition separately. Hide the arm names during visual review if someone else can label the screenshots for you.

| Run | Functional checks | Visual notes or score | Uncached input | Cache read | Cache write | Output | Wall time |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Plain Claude Code | | | | | | | |
| Claude Code with L.E.O. | | | | | | | |

For an initial check, one pair shows what happened on that attempt. Repeat with fresh directories and alternate which arm starts first before treating a difference as repeatable. L.E.O. is more token-efficient only if it uses fewer total tokens at the same or better acceptance and visual scores.
