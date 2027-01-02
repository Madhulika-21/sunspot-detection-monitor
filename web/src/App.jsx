import { useEffect, useMemo, useState } from "react";
import { LineChart, Line, XAxis, YAxis, Tooltip, Legend, ResponsiveContainer, CartesianGrid, ReferenceArea, AreaChart, Area } from "recharts";
import { createPortal } from "react-dom";
import "./App.css";
import "./LiveObservation.css";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:5000";

const PAGES = [
  { id: "home", label: "Home" },
  { id: "purpose", label: "Purpose" },
  { id: "today", label: "Detection" },
  { id: "xray", label: "X-ray flux" },
  { id: "risk", label: "Risk guide" },
  { id: "archive", label: "Archive" },
  { id: "accuracy", label: "Analytics" },
  { id: "about", label: "About" },
];

// These percentages were reported by the project's original test analysis.
 // They are retrospective frequencies, not calibrated forecast probabilities.
const RISK = {
  low: { color: "var(--risk-low)", label: "LOW", chance: 16,
    headline: "Lower activity classification",
    description: "The observation was assigned to the lower category by this project's indicator. A low level does not rule out a later flare." },
  medium: { color: "var(--risk-medium)", label: "MEDIUM", chance: 33,
    headline: "Intermediate activity classification",
    description: "The observation was assigned to the middle category. The project combines detected sunspots with recent M- and X-class flare history." },
  high: { color: "var(--risk-high)", label: "HIGH", chance: 85,
    headline: "Higher activity classification",
    description: "The observation was assigned to the higher category. This is not an official alert or a prediction that a strong flare will occur." },
};

const SOURCES = {
  nasa: "https://science.nasa.gov/sun/sunspots/",
  noaa: "https://www.swpc.noaa.gov/",
  flares: "https://www.swpc.noaa.gov/phenomena/solar-flares-radio-blackouts",
  storms: "https://www.swpc.noaa.gov/phenomena/geomagnetic-storms",
  flux: "https://www.swpc.noaa.gov/products/goes-x-ray-flux",
  silso: "https://www.sidc.be/SILSO/aboutSILSO",
  eisn: "https://www.sidc.be/index.php/SILSO/eisninfo",
  helioviewer: "https://helioviewer.org/",
  hek: "https://www.lmsal.com/hek/",
};

function SourceLink({ href, children }) {
  return <a className="source-link" href={href} target="_blank" rel="noreferrer">{children}<span aria-hidden="true"> ↗</span></a>;
}

function PageHeading({ icon, title, children, aside }) {
  return <header className="page-heading">
    <div><span className="page-icon"><Icon name={icon} size={25}/></span><h2>{title}</h2>{children && <p>{children}</p>}</div>
    {aside && <div className="heading-aside">{aside}</div>}
  </header>;
}

function InfoNote({ children }) {
  return <aside className="science-note"><Icon name="about" size={22}/><div>{children}</div></aside>;
}

function ActivityPill({ level }) {
  const r = RISK[level];
  return <span className="activity-pill" style={{"--level": r?.color || "var(--mut)"}}><span aria-hidden="true"/>{r?.label || "Unavailable"}</span>;
}

function MetricCard({ icon, label, value, note, color }) {
  return <div className="card scientific-metric">
    <span className="icon-tile"><Icon name={icon} size={24}/></span>
    <div className="label">{label}</div><div className="num" style={color ? {color} : undefined}>{value}</div>
    {note && <p className="metric-note">{note}</p>}
  </div>;
}

function Workflow({ items }) {
  return <div className="workflow">{items.map(([icon,title,desc]) => <div className="workflow-step" key={title}>
    <span className="workflow-icon"><Icon name={icon} size={26}/></span><h4>{title}</h4><p>{desc}</p>
  </div>)}</div>;
}

const fmtDate = (d) => d ? new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "Not available";
const r0 = (x) => x == null || !Number.isFinite(Number(x)) ? "—" : Math.round(Number(x));
const CLASS_TICKS = { "-8": "A", "-7": "B", "-6": "C", "-5": "M", "-4": "X" };
const AXIS = "var(--axis)";
const GRID = "var(--grid)";
const TIP = { background: "var(--tipbg)", border: "1px solid var(--tipborder)", borderRadius: 8, color: "var(--tiptxt)" };

function useTheme() {
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem("theme") === "dark" ? "dark" : "light"; } catch { return "light"; }
  });
  useEffect(() => {
    try { localStorage.setItem("theme", theme); } catch { /* ignore */ }
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "light" ? "dark" : "light"))];
}

function usePage() {
  const read = () => window.location.hash.replace("#/", "");
  const [raw, setRaw] = useState(read());
  useEffect(() => {
    const on = () => setRaw(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const [route, query] = raw.split("?");
  const page = PAGES.some((p) => p.id === route) ? route : "home";
  const mode = new URLSearchParams(query || "").get("mode");
  const go = (id) => { window.location.hash = "#/" + id; window.scrollTo(0, 0); };
  return [page, go, mode];
}

function Water({ children, onClick, active = false, color, className = "" }) {
  return (
    <button type="button" aria-pressed={active || undefined} className={`water ${active ? "on" : ""} ${className}`}
            style={color ? { "--w": color } : undefined} onClick={onClick}>
      <span className="wave" />
      <span className="txt">{children}</span>
    </button>
  );
}

/* the backdrop: sky, stars, faint orbit lines and the edge of the Earth */
function Scene() {
  const stars = useMemo(() => Array.from({ length: 110 }, () => ({
    left: Math.random() * 100, top: Math.random() * 82,
    size: 1 + Math.random() * 2, delay: Math.random() * 5,
  })), []);
  return (
    <div className="scene" aria-hidden="true">
      <div className="sky day" />
      <div className="sky night" />
      <div className="nebula" />
      <div className="starfield">
        {stars.map((s, i) => (
          <i key={i} style={{ left: s.left + "%", top: s.top + "%", width: s.size, height: s.size, animationDelay: s.delay + "s" }} />
        ))}
      </div>
      <div className="arcs" />
      <div className="earth" />
    </div>
  );
}

function CountUp({ value }) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (value == null || !Number.isFinite(Number(value))) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setN(Math.round(Number(value))); return; }
    let raf, t0;
    const step = (t) => {
      t0 = t0 || t;
      const p = Math.min((t - t0) / 900, 1);
      setN(Math.round(value * p));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value]);
  return <>{value == null || !Number.isFinite(Number(value)) ? "—" : n}</>;
}

/* ---------- pages ---------- */

const ICONS = {
  home: "M3 10 12 3l9 7v10a1 1 0 0 1-1 1h-5v-8H9v8H4a1 1 0 0 1-1-1z",
  purpose: "M12 20V7M12 7C9 4 5 4 2 5v14c4-1 7 0 10 2 3-2 6-3 10-2V5c-3-1-7-1-10 2z",
  today: "M12 2v4M12 18v4M2 12h4M18 12h4M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
  xray: "M2 12h5l3-9 4 18 3-9h5",
  risk: "M12 22s8-4 8-12V5l-8-3-8 3v5c0 8 8 12 8 12zM9 12l2 2 4-4",
  archive: "M3 7l9-5 9 5-9 5zM3 12l9 5 9-5M3 17l9 5 9-5",
  accuracy: "M4 20v-6h4v6M10 20V9h4v11M16 20V3h4v17",
  about: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM12 11v6M12 7h.01",
  sun: "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10zM12 1v3M12 20v3M1 12h3M20 12h3M4 4l2 2M18 18l2 2M20 4l-2 2M6 18l-2 2",
  moon: "M20.9 13.5A9 9 0 0 1 10.5 3.1a9 9 0 1 0 10.4 10.4z",
  clock: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM12 6v6l4 2",
  arrow: "M4 12h15M13 6l6 6-6 6",
  expand: "M8 3H3v5M16 3h5v5M3 16v5h5M21 16v5h-5",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  reset: "M3 12a9 9 0 1 0 3-7M3 3v6h6",
  close: "M6 6l12 12M18 6 6 18",
  satellite: "M10 9l5 5-4 4-5-5zM3 4l4-2 5 5-4 4zM14 15l4-4 5 5-4 4zM15 4a6 6 0 0 1 5 5M17 1a9 9 0 0 1 6 6",
};
function Icon({ name, size = 20 }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={ICONS[name] || ICONS.sun}/></svg>;
}

function SunImage({ src, alt, className = "", ...props }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [src]);
  return src && !failed
    ? <img src={src} alt={alt} className={className} {...props} onError={() => setFailed(true)} />
    : <div className={"image-placeholder " + className}><Icon name="sun" size={34}/><span>Solar image unavailable</span></div>;
}

function PanelTitle({ icon, children, action }) {
  return <div className="panel-title"><div className="title-group"><span className="icon-tile"><Icon name={icon}/></span><h3>{children}</h3></div>{action}</div>;
}

function RiskScale({ level }) {
  const info = RISK[level];
  const position = { low: 16.67, medium: 50, high: 83.33 }[level];
  return <div className="risk-scale">
    <strong style={{color: info?.color || "var(--mut)"}}>{info?.label || "Unavailable"}</strong>
    <div className="risk-track">{info && <i style={{left: position + "%"}}/>}</div>
    <div className="risk-labels"><span>Low</span><span>Medium</span><span>High</span></div>
  </div>;
}

function ObservationViewer({ src, date, timestamp }) {
  const [zoom, setZoom] = useState(1);
  const [expanded, setExpanded] = useState(false);
  useEffect(() => { setZoom(1); setExpanded(false); }, [src]);
  useEffect(() => {
    if (!expanded) return;
    const close = (e) => { if (e.key === "Escape") setExpanded(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [expanded]);
  return <>
    <div className="observation-image">
      <SunImage key={src} src={src} alt={timestamp ? "Detected sunspots, HMI source time " + timestamp : date ? "Detected sunspots on " + date : "Solar observation"} className="observation-photo" style={{transform: `scale(${zoom})`}}/>
      {src && <div className="viewer-controls" aria-label="Image tools">
        <button type="button" aria-label="Zoom in" title="Zoom in" disabled={zoom >= 2.5} onClick={() => setZoom(z => Math.min(2.5, z + .25))}><Icon name="plus" size={18}/></button>
        <button type="button" aria-label="Zoom out" title="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(z => Math.max(1, z - .25))}><Icon name="minus" size={18}/></button>
        <button type="button" aria-label="Reset zoom" title="Reset zoom" onClick={() => setZoom(1)}><Icon name="reset" size={17}/></button>
        <button type="button" aria-label="Enlarge image" title="Enlarge image" onClick={() => setExpanded(true)}><Icon name="expand" size={17}/></button>
      </div>}
      <span className="image-caption"><Icon name="about" size={14}/> NASA SDO/HMI · {timestamp ? fullLiveTime(timestamp) : date ? fmtDate(date) : "No observation"}</span>
    </div>
    {expanded && createPortal(<div className="image-overlay" role="dialog" aria-modal="true" aria-label="Enlarged observation" onClick={() => setExpanded(false)}>
      <button type="button" autoFocus className="close-preview" aria-label="Close preview" onClick={() => setExpanded(false)}><Icon name="close" size={26}/></button>
      <SunImage src={src} alt="Enlarged detected sunspots" onClick={e => e.stopPropagation()}/>
    </div>, document.body)}
  </>;
}

// The live endpoint is a read-only snapshot: never run the detector from browser requests.
const liveTime = (value) => {
  if (!value || !Number.isFinite(Date.parse(value))) return "Not available";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Kolkata", day: "2-digit", month: "short",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(value)) + " IST";
};
const fullLiveTime = value => value && Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
}).format(new Date(value)) + " IST" : "Not available";
const imageForLive = observation => observation?.jpg ? `data:image/jpeg;base64,${observation.jpg}` : null;
const areaText = observation => Number.isFinite(observation?.area_frac) ? (100 * observation.area_frac).toFixed(3) + "%" : "—";
function liveAge(value, now) {
  if (!value || !Number.isFinite(Date.parse(value))) return null;
  return Math.max(0, Math.floor((now - Date.parse(value)) / 60000));
}

function useLiveObservation() {
  const [snapshot, setSnapshot] = useState(null);
  const [pending, setPending] = useState(true);
  const [problem, setProblem] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    let active = true;
    let controller = null;
    let busy = false;
    const reload = async () => {
      if (busy) return;
      busy = true;
      controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 18000);
      setPending(true);
      try {
        const r = await fetch(`${API}/api/live`, { cache: "no-store", signal: controller.signal });
        if (!r.ok) throw new Error("live");
        const data = await r.json();
        if (!data || !Object.prototype.hasOwnProperty.call(data, "observation")) throw new Error("invalid data");
        if (active) { setSnapshot(data); setProblem(""); }
      } catch {
        if (active) setProblem("Unable to read live data. Last displayed image is retained.");
      } finally {
        clearTimeout(timeout);
        busy = false;
        if (active) { setPending(false); setNow(Date.now()); }
      }
    };
    reload();
    const timer = setInterval(reload, 60000);
    return () => { active = false; clearInterval(timer); controller?.abort(); };
  }, [refreshKey]);
  return { snapshot, pending, problem, now, refresh: () => setRefreshKey(k => k + 1) };
}

function HomePage({ today, hist, manifest, go, error, dataLoading, liveFeed }) {
  const [selection, setSelection] = useState("live");
  const { snapshot, pending, problem, now, refresh } = liveFeed;
  const live = snapshot?.observation;
  const isLive = selection === "live";
  const age = liveAge(live?.observed_at, now);
  const checkAge = liveAge(snapshot?.last_check_at, now);
  const delayed = age != null && age >= 90;
  const checkFailed = !!problem || ["failed", "older_source"].includes(snapshot?.last_check_status);
  const checkStale = checkAge == null || checkAge >= 90;
  const liveStatus = !live
    ? (pending && !snapshot ? "Connecting…" : checkFailed ? "Feed unavailable" : "Awaiting first image")
    : checkFailed ? "Feed check failed"
    : delayed ? "Delayed source image"
    : checkStale ? "Check overdue"
    : "Recent source image";
  const ageText = age == null ? "—" : age < 60 ? age + " min" : Math.floor(age / 60) + " h " + (age % 60) + " min";
  const liveRecent = !!live && !delayed && !checkFailed && !checkStale;

  const [days, setDays] = useState(7);
  const archiveSamples = useMemo(() => [...manifest].filter(m => m?.date && m?.img).sort((a,b) => b.date.localeCompare(a.date)).slice(0,3), [manifest]);
  const recent = useMemo(() => [...new Map([...hist, ...(today ? [today] : [])].filter(d=>d?.date).map(d=>[d.date,d])).values()].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,3), [hist,today]);
  const chartData = useMemo(() => {
    const rows = [...hist].filter(r => r?.date).sort((a,b) => a.date.localeCompare(b.date));
    if (today?.date && !rows.some(r => r.date === today.date)) rows.push(today);
    rows.sort((a,b) => a.date.localeCompare(b.date));
    if (!rows.length) return [];
    const start = new Date(rows.at(-1).date + "T00:00:00Z");
    start.setUTCDate(start.getUTCDate() - days + 1);
    const cutoff = start.toISOString().slice(0,10);
    return rows.filter(r => r.date >= cutoff);
  }, [hist, today, days]);
  const example = !isLive && selection !== "latest" ? archiveSamples.find(m => m.date === selection) : null;
  const record = isLive ? live : example ? { ...example, sn_calibrated: example.calibrated, eisn: example.official } : today;
  const src = isLive ? (live?.jpg ? `data:image/jpeg;base64,${live.jpg}` : null) : example ? example.img : today?.date ? `${API}/api/image?d=${encodeURIComponent(today.date)}` : null;
  const todayRisk = RISK[today?.risk];
  const status = today ? "Latest observation" : dataLoading ? "Connecting…" : "No latest observation";
  return <div className="dashboard stagger">
    <section className="hero-banner compact-hero">
      <div className="hero-copy">
        <p className="kicker"><Icon name="satellite" size={17}/> SOLAR OBSERVATION & IMAGE ANALYSIS</p>
        <h1>Sunspot <span>Detection & Monitoring</span></h1>
        <p className="lead">Detect sunspots in the latest available NASA imagery and compare daily research observations.</p>
        <div className="btnrow">
          <Water className="primary-btn" onClick={() => go("today")}><Icon name="today"/> View latest detection <Icon name="arrow" size={17}/></Water>
          <Water onClick={() => go("xray")}><Icon name="xray"/> Explore solar activity</Water>
        </div>
      </div>
      <aside className="hero-status observation-summary">
        <div className="summary-head"><span className="summary-orbit"><Icon name="sun" size={28}/></span><div><b>Latest HMI source time</b><strong className="live-hero-time" title={live?.observed_at ? "Helioviewer source timestamp (UTC): " + live.observed_at : undefined}>{live ? liveTime(live.observed_at) : liveStatus}</strong></div></div>
        <div className="summary-meta"><span><b>Imagery</b><small>NASA SDO/HMI</small></span><span><b>Live feed</b><small className={liveRecent ? "live-fresh" : "live-caution"}>{liveStatus}</small></span></div>
      </aside>
    </section>
    {error && <p className="error" role="status">{error}</p>}
    <div className="dashboard-grid">
      <section className="panel source-panel">
        <PanelTitle icon="satellite">Solar observation</PanelTitle>
        <p className="small">Choose a live, daily, or archived observation.</p>
        <button className={"source-choice " + (isLive ? "selected" : "")} onClick={() => setSelection("live")} type="button" aria-pressed={isLive}>
          <span className="source-orb"><Icon name="sun" size={40}/></span>
          <b>Live detection</b>
          <span className="small">{live ? liveTime(live.observed_at) : liveStatus}</span>
          <span className="choice-label">{isLive ? "Selected observation" : "Select latest observation"}</span>
        </button>
        <button type="button" aria-pressed={selection === "latest"} onClick={() => setSelection("latest")} className={"live-daily-choice " + (selection === "latest" ? "selected" : "")}>
          <Icon name="today" size={18}/><span><b>Daily research</b><small>{today?.date ? fmtDate(today.date) : status}</small></span><Icon name="arrow" size={15}/>
        </button>
        <div className="section-rule"><span>Archived examples</span></div>
        <div className="sample-list">
          {archiveSamples.map(m => <button type="button" key={m.date} className={"sample " + (selection === m.date ? "selected" : "")} aria-pressed={selection === m.date} onClick={() => setSelection(m.date)} title={fmtDate(m.date)}>
            <SunImage src={m.img} alt={"Sun on " + m.date}/><small>{m.date.slice(5)}</small>
          </button>)}
          {!archiveSamples.length && <p className="small">No archive images available.</p>}
        </div>
        <button type="button" className="text-button" onClick={() => go("archive")}>Open archive <Icon name="arrow" size={16}/></button>
      </section>
      <section className="panel detection-panel">
        <PanelTitle icon="today" action={<span role="status" className={"result-status " + ((isLive ? !liveRecent : !record) ? "unavailable" : "")}><span className={"status-dot " + ((isLive ? !liveRecent : !record) ? "pending" : "")}/>{isLive ? liveStatus : record ? "Research record" : dataLoading ? "Loading" : "Unavailable"}</span>}>{isLive ? "Live detection" : example ? "Archived detection" : "Daily detection"}</PanelTitle>
        <div className="detection-content">
          <ObservationViewer src={src} date={record?.date} timestamp={isLive ? live?.observed_at : undefined}/>
          <div className="detection-metrics">
            <div className="metric"><span className="icon-tile"><Icon name="sun"/></span><div className="metric-data"><span>Sunspots detected</span><strong>{r0(record?.spots)}</strong></div></div>
            <div className="metric"><span className="icon-tile"><Icon name="today"/></span><div className="metric-data"><span>Sunspot groups</span><strong>{r0(record?.groups)}</strong></div></div>
            <div className="metric"><span className="icon-tile"><Icon name="accuracy"/></span><div className="metric-data"><span>{isLive ? "Spot area / analysis disk" : "Estimated sunspot number"}</span><strong>{isLive ? (live && Number.isFinite(live.area_frac) ? (100 * live.area_frac).toFixed(3) + "%" : "—") : r0(record?.sn_calibrated)}</strong></div></div>
          </div>
        </div>
        <div className="result-bottom">
          {isLive ? <>
            <div className="risk-card live-feed-card"><h4><Icon name="clock" size={18}/> Image freshness</h4>
              <strong className={liveRecent ? "live-fresh" : "live-caution"}>{ageText}</strong>
              <span className="small">{checkFailed ? "Check failed; retained data shown if available." : "Age of selected source image"}</span>
              <button type="button" className="text-button live-refresh" title="Read the latest saved record; does not trigger a new satellite download" onClick={refresh} disabled={pending}><Icon name="reset" size={16}/>{pending ? "Checking…" : "Refresh display"}</button>
            </div>
            <div className="insight-card live-insights"><h4><Icon name="archive" size={18}/> Observation details</h4>
              <div><span>Last source check</span><b>{liveTime(snapshot?.last_check_at)}</b></div>
              <div><span>Processed</span><b>{liveTime(live?.processed_at)}</b></div>
              <div><span>Collection interval</span><b>~30 min</b></div>
            </div>
          </> : <>
            <div className="risk-card"><h4><Icon name="xray" size={18}/> Project activity level</h4><RiskScale level={record?.risk}/></div>
            <div className="insight-card"><h4><Icon name="archive" size={18}/> Quick insights</h4><div><span>{example ? "SILSO reference" : "SILSO estimated number"}</span><b>{r0(record?.eisn)}</b></div><div><span>M/X flares, prior 24 h</span><b>{r0(record?.mx_prev24)}</b></div><div><span>Observation date</span><b>{fmtDate(record?.date)}</b></div></div>
          </>}
        </div>
        {isLive && problem && <p className="small live-error" role="status">{problem}</p>}
      </section>
      <aside className="dashboard-side">
        <section className="panel analytics-panel">
          <PanelTitle icon="accuracy" action={<select className="range-select" aria-label="Chart period" value={days} onChange={e => setDays(Number(e.target.value))}><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option></select>}>Solar activity analytics</PanelTitle>
          <p className="small chart-label">Daily detected count · standardized observations</p>
          <div className="dashboard-chart">
          {chartData.length ? <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{top:12,right:8,bottom:0,left:-20}}>
              <defs><linearGradient id="solarArea" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity={.45}/><stop offset="100%" stopColor="var(--accent)" stopOpacity={.02}/></linearGradient></defs>
              <CartesianGrid vertical={false} stroke={GRID} strokeDasharray="4 4"/>
              <XAxis dataKey="date" stroke={AXIS} tick={{fill:AXIS,fontSize:13}} tickFormatter={d => d.slice(5)} minTickGap={20} tickLine={false}/>
              <YAxis stroke={AXIS} tick={{fill:AXIS,fontSize:13}} allowDecimals={false} tickLine={false}/>
              <Tooltip contentStyle={TIP} labelFormatter={fmtDate} formatter={v => [v,"Detected sunspots"]}/>
              <Area type="linear" dataKey="spots" stroke="var(--c-mine)" strokeWidth={2.5} fill="url(#solarArea)" dot={chartData.length <= 10 ? {r:3,fill:"var(--accent)",stroke:"var(--c-mine)"} : false} activeDot={{r:6}} isAnimationActive/>
            </AreaChart>
          </ResponsiveContainer> : <div className="empty-state"><Icon name="accuracy" size={30}/><span>No history available</span></div>}
          </div>
        </section>
        <section className="panel recent-panel">
          <PanelTitle icon="clock" action={<button className="text-button" type="button" onClick={() => go("archive")}>View archive <Icon name="arrow" size={15}/></button>}>Daily observations</PanelTitle>
          {recent.length ? <div className="recent-list">{recent.map(row => <div key={row.date} className="recent-row">
            <SunImage src={`${API}/api/image?d=${encodeURIComponent(row.date)}`} alt="Solar observation"/>
            <div className="recent-detail"><b>{fmtDate(row.date)}</b><small>{r0(row.spots)} sunspots</small></div>
            <span className="risk-pill" style={{color: RISK[row.risk]?.color || "var(--mut)"}}>{RISK[row.risk]?.label || "Unknown"}</span>
          </div>)}</div> : <p className="small">Recent observations will appear here when available.</p>}
        </section>
      </aside>
    </div>
    <section className="daily-strip">
      <div><Icon name="sun" size={30}/><span><small>Latest daily research</small><b>{fmtDate(today?.date)}</b></span></div>
      <div><Icon name="today" size={25}/><span><small>Daily sunspot count</small><b><CountUp value={today?.spots}/></b></span></div>
      <div><Icon name="accuracy" size={25}/><span><small>Estimated sunspot number</small><b>{r0(today?.sn_calibrated)}</b></span></div>
      <div><Icon name="xray" size={25}/><span><small>Daily activity level</small><b className="risk-pill" style={{color: ({low:"#8aee89",medium:"#ffd474",high:"#ff8a84"})[today?.risk] || "#f7e5cc"}}>{todayRisk?.label || "—"}</b></span></div>
      <Water className="strip-button" onClick={() => go("today?mode=daily")}>View daily report <Icon name="arrow" size={18}/></Water>
    </section>
    <p className="dashboard-note">Near-real-time imagery depends on source availability. Daily activity indicator is experimental, not an official flare forecast. <button type="button" className="text-button" onClick={() => go("about")}>About the data <Icon name="arrow" size={14}/></button></p>
  </div>;
}



function PurposePage({ val, go }) {
  const stats = val.stats || {};
  const problems = [
    ["satellite", "Radio communications", "Strong flares can disrupt high-frequency (HF) radio signals on the sunlit side of Earth."],
    ["today", "Navigation", "Geomagnetic storms can disturb the ionosphere and reduce the accuracy of satellite navigation."],
    ["archive", "Spacecraft", "Energetic particles can affect spacecraft electronics. Geomagnetic storms can also increase atmospheric drag."],
    ["xray", "Power infrastructure", "Severe geomagnetic disturbances can induce currents in long conductors and affect electrical grids."],
  ];
  return <div className="stagger secondary-page">
    <PageHeading icon="purpose" title="Why monitor sunspots?">A student research system that makes solar observations easier to explore, compare and understand.</PageHeading>
    <section className="panel purpose-intro">
      <div>
        <PanelTitle icon="sun">The science behind the project</PanelTitle>
        <p className="lead">Sunspots are relatively cool, dark regions on the Sun’s visible surface, associated with concentrated magnetic fields. They help scientists track solar activity and identify magnetically active regions, where flares and other eruptions may occur.</p>
        <p className="small">This project uses automated image processing to detect and group visible sunspots in the latest available intraday images and standardized daily observations. The output is compared with the international sunspot number, alongside recent flare activity.</p>
        <SourceLink href={SOURCES.nasa}>NASA: Understanding sunspots</SourceLink>
      </div>
      <div className="purpose-objective">
        <span className="icon-tile"><Icon name="today" size={26}/></span>
        <h3>Research objective</h3>
        <p>Build an accessible, reproducible solar-monitoring workflow and evaluate its estimates against independent reference data.</p>
        <Water className="primary-btn" onClick={() => go("today")}>Explore detection <Icon name="arrow" size={18}/></Water>
      </div>
    </section>
    <section className="panel">
      <PanelTitle icon="xray">Why space weather matters</PanelTitle>
      <p className="section-description">Solar flares, energetic particles and geomagnetic storms are related but distinct phenomena. Their impacts depend on the type and severity of the event.</p>
      <div className="grid4 impact-grid">{problems.map(([ico,t,d]) => <article className="card impact-card" key={t}><span className="icon-tile"><Icon name={ico} size={25}/></span><h4>{t}</h4><p>{d}</p></article>)}</div>
      <div className="inline-sources"><SourceLink href={SOURCES.flares}>NOAA: Solar flares</SourceLink><SourceLink href={SOURCES.storms}>NOAA: Geomagnetic storms</SourceLink></div>
    </section>
    <section className="panel">
      <PanelTitle icon="archive">From observation to insight</PanelTitle>
      <Workflow items={[
        ["satellite","Acquire","Retrieve recent and standardized daily NASA SDO/HMI images."],
        ["today","Detect","Locate and group dark sunspots with OpenCV."],
        ["accuracy","Calibrate","Estimate the international-scale sunspot number."],
        ["xray","Monitor","Combine observations and prior flare records into an activity category."],
      ]}/>
    </section>
    <div className="split2">
      <section className="panel"><PanelTitle icon="purpose">Who can use it</PanelTitle><ul className="tips">
        <li>Students and educators exploring solar physics.</li><li>Amateur astronomers examining daily imagery.</li><li>Developers studying automated scientific data pipelines.</li>
      </ul></section>
      <section className="panel"><PanelTitle icon="accuracy">How it was evaluated</PanelTitle>
        <p>{stats.test_days != null && stats.correlation != null ? <>The calibrated OpenCV sunspot-number evaluation covers <strong>{stats.test_days} test days</strong>, with a correlation of <strong>{Number(stats.correlation).toFixed(2)}</strong> against the reference sunspot number.</> : "The analytics page displays validation statistics when the backend provides them."}</p>
        <Water onClick={() => go("accuracy")}>Review validation <Icon name="arrow" size={17}/></Water>
      </section>
    </div>
    <InfoNote><strong>Educational use only.</strong> This is an experimental activity indicator, not an operational flare forecast or safety advisory. Visit <SourceLink href={SOURCES.noaa}>NOAA SWPC</SourceLink> for official space-weather information.</InfoNote>
  </div>;
}

function DailyReport({ today, R }) {
  const date = today?.date;
  const src = date ? `${API}/api/image?d=${encodeURIComponent(date)}` : null;
  const sameDayRef = today?.eisn;
  return <div className="stagger secondary-page">
    <PageHeading icon="today" title="Standardized daily report" aside={<ActivityPill level={today?.risk}/>}> {date ? `Daily observation: ${fmtDate(date)} · nominal 17:30 IST (12:00 UTC) · NASA SDO/HMI` : "The latest processed observation is not currently available."}</PageHeading>
    <div className="detail-detection">
      <section className="panel observation-detail">
        <PanelTitle icon="today">Detected sunspots</PanelTitle>
        <ObservationViewer src={src} date={date} timestamp={today?.source_observed_at}/>
        <p className="small">Yellow boxes indicate candidate sunspots identified by the automated detector. The grayscale image is the observation used for detection.</p>
      </section>
      <div className="detection-detail-side">
        <div className="scientific-grid">
          <MetricCard icon="sun" label="Detected sunspots" value={<CountUp value={today?.spots}/>} note="Individual detections"/>
          <MetricCard icon="archive" label="Detected groups" value={<CountUp value={today?.groups}/>} note="Algorithm-defined groups"/>
          <MetricCard icon="accuracy" label="Estimated sunspot number" value={<CountUp value={today?.sn_calibrated}/>} note="Calibrated project estimate"/>
          <MetricCard icon="accuracy" label="SILSO estimated number" value={r0(sameDayRef)} note={sameDayRef != null ? (today.eisn_stations ? `${today.eisn_stations} stations · preliminary` : "Preliminary reference") : "No same-date reference available"}/>
        </div>
        <section className="panel detection-context">
          <PanelTitle icon="xray">Activity context</PanelTitle>
          <RiskScale level={today?.risk}/>
          <div className="context-row"><span>M- and X-class flares in preceding 24 h</span><strong>{r0(today?.mx_prev24)}</strong></div>
          <div className="context-row"><span>Observation date</span><strong>{fmtDate(date)}</strong></div>
          <p className="small">{R?.description || "Activity classification unavailable."}</p>
        </section>
      </div>
    </div>
    <InfoNote><strong>Count vs. sunspot number:</strong> the raw detected count is not the international sunspot number. The latter includes groups and scaling, and this system estimates it through calibration. SILSO's EISN is a preliminary daily estimate, not a finalized value. <SourceLink href={SOURCES.eisn}>About EISN</SourceLink></InfoNote>
  </div>;
}

function TodayPage({ today, R, liveFeed, mode, go }) {
  const {snapshot, pending, problem, now, refresh} = liveFeed;
  const live = snapshot?.observation;
  const daily = mode === "daily";
  const age = liveAge(live?.observed_at, now);
  const checkedAge = liveAge(snapshot?.last_check_at, now);
  const freshness = age == null ? "No image available" : age >= 90 ? "Delayed source image" : "Recent source image";
  const checkStatus = problem || snapshot?.last_check_status === "failed" ? "Source check failed" : checkedAge == null || checkedAge >= 90 ? "Source check overdue" : snapshot?.last_check_status === "older_source" ? "Older source rejected" : "Source check completed";
  return <>
    <div className="tabs observation-tabs" aria-label="Observation mode">
      <Water active={!daily} onClick={() => go("today")}>Latest observation</Water>
      <Water active={daily} onClick={() => go("today?mode=daily")}>Daily research report</Water>
    </div>
    {daily ? <DailyReport today={today} R={R}/> : <div className="stagger secondary-page">
      <PageHeading icon="today" title="Latest solar detection" aside={<Water onClick={refresh}><Icon name="reset" size={17}/>{pending ? "Checking…" : "Refresh display"}</Water>}>{fullLiveTime(live?.observed_at)} · NASA SDO/HMI · {freshness}</PageHeading>
      {problem && <p className="error" role="status">{problem}</p>}
      <div className="detail-detection">
        <section className="panel observation-detail">
          <PanelTitle icon="today">Detected sunspots</PanelTitle>
          <ObservationViewer src={imageForLive(live)} timestamp={live?.observed_at}/>
          <p className="small">Yellow boxes mark candidate sunspots identified by the OpenCV detector.</p>
        </section>
        <div className="detection-detail-side">
          <div className="scientific-grid">
            <MetricCard icon="sun" label="Detected sunspots" value={r0(live?.spots)}/>
            <MetricCard icon="archive" label="Detected groups" value={r0(live?.groups)}/>
            <MetricCard icon="accuracy" label="Spot area / analysis disk" value={areaText(live)}/>
            <MetricCard icon="clock" label="Image age" value={age == null ? "—" : age >= 60 ? Math.floor(age/60) + " h " + age%60 + " m" : age + " min"}/>
          </div>
          <section className="panel detection-context">
            <PanelTitle icon="clock">Observation details</PanelTitle>
            <div className="context-row"><span>Source check</span><strong>{checkStatus}</strong></div>
            <div className="context-row"><span>Last checked</span><strong>{fullLiveTime(snapshot?.last_check_at)}</strong></div>
            <div className="context-row"><span>Processed</span><strong>{fullLiveTime(live?.processed_at)}</strong></div>
            <div className="context-row"><span>Latest daily report</span><strong>{fmtDate(today?.date)}</strong></div>
            <Water onClick={() => go("today?mode=daily")}>Open daily report <Icon name="arrow" size={17}/></Water>
          </section>
        </div>
      </div>
      <InfoNote>Latest available source imagery is monitored separately from the standardized daily research series. Daily calibration and activity categories are shown only with their corresponding daily observations.</InfoNote>
    </div>}
  </>;
}

function XrayPage() {
  const [range, setRange] = useState("today");
  const [xray, setXray] = useState([]);
  const [flareFeed, setFlareFeed] = useState(null);
  const [fluxChecked, setFluxChecked] = useState(null);
  const [err, setErr] = useState("");
  const [flareErr, setFlareErr] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  useEffect(()=>{setXray([]);setFluxChecked(null);},[range]);
  useEffect(() => {
    let active = true, busy = false, controller;
    setErr("");
    const reload = async () => {
      if (busy) return;
      busy = true;
      controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 25000);
      const get = async path => {
        const r = await fetch(API + path, {signal: controller.signal, cache:"no-store"});
        if (!r.ok) throw Error(path);
        return r.json();
      };
      await Promise.allSettled([
        get(`/api/xray?range=${range}`).then(v => {
          if (!Array.isArray(v)) throw Error("Invalid readings");
          if (active) {setXray(v); setFluxChecked(new Date().toISOString()); setErr("");}
        }).catch(() => {if (active) setErr("X-ray refresh failed. Last displayed readings retained if available.");}),
        get("/api/flares/recent").then(v => {
          if (!Array.isArray(v?.rows)) throw Error("Invalid flare feed");
          if (active) {setFlareFeed(v); setFlareErr("");}
        }).catch(() => {if (active) setFlareErr("Flare refresh failed. Last displayed records retained if available.");})
      ]);
      clearTimeout(timeout); busy = false;
    };
    reload();
    const timer = setInterval(reload, 300000);
    return () => {active = false; clearInterval(timer); controller?.abort();};
  }, [range, refreshKey]);
  const flares = flareFeed?.rows || [];
  const tick = t => fullLiveTime(t).replace(/ [0-9]{4},? /, " ").replace(/:[0-9]{2} IST$/, "");
  const validFlux = xray.map(row => ({...row, flux: Number(row.flux) > 0 && Number.isFinite(Number(row.flux)) ? Number(row.flux) : null}));
  const bounds = validFlux.reduce(([min,max],row) => row.flux != null ? [Math.min(min,row.flux),Math.max(max,row.flux)] : [min,max], [1e-9,1e-3]);
  const fluxMin = Math.pow(10, Math.floor(Math.log10(bounds[0])));
  const fluxMax = Math.pow(10, Math.ceil(Math.log10(bounds[1])));
  return (
    <div className="stagger secondary-page">
      <PageHeading icon="xray" title="Solar X-ray flux" aside={<Water onClick={() => setRefreshKey(k=>k+1)}><Icon name="reset" size={17}/>Refresh feeds</Water>}>NOAA GOES satellite measurements. Flare classes A, B, C, M and X represent increasing soft X-ray peak flux.</PageHeading>
      <div className="tabs">
        {[["today", "Today"], ["1d", "Last 1 day"], ["3d", "Last 3 days"], ["7d", "Last 7 days"]].map(([k, name]) => (
          <Water key={k} active={range === k} onClick={() => setRange(k)}>{name}</Water>
        ))}
      </div>
      {err && <p className="error">{err}</p>}
      <div className="split32">
        <section className="panel">
          <PanelTitle icon="xray">X-ray flux over time</PanelTitle>
          <p className="chart-description">Soft X-ray flux (W/m²) · logarithmic scale · IST · <SourceLink href={SOURCES.flux}>NOAA GOES</SourceLink></p>
          <p className="small feed-status">Latest measurement: <strong>{fullLiveTime(xray.at(-1)?.t)}</strong> · Display checked: {fullLiveTime(fluxChecked)}</p>
          {!validFlux.some(row => row.flux != null) ? <div className="empty-state chart-empty">No X-ray flux measurements available.</div> : <ResponsiveContainer className="detail-chart" width="100%" height={325}>
            <LineChart data={validFlux}>
              <ReferenceArea y1={fluxMin} y2={1e-6} fill="#35d07f" fillOpacity={0.14} />
              <ReferenceArea y1={1e-6} y2={1e-5} fill="#ffe14d" fillOpacity={0.16} />
              <ReferenceArea y1={1e-5} y2={1e-4} fill="#ffb02e" fillOpacity={0.2} />
              <ReferenceArea y1={1e-4} y2={fluxMax} fill="#ff4d4d" fillOpacity={0.2} />
              <CartesianGrid stroke={GRID} />
              <XAxis dataKey="t" tickFormatter={tick} minTickGap={50} stroke={AXIS} tick={{ fill: AXIS }} />
              <YAxis scale="log" domain={[fluxMin, fluxMax]} allowDataOverflow ticks={[1e-8, 1e-7, 1e-6, 1e-5, 1e-4]}
                     tickFormatter={(v) => CLASS_TICKS[String(Math.round(Math.log10(v)))] || ""} stroke={AXIS} tick={{ fill: AXIS }} />
              <Tooltip contentStyle={TIP} labelFormatter={fullLiveTime}
                       formatter={(v) => [Number(v).toExponential(2) + " W/m²", "X-ray flux"]} />
              <Line dataKey="flux" dot={false} stroke="var(--c-xray)" strokeWidth={1.8} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>}
          <div className="chips">
            <span className="chip"><i style={{ background: "#35d07f" }} />A-B weak</span>
            <span className="chip"><i style={{ background: "#ffe14d" }} />C small</span>
            <span className="chip"><i style={{ background: "#ffb02e" }} />M strong</span>
            <span className="chip"><i style={{ background: "#ff4d4d" }} />X strongest</span>
          </div>
        </section>
        <section className="panel">
          <PanelTitle icon="clock">Recent reported flares</PanelTitle>
          <p className="small feed-status">{flareFeed?.status === "ok" ? "NOAA feed checked: " + fullLiveTime(flareFeed.checked_at) : flareFeed ? "NOAA unavailable · saved records shown" : "Checking NOAA feed…"}</p>
          {flareErr && <p className="small live-error">{flareErr}</p>}
          <table>
            <thead><tr><th>Start (IST)</th><th>Class</th></tr></thead>
            <tbody>
              {!flares.length && <tr><td colSpan={2}>{flareFeed?.status === "ok" ? "No reported events in the feed." : "No flare records available."}</td></tr>}
              {flares.slice(0, 7).map((f, i) => (
                <tr key={i}><td>{fullLiveTime(f.begin_time)}</td><td>{f.max_class}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </div>
  );
}

function RiskPage({ manifest }) {
  const [level, setLevel] = useState("high");
  const [exIdx, setExIdx] = useState(0);
  const examples = manifest.filter(m => m.risk === level);
  const ex = examples.length ? examples[exIdx % examples.length] : null;
  const RL = RISK[level];
  const next = ex?.next_flare;
  const outcome = next === true || next === 1 ? "M/X flare recorded" : next === false || next === 0 ? "No M/X flare recorded" : "Outcome unavailable";
  return <div className="stagger secondary-page">
    <PageHeading icon="risk" title="Understanding activity levels">Explore the project's classifications and compare them with historical observations. These are not NOAA warning levels.</PageHeading>
    <div className="level-options">{Object.entries(RISK).map(([key,info]) =>
      <button type="button" key={key} className={"level-option " + (level === key ? "selected" : "")} aria-pressed={level === key} style={{"--level":info.color}} onClick={() => {setLevel(key);setExIdx(0);}}>
        <ActivityPill level={key}/><strong>{info.headline}</strong><span>Historical examples <Icon name="arrow" size={16}/></span>
      </button>)}</div>
    <div className="detail-detection">
      <section className="panel observation-detail">
        <PanelTitle icon="today">Historical example</PanelTitle>
        <ObservationViewer src={ex?.img} date={ex?.date}/>
        <div className="example-controls"><span>{ex ? `Example ${exIdx % examples.length + 1} of ${examples.length}` : "No examples available"}</span>{examples.length > 1 && <Water onClick={() => setExIdx(i=>i+1)}>Next example <Icon name="arrow" size={17}/></Water>}</div>
      </section>
      <div className="detection-detail-side">
        <section className="panel">
          <PanelTitle icon="risk">{RL.headline}</PanelTitle>
          <RiskScale level={level}/><p className="lead">{RL.description}</p>
          <div className="context-row"><span>Detected spots / groups</span><b>{r0(ex?.spots)} / {r0(ex?.groups)}</b></div>
          <div className="context-row"><span>M/X flares, prior 24 h</span><b>{r0(ex?.mx_prev24)}</b></div>
          <div className="context-row"><span>Following 24 h (historical)</span><b>{outcome}</b></div>
        </section>
        <section className="panel historical-result">
          <PanelTitle icon="accuracy">Reported test-set finding</PanelTitle>
          <div className="historical-value" style={{color:RL.color}}>{RL.chance}%</div>
          <p>Reported share of test days in this category followed by an M- or X-class flare within 24 hours.</p>
          <p className="small">{level === "high" ? "Only 13 test days were classified high; the sample is small. " : ""}This retrospective frequency is not a validated forecast probability for a future day.</p>
        </section>
      </div>
    </div>
    <InfoNote>For current forecasts, alerts and sector-specific guidance, consult <SourceLink href={SOURCES.noaa}>NOAA Space Weather Prediction Center</SourceLink>.</InfoNote>
  </div>;
}

function ArchivePage({ manifest, archive, liveFeed }) {
  const [selected, setSelected] = useState("current");
  const [playing, setPlaying] = useState(false);
  const live = liveFeed.snapshot?.observation;
  const rows = useMemo(() => {
    const daily = archive.map(r => {
      const alt = !r.has_image && r.reprocessed_observation;
      if (alt) return {
        ...alt, date:r.date, key:"daily-"+r.date, kind:"Reprocessed observation",
        img:`${API}/api/archive/reprocessed-image?d=${encodeURIComponent(r.date)}`,
        timestamp:alt.source_observed_at, original:r, reprocessed:true
      };
      return {...r, key:"daily-"+r.date, kind:"Daily research", img:r.has_image ? `${API}/api/image?d=${encodeURIComponent(r.date)}` : null, calibrated:r.sn_calibrated, official:r.eisn, timestamp:r.source_observed_at};
    });
    const dailyDates = new Set(daily.map(r=>r.date));
    const old = manifest.filter(r=>r.date && !dailyDates.has(r.date)).map(r=>({...r, key:"sample-"+r.date, kind:"Historical research"}));
    return [...old,...daily].sort((a,b)=>a.date.localeCompare(b.date));
  }, [manifest, archive]);
  const current = live ? {...live, key:"current", kind:"Latest observation", img:imageForLive(live), timestamp:live.observed_at} : null;
  const list = [...rows, {key:"current", kind:"Latest observation"}];
  const pos = Math.max(0,list.findIndex(r=>r.key===selected));
  const isLive = selected === "current";
  const cur = isLive ? current : rows.find(r=>r.key===selected);
  useEffect(() => {
    if (!playing || !rows.length) return;
    const id = setInterval(()=>setSelected(key => {
      const i = rows.findIndex(r => r.key===key);
      return rows[(i+1)%rows.length].key;
    }),1000);
    return ()=>clearInterval(id);
  },[playing, rows]);
  const pick = key=>{setPlaying(false);setSelected(key);};
  return <div className="stagger secondary-page">
    <PageHeading icon="archive" title="Solar observation archive" aside={<span className="archive-count">{rows.length} historical dates</span>}>View the latest observation or explore date-specific daily and historical results.</PageHeading>
    <div className="tabs"><Water active={isLive} onClick={()=>pick("current")}>Latest observation</Water><Water active={!isLive} onClick={()=>pick(rows.at(-1)?.key || "current")}>Historical archive</Water></div>
    <div className="detail-detection">
      <section className="panel observation-detail">
        <PanelTitle icon="today">{cur?.kind || "Latest observation"}</PanelTitle>
        <ObservationViewer src={cur?.img} date={cur?.date} timestamp={cur?.timestamp}/>
        <p className="small">{cur?.timestamp ? fullLiveTime(cur.timestamp) : cur?.date ? fmtDate(cur.date) : "No observation available yet."}{cur && !cur.img ? " · Image was not saved for this record." : ""}</p>
        {cur?.reprocessed && <p className="small">Reprocessed HMI image with its own measurements. The original daily picture could not be recovered; this is a separate observation, not a replacement for the stored daily result.</p>}
        {cur?.image_recovery && <p className="small">Recovered image · Detector measurements match the saved daily record. {cur.image_recovery.method === "local_raw" ? "Reprocessed from a local file; exact source time not recorded." : cur.image_recovery.source_identity_verified ? "Original source ID and time verified." : "Reprocessed from HMI at " + fullLiveTime(cur.image_recovery.source_observed_at) + "; exact original source identity not recorded."}</p>}
      </section>
      <div className="detection-detail-side">
        <section className="panel archive-control">
          <PanelTitle icon="clock">Observation timeline</PanelTitle>
          <div className="archive-header"><div><small>{cur?.kind || "Latest observation"}</small><h3>{cur?.timestamp ? fullLiveTime(cur.timestamp) : fmtDate(cur?.date)}</h3></div>{!isLive && !cur?.reprocessed && <ActivityPill level={cur?.risk}/>}</div>
          <label className="small" htmlFor="archive-select">Select observation</label>
          <select id="archive-select" className="range-select archive-select" value={selected} onChange={e=>pick(e.target.value)}>
            <option value="current">Latest available observation</option>
            {[...rows].reverse().map(r=><option key={r.key} value={r.key}>{fmtDate(r.date)} · {r.kind}{!r.img ? " (image unavailable)" : ""}</option>)}
          </select>
          {!!rows.length && <>
          <div className="controls"><Water className="primary-btn" active={playing} onClick={()=>{if (!playing && isLive) setSelected(rows[0].key);setPlaying(v=>!v);}}>{playing?"Pause":"Play history"}</Water><input aria-label="Archive observation" type="range" min="0" max={list.length-1} value={pos} onChange={e=>pick(list[Number(e.target.value)].key)}/></div>
          <div className="timeline-caption"><span>{isLive?"Latest source":`Record ${pos+1} of ${rows.length}`}</span><span>Choose a date</span></div>
          <div className="strip archive-strip">{list.map(r=><button key={r.key} type="button" title={r.key==="current"?"Latest observation":fmtDate(r.date)+" · "+r.kind} aria-label={r.key==="current"?"Latest observation":fmtDate(r.date)} className={r.key===selected?"on":""} aria-pressed={r.key===selected} style={{background:r.key==="current"?"var(--accent)":RISK[r.risk]?.color || "var(--mut)"}} onClick={()=>pick(r.key)}/>)}</div>
          </>}
        </section>
        <div className="scientific-grid">
          <MetricCard icon="sun" label="Detected sunspots" value={r0(cur?.spots)}/>
          <MetricCard icon="archive" label="Detected groups" value={r0(cur?.groups)}/>
          {isLive || cur?.reprocessed ? <MetricCard icon="accuracy" label="Spot area / analysis disk" value={areaText(cur)}/> : <>
          <MetricCard icon="accuracy" label="Estimated sunspot number" value={r0(cur?.calibrated)}/>
          <MetricCard icon="accuracy" label="SILSO reference" value={r0(cur?.official)}/></>}
        </div>
        {cur?.reprocessed && <section className="panel">
          <PanelTitle icon="archive">Original daily research (unchanged)</PanelTitle>
          <p className="small">Recorded spots: <strong>{r0(cur.original?.spots)}</strong> · Groups: <strong>{r0(cur.original?.groups)}</strong> · Estimated sunspot number: <strong>{r0(cur.original?.sn_calibrated)}</strong></p>
          <p className="small">Original activity classification: <ActivityPill level={cur.original?.risk}/></p>
          <p className="small">These values belong to the original daily analysis, not the reprocessed image above. Analytics continue to use the original daily series.</p>
        </section>}
      </div>
    </div>
    <InfoNote>Latest observation follows the current source feed. Historical daily reports retain their own counts, dates and images. When the original image is unavailable, a separately labelled reprocessed observation may be shown with its own detector measurements.</InfoNote>
  </div>;
}

function AccuracyPage({ val, hist }) {
  const test = (val.rows || []).filter((r) => r.date >= "2026-01-01");
  const s = val.stats || {};
  return (
    <div className="stagger secondary-page">
      <PageHeading icon="accuracy" title="Model validation & analytics">Compare calibrated OpenCV estimates with the SILSO reference and examine their statistical agreement.</PageHeading>
      <div className="validation-grid">
        <MetricCard icon="clock" label="Sunspot-number test days" value={r0(s.test_days)} note="Held-out evaluation period"/>
        <MetricCard icon="accuracy" label="Correlation coefficient" value={s.correlation != null ? Number(s.correlation).toFixed(2) : "—"} note="Measures association, not percent accuracy"/>
        <MetricCard icon="today" label="Mean absolute error" value={r0(s.mean_abs_error)} note="Average absolute difference in sunspot-number units"/>
      </div>
      <div className="split32">
        <section className="panel">
          <PanelTitle icon="accuracy">Historical validation</PanelTitle>
          <p className="chart-description">Calibrated OpenCV estimates · held-out daily observations</p>
          <ResponsiveContainer width="100%" height={310}>
            <LineChart data={test}>
              <CartesianGrid stroke={GRID} />
              <XAxis dataKey="date" minTickGap={40} stroke={AXIS} tick={{ fill: AXIS }} />
              <YAxis stroke={AXIS} tick={{ fill: AXIS }} />
              <Tooltip contentStyle={TIP} />
              <Legend />
              <Line dataKey="sn" name="Official (SILSO)" stroke="var(--c-off)" strokeWidth={1.8} dot={false} />
              <Line dataKey="sn_calibrated" name="Project estimate" stroke="var(--c-mine)" strokeWidth={1.8} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </section>
        <section className="panel">
          <PanelTitle icon="clock">Daily monitoring history</PanelTitle><p className="chart-description">Project estimates and recorded preliminary EISN values</p>
          <ResponsiveContainer width="100%" height={310}>
            <LineChart data={hist}>
              <CartesianGrid stroke={GRID} />
              <XAxis dataKey="date" stroke={AXIS} tick={{ fill: AXIS }} />
              <YAxis stroke={AXIS} tick={{ fill: AXIS }} />
              <Tooltip contentStyle={TIP} />
              <Legend />
              <Line dataKey="sn_calibrated" name="Project estimate" stroke="var(--c-mine)" strokeWidth={1.8} />
              <Line dataKey="eisn" name="SILSO EISN" stroke="var(--c-off)" strokeWidth={1.8} />
            </LineChart>
          </ResponsiveContainer>
        </section>
      </div>
      <InfoNote><strong>Interpretation:</strong> a correlation near 1 reflects a strong positive association, not an accuracy percentage. Mean absolute error describes the size of typical discrepancies. EISN values are preliminary and can later change. <SourceLink href={SOURCES.silso}>About SILSO</SourceLink></InfoNote>
    </div>
  );
}

function AboutPage() {
  return <div className="stagger secondary-page">
    <PageHeading icon="about" title="About Sunspot Monitor">An experimental student research project combining solar imagery, image processing and scientific data analysis.</PageHeading>
    <section className="panel">
      <PanelTitle icon="archive">System architecture</PanelTitle>
      <Workflow items={[
        ["satellite","Data acquisition","Latest available and standardized daily SDO/HMI images, with NOAA flare records."],
        ["today","Image processing","OpenCV detects and groups candidate sunspots."],
        ["accuracy","Analysis","Calibrate the count and assign an activity category."],
        ["archive","Storage & API","MongoDB Atlas stores results; Flask serves them to React."],
      ]}/>
      <p className="small">The documented pipeline uses GitHub Actions for scheduled execution, linear calibration to estimate the sunspot number and logistic regression for the activity indicator. OpenCV currently provides the latest and daily detections. YOLOv8 is a separately evaluated research model; detector-specific metrics must be reported separately.</p>
    </section>
    <div className="split2">
      <section className="panel"><PanelTitle icon="risk">Methodology & data quality</PanelTitle><ul className="tips">
        <li>Image resolution, contrast and grouping errors can affect detections, especially for very small spots.</li>
        <li>The calculated sunspot number is an estimate, not a replacement for SILSO’s reference record.</li>
        <li>High-activity results should be interpreted in light of the smaller high-category evaluation sample (13 days reported).</li>
        <li>The derived activity category is not a validated operational forecast or an official space-weather warning.</li>
      </ul></section>
      <section className="panel"><PanelTitle icon="today">Technology stack</PanelTitle><div className="tech-tags">{["Python","OpenCV","scikit-learn","Flask","React","Recharts","MongoDB Atlas","GitHub Actions","PyTorch / YOLOv8 (evaluated)"].map(name=><span key={name}>{name}</span>)}</div><p className="small">The interface reads the existing API; the scientific processing stays in the backend.</p></section>
    </div>
    <section className="panel"><PanelTitle icon="purpose">Data sources & acknowledgements</PanelTitle>
      <div className="source-grid">
        <div><strong>NASA Solar Dynamics Observatory</strong><p>HMI solar observations; imagery accessed through Helioviewer.</p><SourceLink href={SOURCES.nasa}>NASA</SourceLink> · <SourceLink href={SOURCES.helioviewer}>Helioviewer</SourceLink></div>
        <div><strong>NOAA Space Weather Prediction Center</strong><p>GOES X-ray flux and official space-weather information.</p><SourceLink href={SOURCES.flux}>GOES X-ray flux</SourceLink></div>
        <div><strong>Heliophysics Event Knowledgebase</strong><p>Solar flare event records used by the project.</p><SourceLink href={SOURCES.hek}>HEK</SourceLink></div>
        <div><strong>WDC–SILSO, Royal Observatory of Belgium</strong><p>International sunspot number and preliminary EISN.</p><SourceLink href={SOURCES.silso}>SILSO</SourceLink></div>
      </div>
    </section>
    <InfoNote>For official solar alerts and forecasts, use <SourceLink href={SOURCES.noaa}>NOAA SWPC</SourceLink>. This website is an educational research dashboard, not a safety-critical service.</InfoNote>
  </div>;
}

/* ---------- app ---------- */

export default function App() {
  const [page, go, mode] = usePage();
  const liveFeed = useLiveObservation();
  const [theme, toggleTheme] = useTheme();
  const [flash, setFlash] = useState(0);
  const [today, setToday] = useState(null);
  const [hist, setHist] = useState([]);
  const [val, setVal] = useState({ rows: [], stats: {} });
  const [archive, setArchive] = useState([]);
  const [manifest, setManifest] = useState([]);
  const [error, setError] = useState("");
  const [dataLoading, setDataLoading] = useState(true);

  const switchTheme = () => { setFlash((f) => f + 1); toggleTheme(); };

  useEffect(() => {
    const get = (p) => fetch(`${API}${p}`).then((r) => {
      if (!r.ok) throw new Error(p);
      return r.json();
    });
    const requests = [
      ["/api/today", v => setToday(v?.date ? v : null)],
      ["/api/history?days=120", v => setHist(Array.isArray(v) ? v : [])],
      ["/api/validation", v => setVal({ rows: Array.isArray(v?.rows) ? v.rows : [], stats: v?.stats || {} })],
      ["/api/archive", v => setArchive(Array.isArray(v) ? v : [])],
    ];
    let active = true;
    let busy = false;
    const loadResearch = async () => {
      if (busy) return;
      busy = true;
      const results = await Promise.allSettled(requests.map(([path, assign]) => get(path).then(v => { if (active) assign(v); })));
      if (active) {
        setError(results.some(result => result.status === "rejected") ? "Some daily research data could not be loaded. Existing records are retained when available." : "");
        setDataLoading(false);
      }
      busy = false;
    };
    loadResearch();
    const researchTimer = setInterval(loadResearch, 300000);
    fetch("/sun/manifest.json").then(r => {
      if (!r.ok) throw new Error("manifest");
      return r.json();
    }).then(v => { if (active) setManifest(Array.isArray(v) ? v : []); }).catch(() => {});
    return () => { active = false; clearInterval(researchTimer); };
  }, []);

  const R = today && RISK[today.risk] ? RISK[today.risk] : null;


  let view;
  if (page === "home") view = <HomePage today={today} hist={hist} manifest={manifest} go={go} error={error} dataLoading={dataLoading} liveFeed={liveFeed} />;
  else if (page === "purpose") view = <PurposePage val={val} go={go} />;
  else if (page === "today") view = <TodayPage today={today} R={R} liveFeed={liveFeed} mode={mode} go={go} />;
  else if (page === "xray") view = <XrayPage />;
  else if (page === "risk") view = <RiskPage manifest={manifest} />;
  else if (page === "archive") view = <ArchivePage manifest={manifest} archive={archive} liveFeed={liveFeed} />;
  else if (page === "accuracy") view = <AccuracyPage val={val} hist={hist} />;
  else view = <AboutPage />;

  return (
    <div className="shell">
      <Scene />
      <header className="nav">
        <a className="brand" href="#/home"><span className="mini-sun"><Icon name="sun" size={27}/></span><span>Sunspot <b>Monitor</b><small>Solar observation system</small></span></a>
        <nav aria-label="Main navigation">
          {PAGES.map(p => <a key={p.id} href={"#/" + p.id} aria-current={page === p.id ? "page" : undefined} className={"nav-link " + (page === p.id ? "on" : "")} onClick={() => window.scrollTo(0,0)}><Icon name={p.id} size={17}/>{p.label}</a>)}
        </nav>
        <button type="button" className="theme-toggle" onClick={switchTheme} aria-label={"Switch to " + (theme === "light" ? "dark" : "light") + " theme"} title="Switch theme"><span className={theme === "light" ? "active" : ""}><Icon name="sun" size={19}/></span><span className={theme === "dark" ? "active" : ""}><Icon name="moon" size={19}/></span></button>
      </header>
      <main className="stage">
        <div key={page} className={"pagewrap " + (page === "home" ? "dashboard-wrap" : "detail-wrap")}>{page !== "home" && error && <p className="error" role="status">{error}</p>}{view}</div>
      </main>
      <div key={flash} className={"flash" + (flash ? " go" : "")} aria-hidden="true" />
    </div>
  );
}