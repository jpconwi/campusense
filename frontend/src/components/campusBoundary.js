// Approximate NEMSU Tandag campus outline based on the boundary supplied by the user.
// Coordinates are [latitude, longitude]. Keep this in sync with backend/app/services/common.py.
export const CAMPUS_BOUNDARY = [
  [9.03899, 126.21330],
  [9.04079, 126.21610],
  [9.03898, 126.21750],
  [9.03805, 126.21671],
  [9.03718, 126.21424],
];

export const CAMPUS_CENTER = [9.038667, 126.215722];
export const CAMPUS_MAP_BOUNDS = [
  [9.0369, 126.2130],
  [9.0411, 126.2178],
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
