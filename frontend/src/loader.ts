// Copyright 2026 - Foobucket

/** The bundled card reads only the user's visible states. No privileged calls. */
import { el, button, note, lang } from "./shared.js";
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
};
const cardName = "udot-utah-trip";

/** Fetch a still only after a visible tile has explicit permission to load. */
class TripCard extends HTMLElement {
  private root = this.attachShadow({ mode: "open" });
  private settings: Config = {};
  private current?: Hass;
  private signature = "";
  private observer?: IntersectionObserver;
  private requested = false;
  private timer?: number;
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
    };
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "scope_entity", selector: target },
        { name: "entities", selector: { entity: { ...target.entity, multiple: true } } },
        ...["compact", "gallery", "low_data", "summary_only"].map((name) => ({
          name,
          selector: { boolean: {} },
        })),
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
    this.settings = config;
    this.signature = "";
    this.requested = false;
    this.draw();
  }
  getCardSize() {
    return 4;
  }
  set hass(h: Hass) {
    if (this.current?.user.id !== h.user.id) this.requested = false;
    this.current = h;
    this.draw();
  }
  connectedCallback() {
    this.signature = "";
    this.draw();
    document.addEventListener("visibilitychange", this.visibility);
  }
  disconnectedCallback() {
    this.stop();
    this.trip = undefined;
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
  private draw() {
    const h = this.current;
    if (!this.isConnected || !h || document.hidden) return;
    const c = this.settings,
      t = lang(h.language),
      anchor = c.scope_entity;
    const scopeOf = (id: string) =>
      h.entities[id]?.config_entry_id ?? h.devices?.[h.entities[id]?.device_id ?? ""]?.config_entries?.[0];
    const entry =
      anchor && h.states[anchor] && h.entities[anchor]?.platform === "udot_utah"
        ? scopeOf(anchor)
        : undefined;
    // A state change anywhere in the home updates hass. Rebuild membership only
    // after a registry change. Always recheck the user's current visible states.
    let candidates = c.entities ?? [];
    if (!candidates.length && entry) {
      if (this.trip?.id !== entry || this.trip.entities !== h.entities || this.trip.devices !== h.devices) {
        this.trip = {
          id: entry,
          entities: h.entities,
          devices: h.devices,
          candidates: Object.keys(h.entities).filter(
            (id) => h.entities[id].platform === "udot_utah" && scopeOf(id) === entry,
          ),
        };
      }
      candidates = this.trip.candidates;
    }
    const ids = candidates
      .filter(
        (id) =>
          h.entities[id]?.platform === "udot_utah" &&
          h.states[id] &&
          (!anchor || (entry && entry === scopeOf(id))) &&
          (!c.summary_only ||
            h.states[id].attributes.traffic_summary ||
            (c.gallery && id.startsWith("camera."))),
      )
      .slice(0, 100);
    const key = JSON.stringify([h.language, h.user.id, ids.map((id) => [id, h.states[id].last_updated])]);
    if (key === this.signature) return;
    this.signature = key;
    this.stop();
    const body = el(
      "div",
      c.compact ? "card compact" : "card",
      el("h2", "", c.title || t("Utah traffic", "Tráfico de Utah")),
    );
    if (!ids.length)
      body.append(
        note(
          t(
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
      const value = h.formatEntityState?.(s) ?? s.state;
      const open = () =>
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }),
        );
      const src = s.attributes.entity_picture;
      if (
        c.gallery &&
        id.startsWith("camera.") &&
        typeof src === "string" &&
        src.split("?", 1)[0] === "/api/camera_proxy/" + id &&
        s.state !== "unavailable"
      ) {
        const tile = button(name, open);
        if (load) {
          const stamp = note(t("Waiting for a visible view", "Esperando vista visible"));
          tile.append(stamp);
          const img = el("img");
          img.alt = name;
          img.loading = "lazy";
          img.onerror = () => {
            img.remove();
            stamp.textContent = t("Still unavailable", "Imagen no disponible");
          };
          img.onload = () =>
            (stamp.textContent =
              t("Loaded at ", "Imagen cargada a las ") + new Date().toLocaleTimeString(h.language));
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
        gallery.append(tile);
      } else {
        const b = button(name, open, "reading");
        b.append(el("strong", "", value));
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
        this.timer = window.setTimeout(this.visibility, 60000);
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
