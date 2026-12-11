import L from "leaflet";
import { MapContainer, Marker, TileLayer } from "react-leaflet";
import "leaflet/dist/leaflet.css";

const reportPinIcon = L.divIcon({
  className: "location-map-pin",
  html: "<span></span>",
  iconSize: [24, 24],
  iconAnchor: [12, 24],
});

export default function ReportLocationMap({ latitude, longitude }) {
  const lat = Number(latitude);
  const lng = Number(longitude);
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
    return <div className="report-location-map-empty">The report's map pin is invalid.</div>;
  }

  return <section className="report-location-map" aria-label="Report location map">
    <div className="report-location-map-heading"><strong>Report location</strong><span>Map preview</span></div>
    <MapContainer center={[lat, lng]} zoom={17} minZoom={14} maxZoom={19} scrollWheelZoom={false}
      className="report-location-map-canvas">
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
      />
      <Marker position={[lat, lng]} icon={reportPinIcon} />
    </MapContainer>
  </section>;
}
