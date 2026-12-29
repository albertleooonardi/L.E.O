# Earthlight

An interactive 3D Earth. Move the sun and watch night cross the planet. Built with Three.js; the page and
controls use Astro and Tailwind CSS.

## Install, run, build

Needs Node 22.23.4 or newer and a browser with WebGL 2.

```sh
npm install
npm run dev       # development server, http://localhost:4321
npm run build     # production build in dist/
npm run preview   # serve the production build
```

View the build through a web server such as `npm run preview`; opening `dist/index.html` directly won't work.

## Controls

| | |
| --- | --- |
| Orbit | Drag, or focus the Earth and use the arrow keys |
| Zoom | Scroll or pinch, or `+` and `-` while the Earth is focused |
| Sunlight angle | Moves the sun around the Earth; 0° is behind you. The camera stays where it is |
| Rotation, Clouds | Switch the planet's spin and the cloud layer on or off |
| Reset view | Returns the camera to the start. It leaves the sun, rotation and clouds as they are |

If your system asks for reduced motion, rotation and cloud drift start off and the camera moves without
easing.

## Adjust it

Speeds, default view, sun position, city light strength, atmosphere colour and star count are in
`src/scripts/settings.js`.

- `src/scripts/globe.js`: scene, camera and render loop
- `src/scripts/shaders.js`: day and night, clouds, atmosphere and stars
- `src/scripts/main.js`: connects the controls and shows the fallback messages
- `src/components/`: the control panel, slider, toggle and fallback

Adding `#inspect` to the address exposes `earthlight.inspect()` in the browser console, which returns the
camera, sun and rotation values.

## Textures

All textures are bundled in `src/assets/` and served with the page. Each was resized to 4096 x 2048 and saved
as JPEG; nothing else was changed.

| File | Source | Licence |
| --- | --- | --- |
| `earth-day.jpg` | [Blue Marble: Next Generation, December 2004, with topography and bathymetry](https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography-bathymetry/december/world.topo.bathy.200412.3x5400x2700.jpg). NASA Earth Observatory | NASA imagery, generally not copyrighted. See the [NASA media guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/) |
| `earth-night.jpg` | [Black Marble 2016](https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144898/BlackMarble_2016_3km.jpg). NASA Earth Observatory | As above |
| `earth-clouds.jpg` | [8k Earth clouds](https://commons.wikimedia.org/wiki/File:Solarsystemscope_texture_8k_earth_clouds.jpg) by [Solar System Scope](https://www.solarsystemscope.com/textures/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Keep this credit if you share the project |

The clouds are a fixed map, not live weather. The stars are generated and don't match real constellations.

Three.js is MIT licensed. The typeface, Hanken Grotesk, is under the SIL Open Font License.
