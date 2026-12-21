import "leaflet/dist/leaflet.css";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from "react-leaflet";
import { STATE_COLOR, type LineState, type NetworkLine } from "../api";

interface Props {
  network: NetworkLine[];
  states: Record<string, { state: LineState; reason?: string }>;
  selected: string | null;
  onSelect: (lineRef: string) => void;
  skippedStops: Set<string>;
}

/** Carte du réseau : tracé réel (GTFS) coloré par l'état calculé par Flink. */
export function NetworkMap({ network, states, selected, onSelect, skippedStops }: Props) {
  return (
    <MapContainer center={[48.8566, 2.3522]} zoom={11} className="map" preferCanvas scrollWheelZoom={false}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {network.map((line) => {
        const st = states[line.line_ref]?.state ?? "normal";
        const degraded = st !== "normal";
        const color = degraded ? STATE_COLOR[st] : line.color ? `#${line.color}` : "#555";
        return (
          <Polyline
            key={line.line_ref}
            positions={line.stops.map((s) => [s.lat, s.lon] as [number, number])}
            pathOptions={{ color, weight: selected === line.line_ref ? 8 : degraded ? 6 : 3, opacity: degraded || selected === line.line_ref ? 1 : 0.6, dashArray: st === "interrompu" ? "8 6" : undefined }}
            eventHandlers={{ click: () => onSelect(line.line_ref) }}
          >
            <Tooltip sticky>{line.name} — {st}{states[line.line_ref]?.reason ? ` (${states[line.line_ref]?.reason})` : ""}</Tooltip>
          </Polyline>
        );
      })}
      {network.flatMap((line) =>
        line.stops.filter((s) => skippedStops.has(s.stop_id)).map((s) => (
          <CircleMarker key={`${line.line_ref}-${s.stop_id}`} center={[s.lat, s.lon]} radius={7}
                        pathOptions={{ color: STATE_COLOR.interrompu, fillOpacity: 0.9 }}>
            <Tooltip>{s.name} : non desservi ({line.name})</Tooltip>
          </CircleMarker>
        )),
      )}
    </MapContainer>
  );
}
