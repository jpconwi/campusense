// Approximate NEMSU Tandag campus outline based on the boundary supplied by the user.
// Coordinates are [latitude, longitude]. Keep this in sync with backend/app/services/common.py.
export const CAMPUS_BOUNDARY = [
  [9.03899, 126.21330],
  [9.04079, 126.21610],
  [9.03898, 126.21750],
  [9.03805, 126.21671],
  [9.03718, 126.21424],
];

// Approximate Marihatag extension area around the user-provided R72V+VFW pin.
// Coordinates are [latitude, longitude]. Keep in sync with backend/app/services/common.py.
export const MARIHATAG_EXTENSION_BOUNDARY = [
  [8.80258, 126.29337],
  [8.80248, 126.29366],
  [8.80232, 126.29365],
  [8.80203, 126.29353],
  [8.80190, 126.29349],
  [8.80199, 126.29334],
  [8.80200, 126.29310],
  [8.80229, 126.29308],
  [8.80242, 126.29325],
];

export const CAMPUS_CENTER = [9.038667, 126.215722];
export const MARIHATAG_EXTENSION_CENTER = [8.80229, 126.29315];
export const CAMPUS_MAP_BOUNDS = [[8.7988, 126.2100], [9.0412, 126.2950]];
export const CAMPUS_SITES = [
  { name: "Tandag Main", center: CAMPUS_CENTER },
  { name: "Marihatag Extension", center: MARIHATAG_EXTENSION_CENTER },
];

function isInsideBoundary(latitude, longitude, boundary) {
  const point = [Number(latitude), Number(longitude)];
  if (!point.every(Number.isFinite)) return false;
  const [y, x] = point;
  let inside = false;
  for (let i = 0, j = boundary.length - 1; i < boundary.length; j = i++) {
    const [yi, xi] = boundary[i];
    const [yj, xj] = boundary[j];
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

export function isInsideCampus(latitude, longitude) {
  return isInsideBoundary(latitude, longitude, CAMPUS_BOUNDARY)
    || isInsideBoundary(latitude, longitude, MARIHATAG_EXTENSION_BOUNDARY);
}
