// Copyright 2026 - Foobucket

/** The bundled card reads only the user's visible states. No privileged calls. */
import { el, button, note, lang, registryTrip, tripOf } from "./shared.js";
import type { Hass } from "./shared.js";
import { style } from "./style.js";
type Config = {
  title?: string;
  entities?: string[];
  scope_entity?: string;
  compact?: boolean;
  gallery?: boolean;
  low_data?: boolean;
  summary_only?: boolean;
  favorite_cameras?: string[];
  refresh_seconds?: number;
  cameras_only?: boolean;
};
const cardName = "udot-utah-trip";

/** Fetch a still only after a visible tile has explicit permission to load. */
class TripCard extends HTMLElement {
  private root = this.attachShadow({ mode: "open" });
  private settings: Config = {};
  private panelEntry?: string;
  private current?: Hass;
  private signature = "";
  private readings = new Map<string, { state: Hass["states"][string]; value: HTMLElement }>();
  private observer?: IntersectionObserver;
  private requested = false;
  private timer?: number;
  private viewer?: HTMLDialogElement;
  private trip?: {
    id: string;
    entities: Hass["entities"];
    devices: Hass["devices"];
    candidates: string[];
  };
  static getConfigForm() {
    const target = { entity: { filter: [{ integration: "udot_utah" }] } };
    const t = lang(document.documentElement.lang);
    const labels: Record<string, string> = {
      title: t("Title", "Título"),
      scope_entity: t("One entity from the trip", "Una entidad del viaje"),
      entities: t("Individual entities in order", "Entidades en orden"),
      compact: t("Compact", "Compacto"),
      gallery: t("Camera gallery", "Galería de cámaras"),
      low_data: t("Load images on request only", "Cargar imágenes solo al pedirlas"),
      summary_only: t("Only trip summaries", "Solo resúmenes"),
      cameras_only: t("Show cameras only", "Mostrar solo cámaras"),
      favorite_cameras: t("Favorite cameras first", "Cámaras favoritas primero"),
      refresh_seconds: t("Refresh stills every (seconds)", "Actualizar imágenes cada (segundos)"),
    };
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "scope_entity", selector: target },
        { name: "entities", selector: { entity: { ...target.entity, multiple: true } } },
        ...["compact", "gallery", "low_data", "summary_only", "cameras_only"].map((name) => ({
          name,
          selector: { boolean: {} },
        })),
        {
          name: "favorite_cameras",
          selector: { entity: { filter: [{ integration: "udot_utah", domain: "camera" }], multiple: true } },
        },
        { name: "refresh_seconds", selector: { number: { min: 30, max: 600, step: 1, mode: "box" } } },
      ],
      computeLabel: (field: { name: string }) => labels[field.name],
    };
  }
  static getStubConfig(h: Hass) {
    const id = Object.keys(h.entities).find(
      (key) => h.entities[key].platform === "udot_utah" && h.states[key]?.attributes.traffic_summary,
    );
    return { scope_entity: id, summary_only: true, low_data: true };
  }
  setConfig(config: Config) {
    this.viewer?.close();
    this.settings = config;
    this.signature = "";
    this.requested = false;
    this.draw();
  }
  /** The panel already knows the trip. Keep listening even while Home Assistant
   * is loading its entities. Each redraw still filters by current visibility. */
  showCameras(entry: string, title: string) {
    this.panelEntry = entry;
    this.setConfig({ title, cameras_only: true, low_data: true });
  }
  getCardSize() {
    return 4;
  }
  set hass(h: Hass) {
    if (this.current?.user.id !== h.user.id) {
      this.requested = false;
      this.viewer?.close();
    }
    this.current = h;
    this.draw();
  }
  connectedCallback() {
    this.signature = "";
    this.draw();
    document.addEventListener("visibilitychange", this.visibility);
  }
  disconnectedCallback() {
    this.viewer?.close();
    this.stop();
    this.trip = undefined;
    this.readings.clear();
    document.removeEventListener("visibilitychange", this.visibility);
  }
  private visibility = () => {
    if (document.hidden) this.stop();
    else {
      this.signature = "";
      this.draw();
    }
  };
  private stop() {
    this.observer?.disconnect();
    window.clearTimeout(this.timer);
  }
  /** Enlarge the already authorized image. The normal view keeps its place below. */
  private enlarge(id: string, image: HTMLImageElement, timestamp: string) {
    const t = lang(this.current!.language);
    const dialog = el("dialog", "viewer");
    dialog.setAttribute("aria-label", image.alt);
    dialog.dataset.camera = id;
    dialog.append(
      button(t("Close image", "Cerrar imagen"), () => dialog.close()),
      el("h2", "", image.alt),
      image,
      note(timestamp + t(" · Frozen view", " · Imagen fija")),
    );
    dialog.onclose = () => {
      dialog.remove();
      this.viewer = undefined;
      this.signature = "";
      this.draw();
    };
    this.root.append(dialog);
    this.viewer = dialog;
    this.stop();
    dialog.showModal();
  }
  private draw() {
    const h = this.current;
    if (!this.isConnected || !h || document.hidden) return;
    const c = this.settings,
      t = lang(h.language),
      anchor = c.scope_entity;
    const scopeOf = (id: string) => tripOf(h, id);
    const entry = this.panelEntry ?? (anchor && scopeOf(anchor));
    // A state change anywhere in the home updates hass. Rebuild membership only
    // after a registry change. Always recheck the user's current visible states.
    let candidates = c.entities ?? [];
    if (!candidates.length && entry) {
      if (this.trip?.id !== entry || this.trip.entities !== h.entities || this.trip.devices !== h.devices) {
        this.trip = {
          id: entry,
          entities: h.entities,
          devices: h.devices,
          candidates: Object.keys(h.entities).filter((id) => registryTrip(h, id) === entry),
        };
      }
      candidates = this.trip.candidates;
    }
    const galleryMode = c.gallery || c.cameras_only;
    const favorites = galleryMode ? (c.favorite_cameras ?? []) : [];
    const ordered = new Set(candidates);
    const ids = [
      ...new Set([...favorites.filter((id) => ordered.has(id) && id.startsWith("camera.")), ...ordered]),
    ]
      .filter(
        (id) =>
          h.entities[id]?.platform === "udot_utah" &&
          h.states[id] &&
          ((!anchor && !this.panelEntry) || (entry && entry === scopeOf(id))) &&
          (!c.cameras_only || id.startsWith("camera.")) &&
          (!c.summary_only ||
            h.states[id].attributes.traffic_summary ||
            (galleryMode && id.startsWith("camera."))),
      )
      .slice(0, 100);
    if (this.viewer?.open) {
      const id = this.viewer.dataset.camera!;
      if (!ids.includes(id) || h.states[id].state === "unavailable") this.viewer.close();
      return;
    }
    // Changes to a counter or reading must not restart the gallery timer or
    // download a still. Rebuild only when the layout or a camera changes.
    const key = JSON.stringify([
      h.language,
      h.user.id,
      ids.map((id) => [
        id,
        h.states[id].attributes.friendly_name,
        // Loading a still changes last_retrieved and last_updated. Neither
        // should trigger another download or reset the selected interval.
        galleryMode && id.startsWith("camera.")
          ? [h.states[id].state === "unavailable", h.states[id].attributes.entity_picture]
          : null,
      ]),
    ]);
    if (key === this.signature) {
      for (const [id, reading] of this.readings) {
        const state = h.states[id];
        if (reading.state !== state) {
          reading.state = state;
          reading.value.textContent = h.formatEntityState?.(state) ?? state.state;
        }
      }
      return;
    }
    this.signature = key;
    this.stop();
    this.readings.clear();
    const body = el(
      "div",
      c.compact ? "card compact" : "card",
      el("h2", "", c.title || t("Utah traffic", "Tráfico de Utah")),
    );
    if (!ids.length)
      body.append(
        note(
          this.panelEntry
            ? t(
                "No cameras are visible for this trip yet.",
                "Todavía no hay cámaras visibles para este viaje.",
              )
            : t(
                "Choose a visible UDOT Utah entity to select a trip.",
                "Elige una entidad visible de UDOT Utah para seleccionar un viaje.",
              ),
        ),
      );
    if (ids.length === 100)
      body.append(
        note(
          t(
            "Showing up to 100 entities. Narrow your selection.",
            "Se muestran hasta 100 entidades. Reduce la selección.",
          ),
        ),
      );
    const gallery = el("div", "gallery"),
      load = c.low_data === false || this.requested;
    for (const id of ids) {
      const s = h.states[id],
        name = String(s.attributes.friendly_name ?? id);
      const open = () =>
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }),
        );
      const src = s.attributes.entity_picture;
      if (
        galleryMode &&
        id.startsWith("camera.") &&
        typeof src === "string" &&
        src.split("?", 1)[0] === "/api/camera_proxy/" + id &&
        s.state !== "unavailable"
      ) {
        const tile = button(name, open),
          item = el("div", "photo", tile);
        if (favorites.includes(id)) tile.prepend(t("★ Favorite · ", "★ Favorita · "));
        if (load) {
          const stamp = note(t("Waiting for a visible view", "Esperando vista visible"));
          tile.append(stamp);
          const img = el("img");
          const expand = button(t("Full screen", "Pantalla completa"), () =>
            this.enlarge(id, img, stamp.innerText),
          );
          expand.disabled = true;
          item.append(expand);
          img.alt = name;
          img.loading = "lazy";
          img.onerror = () => {
            expand.disabled = true;
            img.remove();
            stamp.textContent = t("Still unavailable", "Imagen no disponible");
          };
          img.onload = () => {
            expand.disabled = false;
            stamp.textContent =
              t("Loaded at ", "Imagen cargada a las ") + new Date().toLocaleTimeString(h.language);
          };
          this.observer ??= new IntersectionObserver((entries) => {
            for (const e of entries)
              if (e.isIntersecting && e.target.isConnected && !document.hidden) {
                const photo = e.target as HTMLImageElement;
                photo.src = photo.dataset.still!;
                this.observer?.unobserve(photo);
              }
          });
          img.dataset.still = src;
          tile.prepend(img);
          this.observer.observe(img);
        }
        gallery.append(item);
      } else {
        const b = button(name, open, "reading");
        const value = el("strong", "", h.formatEntityState?.(s) ?? s.state);
        this.readings.set(id, { state: s, value });
        b.append(value);
        body.append(b);
      }
    }
    if (gallery.childElementCount) {
      if (!load)
        body.append(
          button(t("Load visible views", "Cargar vistas visibles"), () => {
            this.requested = true;
            this.signature = "";
            this.draw();
          }),
        );
      else {
        body.append(
          note(
            t(
              "Still images can repeat. Check the time in the photo.",
              "Las imágenes pueden repetirse. Revisa la hora en la foto.",
            ),
          ),
        );
        const seconds = Number.isFinite(c.refresh_seconds)
          ? Math.max(30, Math.min(600, c.refresh_seconds!))
          : 60;
        this.timer = window.setTimeout(this.visibility, seconds * 1000);
      }
      body.append(gallery);
    }
    if (ids.length)
      body.append(
        el(
          "small",
          "",
          t(
            "Data provided by the Utah Department of Transportation.",
            "Datos del Departamento de Transporte de Utah.",
          ),
        ),
      );
    const selected = [...this.root.querySelectorAll("button")].indexOf(
      this.root.activeElement as HTMLButtonElement,
    );
    const card = document.createElement("ha-card");
    card.append(body);
    this.root.replaceChildren(el("style", "", style), card);
    if (selected >= 0) this.root.querySelectorAll("button")[selected]?.focus({ preventScroll: true });
  }
}
if (!customElements.get(cardName)) {
  customElements.define(cardName, TripCard);
  const host = window as Window & { customCards?: object[] };
  (host.customCards ??= []).push({
    type: cardName,
    name: "UDOT Utah",
    description: lang(document.documentElement.lang)(
      "Follow a Utah trip or a camera gallery.",
      "Sigue un viaje o una galería de cámaras.",
    ),
    preview: true,
  });
}
