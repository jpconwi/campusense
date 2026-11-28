// Approximate NEMSU Tandag campus outline based on the boundary supplied by the user.
// Coordinates are [latitude, longitude]. Keep this in sync with backend/app/services/common.py.
export const CAMPUS_BOUNDARY = [
  [9.03882, 126.21355],
  [9.04102, 126.21582],
  [9.03854, 126.21718],
  [9.03702, 126.21496],
];

export const CAMPUS_CENTER = [9.038667, 126.215722];
export const CAMPUS_MAP_BOUNDS = [
  [9.03655, 126.2132],
  [9.04145, 126.2175],
];

export function isInsideCampus(latitude, longitude) {
  const point = [Number(latitude), Number(longitude)];
  if (!point.every(Number.isFinite)) return false;
  const [y, x] = point;
  let inside = false;
  for (let i = 0, j = CAMPUS_BOUNDARY.length - 1; i < CAMPUS_BOUNDARY.length; j = i++) {
    const [yi, xi] = CAMPUS_BOUNDARY[i];
    const [yj, xj] = CAMPUS_BOUNDARY[j];
    const cross = (x - xi) * (yj - yi) - (y - yi) * (xj - xi);
    const onSegment = Math.abs(cross) < 1e-10
      && x >= Math.min(xi, xj) - 1e-10 && x <= Math.max(xi, xj) + 1e-10
      && y >= Math.min(yi, yj) - 1e-10 && y <= Math.max(yi, yj) + 1e-10;
    if (onSegment) return true;
    const intersects = ((yi > y) !== (yj > y))
      && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi;
    if (intersects) inside = !inside;
  }
  return inside;
}
