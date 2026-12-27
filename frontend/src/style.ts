// Copyright 2026 - Foobucket

/** Use Home Assistant colors in light, dark and custom themes. */
export const style = `
:host {
  display: block;
  color: var(--text);
  font: var(--ha-font-body-medium, 400 15px/1.5 system-ui, sans-serif);
  --text: var(--primary-text-color, #183339);
  --surface: var(--card-background-color, #fff);
  --soft: color-mix(
    in srgb,
    var(--secondary-text-color, #536468) 75%,
    var(--text)
  );
  --accent: var(--primary-color, #076e6e);
  --line: var(--divider-color, #d1ddda);
  --wash: color-mix(in srgb, var(--accent) 8%, var(--surface));
  overflow-wrap: anywhere;
}
* {
  box-sizing: border-box;
}
h1,
h2,
h3,
p {
  margin: 0 0 10px;
}
h1 {
  font-size: 1.75rem;
  font-weight: 600;
  letter-spacing: -0.025em;
}
h2 {
  font-size: 1.22rem;
}
h3 {
  font-size: 1rem;
}
.note,
small {
  color: var(--soft);
  font-size: 0.89rem;
}
.status:not(:empty) {
  background: var(--wash);
  border-inline-start: 3px solid var(--accent);
  padding: 12px;
  margin: 10px 0;
  border-radius: 6px;
}
.wrap {
  height: 100%;
  overflow: auto;
  min-height: 0;
}
.main {
  max-width: 1080px;
  margin: auto;
  padding: 16px 18px 60px;
}
.bar {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--app-header-text-color, #fff);
  background: var(--app-header-background-color, #114851);
  min-height: 56px;
  padding: 0 14px;
  font-size: 1.15rem;
}
.banner {
  overflow: hidden;
  color: white;
  padding: 25px;
  border-radius: 18px;
  background: linear-gradient(107deg, #10323d 35%, #155859 75%, #296c61);
  margin: 0 0 12px;
}
.banner small {
  color: #ffdd9e;
  text-transform: uppercase;
  font-weight: 650;
  letter-spacing: 0.11em;
  font-size: 0.7rem;
}
.banner p {
  margin: 0;
  max-width: 62ch;
  color: #e7f0f0;
}
.banner h1 {
  margin: 6px 0;
}
section,
details {
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--surface);
  margin: 12px 0;
  padding: 18px;
}
details {
  padding: 8px 16px;
}
summary {
  cursor: pointer;
  min-height: 44px;
  padding-block: 10px;
  font-weight: 600;
}
details[open] summary {
  margin-bottom: 8px;
}
.grid,
.choices {
  display: grid;
  gap: 9px 15px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 195px), 1fr));
  margin: 10px 0;
}
.choices {
  gap: 0 12px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 170px), 1fr));
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin: 9px 0;
}
.row > * {
  max-width: 100%;
}
.row > label {
  flex: 1 1 155px;
}
.row > input,
.row > select {
  width: auto;
  flex: 1;
  min-width: 130px;
}
button,
input,
select,
textarea {
  max-width: 100%;
  font: inherit;
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--line);
  border-radius: 10px;
  min-height: 44px;
  padding: 8px 12px;
}
button {
  cursor: pointer;
  font-weight: 550;
  line-height: 1.3;
}
button:hover,
button[aria-current],
button[aria-pressed="true"] {
  background: var(--wash);
  border-color: var(--accent);
}
button:disabled, button[aria-disabled="true"] {
  opacity: 0.5;
  cursor: default;
}
button.primary {
  background: #10605a;
  color: #fff;
  border-color: #10605a;
}
.danger {
  color: var(--error-color, #a02715);
}
:focus-visible {
  outline: 3px solid var(--text);
  outline-offset: 2px;
}
input,
textarea,
select {
  display: block;
  width: 100%;
  margin-top: 4px;
  font-size: 1rem;
}
textarea {
  height: 110px;
  font: 14px/1.45 monospace;
}
input[type="checkbox"] {
  width: 20px;
  height: 20px;
  min-height: 0;
  margin: 0;
  accent-color: var(--accent);
  flex-shrink: 0;
}
label {
  display: block;
  font-size: 0.9rem;
  font-weight: 550;
}
.check {
  cursor: pointer;
  min-height: 44px;
  display: flex;
  align-items: center;
  gap: 9px;
}
.list {
  max-height: 355px;
  overflow: auto;
}
.item {
  border-block-start: 1px solid var(--line);
  padding: 10px 0;
}
.item > *:last-child {
  margin-bottom: 0;
}
.tile {
  background: var(--wash);
  padding: 12px 14px;
  border-radius: 12px;
}
.tile strong {
  display: block;
  margin-bottom: 6px;
}
ha-card {
  display: block;
  container-type: inline-size;
}
.card {
  padding: 16px;
}
.card small {
  display: block;
  font-size: 0.8rem;
  margin-top: 12px;
}
.reading {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  text-align: start;
  align-items: center;
  width: 100%;
  font-weight: 400;
  font-size: 0.94rem;
  margin: 5px 0;
}
.reading strong {
  text-align: end;
}
.gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr));
  gap: 10px;
}
.gallery img {
  display: block;
  width: 100%;
  aspect-ratio: 16/10;
  object-fit: contain;
  background: #122c32;
  border-radius: 6px;
  margin-bottom: 8px;
}
.photo {
  display: grid;
  gap: 4px;
  align-content: start;
}
.viewer {
  inset: 0;
  box-sizing: border-box;
  width: 100vw;
  height: 100dvh;
  max-width: none;
  max-height: none;
  margin: 0;
  padding: max(16px,env(safe-area-inset-top)) 16px max(16px,env(safe-area-inset-bottom));
  background: var(--surface);
  color: var(--text);
  border: none;
}
.viewer[open] {
  display: grid;
  grid-template-rows: auto auto minmax(0,1fr) auto;
  justify-items: center;
  gap: 6px;
}
.viewer button {
  justify-self: end;
}
.frame {
  width:100%;
  min-height:0;
}
.viewer img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.trip-choice {
  border-inline-start: 4px solid var(--accent);
  padding: 12px;
  background: var(--wash);
  min-width:0;
}
.trip-choice > strong {display:block;margin-bottom:8px;}
.report-text {white-space:pre-wrap;}
.journey {display:grid;gap:8px;margin-block:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,265px),1fr));}
.journey > * {min-width:0;}
.difference {
  display: inline-block;
  padding: 6px 10px;
  background: var(--wash);
  border-radius: 8px;
  margin-bottom: 8px;
}
.pattern {
  display: grid;
  grid-template-columns: auto minmax(28px,1fr) minmax(0,1.3fr);
  gap: 10px;
  align-items: center;
  margin-top: 8px;
  font-variant-numeric: tabular-nums;
}
.pattern meter { width: 100%; }
.marker { cursor: pointer; }
.marker:hover { stroke: var(--text); }
.grid > *, .choices > * { min-width: 0; }
.wrap {
  padding-bottom: env(safe-area-inset-bottom);
  scrollbar-gutter: stable;
}
@media (forced-colors: active) {
  button[aria-pressed="true"], .tile, .difference {
    border: 2px solid Highlight;
  }
  .marker {
    stroke: CanvasText;
  }
}
svg {
  width: 100%;
  display: block;
  touch-action: pan-y;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--wash);
}
.edit {
  touch-action: none;
  cursor: crosshair;
}
.compact {
  padding: 10px;
}
.compact button {
  padding: 5px 9px;
}
.compact h2 {
  font-size: 1.05rem;
}
@media (max-width: 600px) {
  .main {
    padding: 12px 9px 42px;
  }
  section,
  .banner {
    padding: 14px;
  }
  details {
    padding: 6px 12px;
  }
  .row button {
    flex: 1 1 92px;
  }
  .row > label {
    flex-basis: 120px;
  }
  .choices {
    grid-template-columns: 1fr;
  }
  .bar {
    padding: 0 6px;
  }
  .pattern {
    font-size: .86rem;
  }
  .row[role="navigation"] {
    display:grid;
    grid-template-columns: repeat(2,minmax(0,1fr));
  }
  .row[role="navigation"] button {
    padding-inline: 6px;
  }
}
`;
