export function googleMapsPinUrl(latitude, longitude) {
  const lat = Number(latitude);
  const lng = Number(longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lng)
      || lat < -90 || lat > 90 || lng < -180 || lng > 180) return "";
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${lat},${lng}`)}`;
}

export default function MapPinLink({
  latitude,
  longitude,
  query,
  children,
}) {
  const pinUrl = googleMapsPinUrl(latitude, longitude);
  const searchUrl = String(query || "").trim()
    ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(String(query).trim())}`
    : "";
  const url = pinUrl || searchUrl;
  if (!url) return null;
  const label = children || (pinUrl ? "Open pin in Google Maps" : "Search location in Google Maps");
  return <a href={url} target="_blank" rel="noopener noreferrer">{label}</a>;
}
