Build an animated ASCII art koi pond: koi fish swimming around a pool, drawn entirely with text characters. Deliver one file, `index.html`, with plain HTML, CSS and JavaScript. No libraries, build step, images or network requests. Work until it runs and looks right, not just until the code is written.

## The scene
- A top-down view of a pond that fills the window, drawn on a grid of monospace characters.
- 6 koi of different sizes and patterns: orange and white, red and white, black and orange, solid gold.
- Dark water with a faint, slowly drifting texture made from sparse characters such as . ~ -
- A few lily pads and a stone edge around the pond. Koi pass underneath the lily pads.

## Rendering
- Use a <canvas> and draw characters with fillText in a monospace font. Don't create one DOM element per character.
- Each frame, fill a grid of cells (character + colour), then draw it. Layer order: water, ripples, fish shadows, fish, lily pads, edge.
- Measure the character's real width and height, so the fish are not stretched.
- Stay sharp on high-density screens, and rebuild the grid when the window is resized.

## The koi
This is the most important part. The fish must bend as they swim, not slide around as a fixed text sprite.
- Give each koi a spine of 10-14 points. The head leads and each point follows the one before it at a fixed distance.
- Give the body a width along the spine: rounded head, widest just behind it, narrow at the tail, then a fanned tail fin.
- Fill the body shape into the grid. Use dense characters (@ # %) in the middle, lighter ones (* + =) near the edges, and strokes (/ \ | - ~) for fins and tail, chosen by the direction they point.
- Attach the colour patches to positions on the body, so they move with the fish and don't flicker.
- Add two side fins that paddle gently, and small eyes on the larger fish.
- It must read clearly as a koi from above in any direction, including diagonals.

## Movement
- The body moves in a wave that is small at the head and large at the tail. The tail beats faster when the fish speeds up.
- Koi wander in smooth curves, with a limited turning speed. They alternate between slow gliding and short bursts.
- They steer away from the edge early and avoid each other. They never bounce, jump, spin on the spot or leave the pond.
- Use elapsed time for movement, so the speed is the same on 60 Hz and 120 Hz screens. Limit the time step after the tab has been in the background.

## Interaction
- Click or tap: drop food. It makes a ripple, nearby koi swim to it, and the first to arrive eats it.
- Move the pointer quickly near a fish: it darts away, then calms down.
- Ripples are expanding rings of characters that fade out.
- Keys: Space pauses, F drops food at a random spot, + and - change the number of koi (1 to 15).
- Show these controls in one small line that fades after a few seconds.

## Quality
- Smooth at 60 fps with 6 koi on an ordinary laptop. If it is slow, use larger characters before removing detail.
- Works on phones, using larger characters and fewer koi.
- With `prefers-reduced-motion`, start paused on a good-looking still frame and let the user press play.
- Put the main settings (fish count, speed, character size, colours) in one commented block at the top of the script.

## How to work
1. Draw one still koi and get its shape right at several angles.
2. Make that one koi swim well.
3. Add the other koi, water, lily pads, food and ripples.

## Done when
- You opened it in a browser, took screenshots at several moments, and the fish clearly look like koi.
- You watched it for at least a minute: no fish got stuck, flickered or left the pond.
- Feeding, scaring, pausing, resizing and changing the fish count all work, with no console errors.
- If you couldn't check something, say so. Don't claim it passed.

Finish with a short summary: how to open it, which settings to change, and any known problems.
