# Last Train to Aonami

An animated railway poster for a fictional station by the sea. Built with Astro, Tailwind CSS and plain
JavaScript. The artwork and title lettering are original SVG. The one typeface, Jost (SIL Open Font License),
is served from the project itself.

## Install, run, build

Needs Node 22.23.4 or newer.

```sh
npm install
npm run dev       # development server, http://localhost:4321
npm run build     # production build in dist/
npm run preview   # serve the production build
```

View the build through a web server such as `npm run preview`; opening `dist/index.html` directly won't load
its styles.

## Adjust it

| To change | Edit |
| --- | --- |
| Scene colours, sun or moon height and size, lamps, stars, mist | `src/styles/scenes.css` |
| Train speed and gap, parallax, shimmer, lighthouse | variables at the top of `src/styles/motion.css` |
| Scene names, captions and button swatches | `scenes` in `src/pages/index.astro` |
| Paper and control colours | `@theme` in `src/styles/global.css` |
| Print grain strength | opacity of the `.grain` element in `src/pages/index.astro` |

The picture is a 1200 x 900 sheet with the horizon at y = 510. A 390 px phone sees x = 306 to 894, so keep
anything important in that range. `--train-start` is both where the loop begins and the still frame shown with
reduced motion.

## Components

- `src/components/art/`: one file per layer, stacked by `Scene.astro`; `Title.astro` and `Kanji.astro` hold the
  drawn letters.
- `src/components/ui/`: `StationMeta`, `Controls` and the `Button` they use.
- `src/scripts/poster.js`: scene switching, Pause and Play.
