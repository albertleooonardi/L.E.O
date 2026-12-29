# Last Train to Aonami

An animated railway poster for Aonami (青波), a fictional station by the sea. A local train passes the platform on a loop, and three buttons change the scene to dusk, night or dawn.

![The poster at dusk](docs/desktop.png)

Built with Astro, Tailwind CSS and plain JavaScript. All artwork, the title lettering and the 青波 characters are original SVG. The small text is Barlow Semi Condensed (SIL Open Font License), bundled through npm, so the page makes no requests to other sites.

## Run it

You need Node.js 22.23.4 or newer.

```sh
npm install
npm run dev       # development server at http://localhost:4321
npm run build     # production build in dist/
npm run preview   # serve the production build
```

Serve `dist/` from a web server at the root of a domain. Opening `dist/index.html` directly from disk won't load its styles.

## Controls

- **Dusk, Night, Dawn** change the palette, the sun or moon, and one group of details: gulls at dusk; stars, lamps and lit windows at night; mist and a sailing boat at dawn.
- **Pause / Play** stops and restarts all movement.
- Everything works with Tab and Enter or Space.
- With "reduce motion" turned on in the operating system, the poster starts on a still frame and moves only after you press Play.

## Where to change things

| To change | Edit |
| --- | --- |
| Colours for each scene | the variables at the top of `src/styles/scene.css` |
| Speed of the train, clouds and water | `--train-loop`, `--cloud-*-loop` and `--shimmer` in the same file |
| Where the train stands in the opening and still frame | `--train-pose` in the same file |
| Which details belong to a scene | the `only-dusk`, `only-night` and `only-dawn` groups in the artwork components |
| Button labels and captions | `src/scripts/scenes.js` |
| Sky, sun, hills, sea and wires | `src/components/Artwork.astro` |
| Train | `src/components/Train.astro` |
| Platform, shelter and station sign | `src/components/Station.astro` |
| Title letter shapes | `src/components/Lettering.astro` |
| Page layout and phone cropping | `src/components/Poster.astro` |
| Paper and ink colours, print grain | `src/styles/global.css` |
| Button behaviour | `src/scripts/poster.js` |

`docs/` holds a desktop screenshot, a mobile screenshot and a short clip.
