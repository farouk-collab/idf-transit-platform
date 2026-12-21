import { useCallback, useEffect, useState } from "react";
import { get, lineLabel, type Disruption, type Line, type LineState, type NetworkLine } from "./api";
import { Analytics, type Detection, type Impact, type Punct } from "./components/Analytics";
import { DeclareForm } from "./components/DeclareForm";
import { DisruptionsFeed } from "./components/DisruptionsFeed";
import { LinesPanel } from "./components/LinesPanel";
import { NetworkMap } from "./components/NetworkMap";
import { useLive, type LiveMessage } from "./live";

import { applyLive, type States } from "./state";

export default function App() {
  const [lines, setLines] = useState<Line[]>([]);
  const [network, setNetwork] = useState<NetworkLine[]>([]);
  const [states, setStates] = useState<States>({});
  const [feed, setFeed] = useState<Disruption[]>([]);
  const [skipped, setSkipped] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [impact, setImpact] = useState<Impact[]>([]);
  const [detection, setDetection] = useState<Detection[]>([]);
  const [punct, setPunct] = useState<Punct[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    Promise.all([
      get<Line[]>("/lines"), get<NetworkLine[]>("/network"), get<Disruption[]>("/disruptions?limit=40"),
      get<Impact[]>("/disruptions/impact"), get<Detection[]>("/disruptions/detection"),
    ]).then(([l, n, d, i, det]) => {
      setLines(l.filter((x) => x.mode !== "rail" || x.short_name !== "TER"));
      setNetwork(n); setFeed(d); setImpact(i); setDetection(det);
      setStates(Object.fromEntries(l.filter((x) => x.state).map((x) => [x.line_ref, { state: x.state as LineState, reason: x.reason ?? undefined }])));
      setError(null);
    }).catch((e) => {
      // Réessaie automatiquement (API en cours de démarrage, réseau instable…).
      setError(`API injoignable (${e}) — nouvel essai dans 5 s`);
      setTimeout(() => setAttempt((a) => a + 1), 5000);
    });
  }, [attempt]);

  useEffect(() => {
    if (selected) get<Punct[]>(`/lines/${selected}/punctuality?hours=24`).then(setPunct).catch(() => setPunct([]));
  }, [selected]);

  const onLive = useCallback((m: LiveMessage) => {
    setStates((s) => applyLive(s, m));
    if (m.type === "disruption") setFeed((f) => [m.data as Disruption, ...f].slice(0, 100));
    if (m.type === "stop_alert") setSkipped((s) => new Set(s).add(m.data.stop_id));
  }, []);
  const connected = useLive(onLive);
  const selectedLine = lines.find((l) => l.line_ref === selected);

  return (
    <div className="app">
      <header>
        <h1>IDF Transit <span>console d'exploitation</span></h1>
        <span className={connected ? "live on" : "live"}>{connected ? "● en direct" : "○ hors ligne"}</span>
      </header>
      {error && <p className="error banner">{error}</p>}
      <main>
        <NetworkMap network={network} states={states} selected={selected} onSelect={setSelected} skippedStops={skipped} />
        <aside>
          <LinesPanel lines={lines} states={states} selected={selected} onSelect={setSelected} />
          <DisruptionsFeed items={feed} />
        </aside>
      </main>
      <footer>
        <Analytics impact={impact} detection={detection} punctuality={punct} lineName={selectedLine ? lineLabel(selectedLine) : null} />
        <DeclareForm lines={lines} />
      </footer>
      <p className="credit">IDF Transit Platform · Ayinde Farouk SALAMI</p>
    </div>
  );
}
