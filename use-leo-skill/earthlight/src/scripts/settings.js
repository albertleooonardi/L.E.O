// Everything worth tuning is here. Angles are in degrees, times in seconds; the Earth has radius 1.
export const settings = {
  view: { longitude: 22, latitude: 16 },   // what the camera faces at the start and after Reset view
  fill: 0.8,                // share of the free space the planet fills at the default zoom
  zoom: { nearest: 1.45, farthest: 2.4 },  // nearest: distance from the centre; farthest: times the default distance
  sunAngle: -68,            // 0 = sun behind the viewer, negative = from the left
  sunElevation: 10,
  rotationSpeed: 2.2,       // degrees per second
  cloudDrift: 0.35,         // extra degrees per second, on top of the rotation
  cloudHeight: 1.009,
  cityLights: 2.1,
  atmosphere: [0.3, 0.58, 1.0],
  stars: 2600,
  maxPixelRatio: 2,
};
