// Copyright 2026 - Foobucket

/** Local schematic. Coordinates never leave Home Assistant for a basemap. */
import { button, check, choice, el, field, fold, grid, label, note, row, status } from "./shared.js";
import type { Lang } from "./shared.js";
export type Point = [number, number];
type Lines = Point[][];
export interface Feature {
  id: string;
  properties: {
    source: string;
    title: string;
    geometry_role?: string;
    roadway?: string;
    direction?: string;
    location?: string;
    mp_start?: number;
    mp_end?: number;
  };
  geometry: { type: string; coordinates: unknown };
}

/** Keep compact visual icons, and name each action for assistive technology. */
function mapButton(t: Lang, symbol: string, run: () => void) {
  const names: Record<string, string> = {
    "+": t("Zoom in", "Acercar"),
    "−": t("Zoom out", "Alejar"),
    "←": t("Pan west", "Mover al oeste"),
    "→": t("Pan east", "Mover al este"),
    "↑": t("Pan north", "Mover al norte"),
    "↓": t("Pan south", "Mover al sur"),
  };
  const control = button(symbol, run);
  control.setAttribute("aria-label", names[symbol]);
  control.title = names[symbol];
  return control;
}

function shape(name: string, attrs: Record<string, string | number>) {
  const child = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attrs)) child.setAttribute(key, String(value));
  return child;
}
/** Editing accepts only lines in WGS84. Import strips annotations and unsupported shapes. */
function geometry(s: string): Lines {
  if (!s) return [[]];
  if (s.length > 200000) throw new Error();
  const parse = (
    g: { type: string; coordinates?: unknown; geometry?: unknown; features?: unknown[] },
    depth = 0,
  ): Lines => {
    if (depth > 2 || !g || "crs" in g) throw new Error();
    if (g.type === "FeatureCollection" && g.features && g.features.length <= 50)
      return g.features.flatMap((f) => parse(f as typeof g, depth + 1));
    if (g.type === "Feature") return parse(g.geometry as typeof g, depth + 1);
    if (g.type === "LineString") return [g.coordinates as Point[]];
    if (g.type === "MultiLineString") return g.coordinates as Lines;
    throw new Error();
  };
  const lines = parse(JSON.parse(s));
  if (
    !lines.length ||
    lines.length > 50 ||
    lines.some(
      (l) =>
        !Array.isArray(l) ||
        l.length < 2 ||
        l.some(
          (p) =>
            !Array.isArray(p) ||
            p.length !== 2 ||
            !p.every(Number.isFinite) ||
            Math.abs(p[0]) > 180 ||
            Math.abs(p[1]) > 90,
        ),
    ) ||
    lines.flat().length > 5000
  )
    throw new Error();
  return lines;
}

export function reverseGeometry(raw: string) {
  const lines = geometry(raw);
  return JSON.stringify({
    type: "MultiLineString",
    coordinates: lines.reverse().map((line) => line.reverse()),
  });
}

/** Centered equirectangular display only. The backend owns actual matching. */
function frame(points: Point[], zoom: number, metric: boolean, center?: Point, base?: number) {
  const valid = points.length
    ? points
    : [
        [-114, 37],
        [-109, 42],
      ];
  // Avoid spreading a dense feature collection onto the call stack.
  let left = 180,
    right = -180,
    bottom = 90,
    top = -90;
  for (const [lon, lat] of valid) {
    left = Math.min(left, lon);
    right = Math.max(right, lon);
    bottom = Math.min(bottom, lat);
    top = Math.max(top, lat);
  }
  const [x, y] = center ?? [(left + right) / 2, (top + bottom) / 2];
  const aspect = Math.max(0.1, Math.cos((y * Math.PI) / 180));
  const scale =
    zoom *
    (base ?? Math.min(510 / Math.max(0.04, (right - left) * aspect), 270 / Math.max(0.04, top - bottom)));
  const xy = ([lon, lat]: Point): Point => [300 + (lon - x) * scale * aspect, 170 + (y - lat) * scale];
  const svg = shape("svg", { viewBox: "0 0 600 340", role: "img" }) as SVGSVGElement;
  const path = (line: Point[], stroke: string, width: number, opacity = 1, dash = "") =>
    svg.append(
      shape("polyline", {
        points: line.map((p) => xy(p).join(",")).join(" "),
        stroke,
        "stroke-width": width,
        "stroke-linecap": "round",
        "stroke-linejoin": "round",
        "stroke-dasharray": dash || "none",
        fill: "none",
        opacity,
      }),
    );
  const dot = (point: Point, color: string, size = 6) => {
    const [cx, cy] = xy(point);
    const circle = shape("circle", {
      cx,
      cy,
      r: size,
      fill: color,
      stroke: "var(--surface)",
      "stroke-width": 2,
    });
    svg.append(circle);
    return circle;
  };
  const text = (x: number, y: number, value: string) => {
    const label = shape("text", { x, y, fill: "var(--text)", "font-size": 15 });
    label.textContent = value;
    svg.append(label);
  };
  const coords = (e: PointerEvent): Point => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM()!.inverse());
    return [+((p.x - 300) / scale / aspect + x).toFixed(6), +(y - (p.y - 170) / scale).toFixed(6)];
  };
  const landmarks: [Point, string][] = [
    [[-111.89, 40.76], "Salt Lake City"],
    [[-111.66, 40.23], "Provo"],
    [[-111.97, 41.22], "Ogden"],
    [[-113.58, 37.1], "St. George"],
    [[-109.55, 38.57], "Moab"],
  ];
  path(
    [
      [-114.05, 37],
      [-114.05, 42],
      [-111.05, 42],
      [-111.05, 41],
      [-109.05, 41],
      [-109.05, 37],
      [-114.05, 37],
    ],
    "currentColor",
    1,
    0.55,
  );
  for (const [p, name] of landmarks) {
    const [a, b] = xy(p);
    if (a > 10 && a < 580 && b > 22 && b < 314) {
      dot(p, "var(--text)", 4);
      text(a + 6, b - 5, name);
    }
  }
  const km = scale / 111.2;
  const lengthKm = 80 / km;
  text(
    15,
    324,
    "≈ " + (metric ? lengthKm.toPrecision(2) + " km" : (lengthKm / 1.609344).toPrecision(2) + " mi"),
  );
  svg.append(shape("line", { x1: 14, x2: 94, y1: 304, y2: 304, stroke: "currentColor", "stroke-width": 2 }));
  return { svg, xy, path, dot, coords, km, center: [x, y] as Point, scale, aspect };
}

export function routeEditor(
  t: Lang,
  metric: boolean,
  raw: string,
  padding: () => number,
  change: (line: string) => void,
) {
  const host = el("div"),
    view = el("div"),
    msg = status(),
    area = el("textarea");
  area.maxLength = 200000;
  area.value = raw;
  let base: number | undefined;
  let lines: Lines = [[]],
    part = 0,
    index = 0,
    zoom = 1,
    center: Point | undefined;
  const error = t(
    "Use valid GeoJSON lines with longitude first. Check point counts and coordinates.",
    "Usa líneas GeoJSON válidas, primero la longitud. Revisa las coordenadas y la cantidad de puntos.",
  );
  try {
    lines = geometry(raw);
  } catch {
    msg.textContent = error;
  }
  const undo: Lines[] = [],
    redo: Lines[] = [];
  const save = (prev: Lines = lines) => {
    if (prev !== lines) {
      undo.push(lines);
      if (undo.length > 20) undo.shift();
      redo.length = 0;
      lines = prev;
    }
    area.value = JSON.stringify({ type: "MultiLineString", coordinates: lines });
    change(area.value);
    msg.textContent = lines.some((l) => l.length < 2)
      ? t("Each line needs at least two points.", "Cada línea requiere al menos dos puntos.")
      : "";
    render();
  };
  const edit = (fn: (l: Point[], all: Lines) => void) => {
    const next = structuredClone(lines);
    fn(next[part], next);
    save(next);
  };
  const render = () => {
    part = Math.min(lines.length - 1, part);
    const line = lines[part];
    index = Math.max(0, Math.min(index, line.length - 1));
    const f = frame(lines.flat(), zoom, metric, center, base);
    center = f.center;
    base = f.scale / zoom;
    f.svg.setAttribute("class", "edit");
    f.svg.setAttribute(
      "aria-label",
      t(
        "Route drawing area. Numerical editor follows.",
        "Área de dibujo de la ruta. Editor numérico a continuación.",
      ),
    );
    for (const l of lines) {
      f.path(l, "var(--accent)", Math.max(2, padding() * 2 * f.km), 0.17);
      f.path(l, "var(--accent)", 4);
    }
    // Keep pointer capture on the SVG while moving a vertex. Commit on release.
    let moving: number | undefined;
    let startX = 0,
      startY = 0;
    line.forEach((p, i) => {
      if (i !== index && line.length > 300 && i % Math.ceil(line.length / 300)) return;
      const c = f.dot(p, i === index ? "#c35b2d" : "var(--accent)", i === index ? 10 : 7);
      c.setAttribute("data-vertex", String(i));
      c.addEventListener("pointerdown", (e) => {
        if (e instanceof PointerEvent && e.isPrimary && e.button === 0) moving = i;
      });
    });
    f.svg.onpointerdown = (e) => {
      if (!e.isPrimary || e.button !== 0) return;
      startX = e.clientX;
      startY = e.clientY;
      f.svg.setPointerCapture(e.pointerId);
    };
    f.svg.onpointermove = (e) => {
      if (moving === undefined || !f.svg.hasPointerCapture(e.pointerId)) return;
      const [x, y] = f.xy(f.coords(e));
      const node = f.svg.querySelector('[data-vertex="' + moving + '"]');
      node?.setAttribute("cx", String(x));
      node?.setAttribute("cy", String(y));
    };
    f.svg.onpointercancel = () => {
      moving = undefined;
      render();
    };
    f.svg.onpointerup = (e) => {
      if (!f.svg.hasPointerCapture(e.pointerId)) return;
      // A tap on an existing handle selects the exact saved point. Even a tiny
      // relocation on a statewide diagram would move a route a material distance.
      if (moving !== undefined && Math.hypot(e.clientX - startX, e.clientY - startY) < 3) {
        index = moving;
        moving = undefined;
        render();
        return;
      }
      const p = f.coords(e);
      if (
        Math.abs(p[0]) > 180 ||
        Math.abs(p[1]) > 90 ||
        (lines.flat().length >= 5000 && moving === undefined)
      ) {
        msg.textContent = error;
        moving = undefined;
        render();
        return;
      }
      const i = moving ?? line.length;
      moving = undefined;
      index = i;
      edit((l) => (l[i] = p));
    };
    const n = (title: string, run: () => void, disabled = false) => {
      const b = button(title, run);
      b.disabled = disabled;
      return b;
    };
    const move = (a: number, b: number, z = 1) => {
      center = [f.center[0] + a / f.scale / f.aspect, f.center[1] + b / f.scale];
      zoom = Math.min(64, Math.max(0.1, zoom * z));
      render();
    };
    const fit = () => {
      center = base = undefined;
      zoom = 1;
      render();
    };
    const lon = field(line[index]?.[0], () => {}, "number"),
      lat = field(line[index]?.[1], () => {}, "number");
    const write = (append: boolean, insert = false) => {
      const p: Point = [lon.valueAsNumber, lat.valueAsNumber];
      if (
        !p.every(Number.isFinite) ||
        Math.abs(p[0]) > 180 ||
        Math.abs(p[1]) > 90 ||
        ((append || insert) && lines.flat().length >= 5000)
      ) {
        msg.textContent = error;
        return;
      }
      if (insert) {
        index++;
        edit((l) => l.splice(index, 0, p));
        return;
      }
      if (append) index = line.length;
      edit((l) => (l[index] = p));
    };
    const point = field(line.length ? index + 1 : "", () => {}, "number");
    point.step = "1";
    point.min = "1";
    point.max = String(line.length);
    point.onchange = () => {
      if (point.checkValidity() && point.value) {
        index = point.valueAsNumber - 1;
        render();
      }
    };
    const controls = row(
      n(
        t("Undo", "Deshacer"),
        () => {
          redo.push(lines);
          lines = undo.pop()!;
          save();
        },
        !undo.length,
      ),
      n(
        t("Redo", "Rehacer"),
        () => {
          undo.push(lines);
          lines = redo.pop()!;
          save();
        },
        !redo.length,
      ),
      n(t("Reverse", "Invertir"), () =>
        edit((_, all) => {
          all.reverse().forEach((l) => l.reverse());
        }),
      ),
      n(
        t("New line", "Nueva línea"),
        () => {
          const next = [...lines, []];
          part = next.length - 1;
          save(next);
        },
        lines.length === 50,
      ),
    );
    const shift = (offset: number) =>
      edit((l) => {
        const [p] = l.splice(index, 1);
        index += offset;
        l.splice(index, 0, p);
      });
    const controlsSelector = "button, input, select";
    const focused = [...view.querySelectorAll(controlsSelector)].findIndex((element) =>
      element.matches(":focus"),
    );
    view.replaceChildren(
      f.svg,
      row(
        mapButton(t, "+", () => move(0, 0, 1.5)),
        mapButton(t, "−", () => move(0, 0, 0.67)),
        mapButton(t, "←", () => move(-130, 0)),
        mapButton(t, "→", () => move(130, 0)),
        mapButton(t, "↑", () => move(0, 85)),
        mapButton(t, "↓", () => move(0, -85)),
        n(t("Fit", "Ajustar"), fit),
      ),
      controls,
      grid(
        label(
          t("Line", "Línea"),
          choice(
            Object.fromEntries(
              lines.map((l, i) => [String(i), i + 1 + " · " + l.length + t(" points", " puntos")]),
            ),
            String(part),
            (s) => {
              part = Number(s);
              index = 0;
              render();
            },
          ),
        ),
        label(t("Point", "Punto"), point),
        label(t("Longitude", "Longitud"), lon),
        label(t("Latitude", "Latitud"), lat),
      ),
      row(
        n(t("Append", "Añadir"), () => write(true)),
        n(t("Insert after point", "Insertar tras el punto"), () => write(false, true), !line.length),
        n(t("Replace", "Reemplazar"), () => write(false), !line.length),
        n(t("Earlier", "Antes"), () => shift(-1), !index),
        n(t("Later", "Después"), () => shift(1), index >= line.length - 1),
        n(
          t("Split", "Dividir"),
          () => edit((l, all) => all.splice(part + 1, 0, l.splice(index))),
          index < 2 || line.length - index < 2 || lines.length === 50,
        ),
        n(t("Delete point", "Borrar punto"), () => edit((l) => l.splice(index, 1)), !line.length),
        n(t("Delete line", "Borrar línea"), () => edit((_, all) => all.splice(part, 1)), lines.length === 1),
      ),
    );
    if (focused >= 0) {
      const target = view.querySelectorAll<HTMLElement>(controlsSelector)[focused];
      (target.matches(":disabled") ? point : target).focus({ preventScroll: true });
    }
  };
  render();
  host.addEventListener("udot-buffer", render);
  host.append(
    note(
      t(
        "Local schematic. Tap to add or drag a point. Straight lines can miss curves. Insert points at bends and check whether the shaded buffer includes frontage roads.",
        "Esquema local. Toca para añadir o arrastra un punto. Las rectas pueden omitir curvas. Añade puntos en las curvas y comprueba si la franja sombreada incluye vías de servicio.",
      ),
    ),
    view,
    msg,
    fold(
      "GeoJSON",
      label(t("Import line geometry", "Importar geometría"), area),
      button(t("Use GeoJSON", "Usar GeoJSON"), () => {
        try {
          center = base = undefined;
          zoom = 1;
          save(geometry(area.value));
        } catch {
          msg.textContent = error;
        }
      }),
    ),
  );
  return host;
}

/** Keep all records accessible through the list, even when markers overlap. */
export interface MapSelection {
  filter?: string;
  layers?: string[];
  focus?: string;
}
export function reportMap(
  features: Feature[],
  t: Lang,
  names: Record<string, string>,
  metric: boolean,
  state: MapSelection = {},
) {
  const host = el("div"),
    view = el("div"),
    list = el("div", "list");
  const order = Array.from(new Set(features.map((f) => f.properties.source)));
  const active = new Set(state.layers ? order.filter((source) => state.layers!.includes(source)) : order);
  const pageSize = 25;
  const pager = row(),
    summary = status();
  let start = 0,
    group: number[] | undefined;
  const search = field(
    state.filter,
    (value) => {
      state.filter = value;
      reset();
    },
    "search",
  );
  search.maxLength = 128;
  const matches = (item: Feature, term: string) => {
    const p = item.properties;
    const lo = Number(p.mp_start),
      hi = Number(p.mp_end);
    const mile = Number(term);
    return (
      [item.id, p.title, p.roadway, p.direction, p.location, p.mp_start, p.mp_end]
        .join(" ")
        .toLocaleLowerCase()
        .includes(term) ||
      (p.mp_start != null && p.mp_end != null && mile >= Math.min(lo, hi) && mile <= Math.max(lo, hi))
    );
  };
  const palette = [
    "#247db3",
    "#cd5c24",
    "#18866a",
    "#885eb5",
    "#a85474",
    "#52852b",
    "#ae7228",
    "#238292",
    "#777dcb",
    "#9d6378",
  ];
  const colorOf = (source: string) => palette[order.indexOf(source)];
  let center: Point | undefined,
    scale = 1,
    aspect = 1,
    listed: string | undefined,
    focus = state.focus ?? "",
    zoom = 1;
  const draw = () => {
    const term = search.value.trim().toLocaleLowerCase();
    const selected = features.filter((f) => active.has(f.properties.source) && (!term || matches(f, term)));
    const paths = selected.map((item) =>
      item.geometry.type === "Point"
        ? [[item.geometry.coordinates as Point]]
        : item.geometry.type === "LineString"
          ? [item.geometry.coordinates as Point[]]
          : (item.geometry.coordinates as Lines),
    );
    const idx = selected.findIndex((i) => i.id === focus),
      f = frame(paths.flat(2), zoom, metric, center ?? paths[idx]?.[0][0]);
    center = f.center;
    scale = f.scale;
    aspect = f.aspect;
    f.svg.setAttribute(
      "aria-label",
      t("Reported locations. Full list below.", "Ubicaciones notificadas. Lista completa debajo."),
    );
    const clusters = new Map<string, { point: Point; members: number[] }>();
    const locate = (i: number, members?: number[]) => {
      if (members) group = members.length > 1 ? members : undefined;
      focus = selected[i].id;
      center = undefined;
      draw();
      const pressed = list.querySelector<HTMLButtonElement>("[aria-pressed=true]");
      pressed?.focus({ preventScroll: true });
      if (pressed) list.scrollTop = pressed.offsetTop - list.offsetTop;
    };
    // The same locations are reachable by keyboard through the list.
    const selectShape = (node: Element, i: number, members: number[] = [i]) => {
      node.addEventListener("click", () => locate(i, members));
      node.classList.add("marker");
      const hint = shape("title", {});
      hint.textContent = selected[i].properties.title;
      node.append(hint);
    };
    paths.forEach((lines, i) => {
      const role = selected[i].properties.geometry_role;
      const color =
        i === idx
          ? "#df5624"
          : role === "reported_detour"
            ? "#d98b26"
            : role === "reported_trail"
              ? "#147fb2"
              : colorOf(selected[i].properties.source);
      for (const l of lines) {
        if (l.length > 1) {
          f.path(
            l,
            color,
            i === idx ? 7 : 4,
            0.86,
            role === "reported_detour" ? "8 4" : role === "reported_trail" ? "2 7" : "",
          );
          selectShape(f.svg.lastElementChild!, i);
        } else if (i === idx) f.dot(l[0], color, 11);
        else {
          const key = f
            .xy(l[0])
            .map((n) => Math.round(n / 18))
            .join("/");
          const cluster = clusters.get(key);
          if (cluster) cluster.members.push(i);
          else clusters.set(key, { point: l[0], members: [i] });
        }
      }
    });
    for (const { point, members } of clusters.values()) {
      const count = members.length,
        first = members[0];
      const marker = f.dot(
        point,
        count > 1 ? "var(--text)" : colorOf(selected[first].properties.source),
        count > 1 ? 14 : 7,
      );
      selectShape(marker, first, members);
      if (count > 1) {
        const [x, y] = f.xy(point),
          num = shape("text", {
            x,
            y: y + 4,
            fill: "var(--surface)",
            "text-anchor": "middle",
            "font-size": 12,
            "pointer-events": "none",
          });
        num.textContent = String(count);
        f.svg.append(num);
      }
    }
    view.replaceChildren(
      f.svg,
      note(t("Visible features · ", "Elementos visibles · ") + selected.length),
      note(t("Filtered out · ", "Excluidos por filtros · ") + (features.length - selected.length)),
      ...(!selected.length
        ? [
            note(
              features.length
                ? t(
                    "No matches. Clear the search or select all layers.",
                    "Sin coincidencias. Borra la búsqueda o selecciona todas las capas.",
                  )
                : t(
                    "No map positions. Check feed coverage and locations.",
                    "No hay ubicaciones. Revisa la cobertura y las fuentes.",
                  ),
            ),
          ]
        : []),
      note(
        t(
          "Dots show positions. Dashed lines mark detours, dotted lines show past plow trails.",
          "Los puntos indican posiciones. Las líneas discontinuas indican desvíos y las punteadas, recorridos anteriores.",
        ),
      ),
    );
    if (idx !== -1)
      view.append(
        note(
          selected[idx].properties.title +
            " · " +
            paths[idx].flat().length +
            t(
              " positions. First point (longitude, latitude) · ",
              " posiciones. Punto inicial (longitud, latitud) · ",
            ) +
            paths[idx][0][0].join(", "),
        ),
      );
    state.layers = active.size === order.length ? undefined : [...active];
    state.focus = idx === -1 ? "" : focus;
    const indices = group ?? selected.map((_, i) => i);
    if (idx >= 0) start = Math.floor(indices.indexOf(idx) / pageSize) * pageSize;
    const shown = indices.slice(start, start + pageSize);
    // Page the DOM independently from the map so every member of a dense
    // cluster remains reachable without requiring hundreds of tab stops.
    const key = JSON.stringify([[...active], term, group, start]);
    if (listed === key) {
      list.querySelector("[aria-pressed=true]")?.setAttribute("aria-pressed", "false");
      list.children[shown.indexOf(idx)]?.setAttribute("aria-pressed", "true");
      return;
    }
    listed = key;
    pager.replaceChildren();
    if (group)
      pager.append(
        button(t("Show all results", "Mostrar todos los resultados"), () => {
          group = undefined;
          draw();
          list.querySelector<HTMLButtonElement>("[aria-pressed=true],button")?.focus();
        }),
      );
    const changePage = (step: number) => {
      start += step;
      focus = "";
      draw();
      list.querySelector("button")?.focus();
    };
    if (start > 0)
      pager.append(button(t("Previous results", "Resultados anteriores"), () => changePage(-pageSize)));
    if (start + pageSize < indices.length)
      pager.append(button(t("Next results", "Resultados siguientes"), () => changePage(pageSize)));
    summary.textContent = indices.length
      ? (group ? t("In this group · ", "En este grupo · ") : t("Results · ", "Resultados · ")) +
        (start + 1) +
        "–" +
        (start + shown.length) +
        t(" of ", " de ") +
        indices.length
      : "";
    list.replaceChildren(
      ...shown.map((i) => {
        const item = selected[i];
        const role = item.properties.geometry_role;
        const b = button(
          (names[item.properties.source] ?? item.properties.source) +
            " · " +
            [
              item.properties.title,
              item.properties.roadway,
              item.properties.direction,
              item.properties.location,
              item.properties.mp_start != null
                ? "MP " +
                  item.properties.mp_start +
                  (item.properties.mp_end != null ? "–" + item.properties.mp_end : "")
                : "",
            ]
              .filter(Boolean)
              .join(" · ") +
            (role === "reported_detour"
              ? t(" · Detour", " · Desvío")
              : role === "reported_trail"
                ? t(" · Trail", " · Recorrido")
                : ""),
          () => locate(i),
          "reading",
        );
        b.setAttribute("aria-pressed", String(focus === item.id));
        return b;
      }),
    );
  };
  const reset = () => {
    start = 0;
    group = undefined;
    zoom = 1;
    focus = "";
    center = undefined;
    draw();
  };
  const pan = (x: number, y: number) => {
    center = [center![0] + x / scale / aspect, center![1] + y / scale];
    draw();
  };
  const layers = choice(
    {
      "": t("All layers", "Todas las capas"),
      ...Object.fromEntries(order.map((k) => [k, names[k] ?? k])),
      selected: t("Custom layers", "Capas elegidas"),
    },
    active.size === order.length ? "" : active.size === 1 ? [...active][0] : "selected",
    (value) => {
      active.clear();
      keys.forEach((control, i) => {
        const enabled = !value || value === order[i];
        control.querySelector("input")!.checked = enabled;
        if (enabled) active.add(order[i]);
      });
      reset();
    },
  );
  layers.querySelector<HTMLOptionElement>('option[value="selected"]')!.disabled = true;
  const keys = order.map((source) => {
    const control = check(names[source] ?? source, active.has(source), (enabled) => {
      if (enabled) active.add(source);
      else active.delete(source);
      layers.value = active.size === order.length ? "" : active.size === 1 ? [...active][0] : "selected";
      reset();
    });
    control.style.borderInlineStart = "5px solid " + colorOf(source);
    control.style.paddingInlineStart = "8px";
    return control;
  });
  draw();
  host.append(
    label(t("Search road, location, report ID or milepost", "Buscar vía, ubicación, ID o milla"), search),
    fold(t("Combine layers", "Combinar capas"), grid(...keys)),
    row(
      label(t("Layer", "Capa"), layers),
      mapButton(t, "+", () => {
        zoom = Math.min(64, zoom * 2);
        draw();
      }),
      mapButton(t, "−", () => {
        zoom = Math.max(1, zoom / 2);
        draw();
      }),
      mapButton(t, "←", () => pan(-120, 0)),
      mapButton(t, "→", () => pan(120, 0)),
      mapButton(t, "↑", () => pan(0, 70)),
      mapButton(t, "↓", () => pan(0, -70)),
      button(t("Fit", "Ajustar"), reset),
    ),
    view,
    summary,
    pager,
    list,
  );
  return host;
}
