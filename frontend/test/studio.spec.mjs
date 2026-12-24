// Copyright 2026 - Foobucket

/** Exercise the actual packaged assets in an isolated browser with synthetic HA responses. */
import { test, expect } from "@playwright/test";
import { readFile, writeFile } from "node:fs/promises";
import { basename } from "node:path";
import { createRequire } from "node:module";
import { createInstrumenter } from "istanbul-lib-instrument";
const require = createRequire(import.meta.url);
const instrumenter = createInstrumenter({ esModules: true, compact: true });
const coverage = {},
  assets = new Map();
// In-memory instrumentation keeps production files clean. Run the full suite
// in one worker so a browser page cannot reset the cumulative branch counts.
test.afterEach(async ({ page }) => {
  const results = await page.evaluate(() => window.__coverage__ ?? {});
  for (const [file, report] of Object.entries(results)) {
    if (!coverage[file]) {
      coverage[file] = report;
      continue;
    }
    for (const [id, counts] of Object.entries(report.b)) {
      counts.forEach((n, index) => (coverage[file].b[id][index] += n));
    }
  }
});
test.afterAll(async () => {
  let total = 0,
    hits = 0;
  const missing = {};
  for (const [file, report] of Object.entries(coverage)) {
    const counts = Object.values(report.b).flat();
    total += counts.length;
    hits += counts.filter((n) => n > 0).length;
    missing[file] = Object.entries(report.b)
      .flatMap(([id, branches]) =>
        branches.map((count, index) =>
          count
            ? null
            : (report.branchMap[id].locations[index]?.start.line ?? report.branchMap[id].loc.start.line),
        ),
      )
      .filter(Boolean);
  }
  if (total)
    console.info("Branch coverage: " + hits + "/" + total + " (" + ((100 * hits) / total).toFixed(1) + "%)");
  await writeFile("test-results/missing.json", JSON.stringify(missing));
  if (process.env.CI && !process.env.PLAIN) expect(hits / total).toBeGreaterThanOrEqual(0.9);
});
const chromium = process.env.CHROME_PATH;
test.use({ actionTimeout: 3000, launchOptions: chromium ? { executablePath: chromium } : {} });
test.setTimeout(24000);

async function setup(page, { admin = true, language = "en", phone = false, query = "" } = {}) {
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  if (phone) await page.setViewportSize({ width: 360, height: 800 });
  await page.route("**/*", async (route) => {
    const file = basename(new URL(route.request().url()).pathname);
    if (file === "utah") {
      return route.fulfill({
        contentType: "text/html",
        body: '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Utah traffic</title><style>body{margin:0}ha-card{display:block;border:1px solid #ccdada;border-radius:16px}udot-utah-panel{height:100vh!important;display:block}</style><udot-utah-panel></udot-utah-panel><udot-utah-trip></udot-utah-trip></html>',
      });
    }
    if (file === "camera.one" && route.request().url().endsWith("?image"))
      return route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"/>',
      });
    if (!file.endsWith(".js")) return route.abort();
    if (!assets.has(file)) {
      const src = await readFile(
        new URL("../../custom_components/udot_utah/www/" + file, import.meta.url),
        "utf8",
      );
      assets.set(file, process.env.PLAIN ? src : instrumenter.instrumentSync(src, file));
    }
    return route.fulfill({ contentType: "application/javascript", body: assets.get(file) });
  });
  await page.goto("https://test.invalid/utah" + query);
  await page.evaluate(
    async ({ admin, language }) => {
      await import("/loader.js");
      await import("/panel.js");
      const options = {
        mode: "radius",
        latitude: 40,
        longitude: -111,
        radius_mi: 30,
        record_limit: 5,
        sources: ["events", "cameras", "forecast"],
      };
      const scopes = ["Commute", "Canyon"].map((title, i) => ({
        title,
        entry_id: String(i),
        revision: "a",
        metric: false,
        options,
      }));
      const summary = {
        summary: "Two closures",
        generated_at: "2026-01-01",
        evaluated_at: "2026-01-01",
        winter: { lowest_surface: { value: 29, unit: "°F", eligible: 1, excluded: 0 } },
        sources: {
          events: {
            matching_records: 3,
            full_closures: {
              records: [{ roadway: "I-15", location: "<b>Exit</b>", phase: "scheduled" }],
              omitted_details: 0,
            },
          },
        },
      };
      const list = { profiles: [], destinations: ["persistent_notification.create"], decisions: [] };
      window.calls = [];
      const hass = (window.hass = {
        config: { latitude: 40, longitude: -111, time_zone: "America/Denver" },
        language,
        user: { id: "admin", is_admin: admin },
        entities: {
          "sensor.traffic": { platform: "udot_utah", device_id: "a" },
          "camera.one": { platform: "udot_utah", device_id: "a" },
          "sensor.other": { platform: "udot_utah", device_id: "b" },
        },
        devices: { a: { config_entries: ["0"] }, b: { config_entries: ["1"] } },
        states: {
          "sensor.traffic": {
            state: "3",
            attributes: { friendly_name: "Reports", traffic_summary: "matching_records" },
          },
          "camera.one": {
            state: "idle",
            attributes: { entity_picture: "/api/camera_proxy/camera.one", friendly_name: "Exit 33" },
          },
          "sensor.other": { state: "on", attributes: { friendly_name: "Other trip" } },
        },
        callWS: async (msg) => {
          window.calls.push(msg);
          if (msg.type === "call_service")
            return {
              response: {
                get_trip_summary: summary,
                compare_trips: { trips: { 0: summary, 1: summary }, shared_events: 1 },
                get_forecast: {
                  is_available: true,
                  omitted_segments: 0,
                  segments: [
                    {
                      roadway: "US-89",
                      periods: [{ timeframe: "0 to 3 hours", condition_reason: "Snow" }],
                      omitted_periods: 0,
                    },
                  ],
                },
                get_geojson: {
                  features: [
                    {
                      properties: { title: "Detour", source: "events" },
                      geometry: { type: "Point", coordinates: [-111, 40] },
                      id: "a",
                    },
                  ],
                  unavailable_feeds: [],
                  omitted: 0,
                },
              }[msg.service],
            };
          if (msg.type.endsWith("/notifications")) {
            if (["preview", "test"].includes(msg.op))
              return {
                title: "Morning",
                message: "Closure",
                reason: "quiet_hold",
                next_times: ["07:00"],
                overlap: ["Family"],
              };
            if (msg.op === "save") {
              list.profiles = [{ ...msg.profile, id: "saved" }];
              list.decisions = [
                {
                  profile_id: "saved",
                  kind: "closure_updated",
                  at: Date.now() / 1000,
                  reason: "accepted",
                  incident: "synthetic",
                },
                {
                  profile_id: "saved",
                  kind: "closure_updated",
                  at: Date.now() / 1000,
                  reason: "superseded",
                  incident: "",
                },
              ];
            }
            if (msg.op === "mute") list.profiles[0].muted_until = Date.now() / 1000 + 3600;
            if (msg.op === "unmute") list.profiles[0].muted_until = 0;
            if (msg.op === "delete") list.profiles = [];
            return structuredClone(list);
          }
          if (msg.type.endsWith("/catalog"))
            return { records: [{ title: "Exit 33", id: "02", views: [{ title: "East", id: "V1" }] }] };
          if (msg.type.endsWith("/export")) return { private: msg.private };
          if (msg.type.endsWith("/duplicate")) return { entry_id: "1" };
          if (msg.type.endsWith("/import")) return { options };
          if (msg.type.endsWith("/preview"))
            return {
              entities: 24,
              warnings: [],
              feeds: {
                events: {
                  matching: 5,
                  selected: 5,
                  available: true,
                  excluded: 2,
                  samples: [{ title: "I-15" }],
                },
              },
            };
          return structuredClone({ scopes });
        },
      });
      const panel = document.querySelector("udot-utah-panel");
      panel.hass = hass;
      const card = document.querySelector("udot-utah-trip");
      card.setConfig({ scope_entity: "sensor.traffic", gallery: true });
      card.hass = hass;
    },
    { admin, language },
  );
  return errors;
}
const click = (p, name) => p.getByRole("button", { name, exact: true }).click();
const mode = (p, label) => p.getByLabel(label, { exact: true });
test("read-only card respects scope, prevents automatic still downloads and refuses privileged panel", async ({
  page,
}) => {
  const errors = await setup(page, { admin: false });
  await expect(page.getByText("Administrator access required.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Reports/ })).toBeVisible();
  await expect(page.getByText("Other trip")).toHaveCount(0);
  await expect(page.locator("img")).toHaveCount(0);
  await click(page, "Load visible views");
  expect(await page.evaluate(() => window.calls)).toEqual([]);
  expect(errors).toEqual([]);
});
test("shows typed summaries, forecast and a local map on a phone", async ({ page }) => {
  const errors = await setup(page, { phone: true });
  await expect(page.getByText("Two closures")).toBeVisible();
  await expect(page.getByText(/<b>Exit/)).toBeVisible();
  await page.getByText("Departure and comparison").click();
  await mode(page, "Canyon").check();
  await click(page, "Show briefing");
  await expect(page.getByText("Shared incidents · 1")).toBeVisible();
  await click(page, "Forecast periods");
  await page.getByText("US-89").click();
  await expect(page.getByText(/Snow/)).toBeVisible();
  await click(page, "Show map");
  await click(page, "Traffic events · Detour");
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(360);
  expect(errors).toEqual([]);
});
test("draw, undo, import, pin and preview without committing stale draft", async ({ page }) => {
  const errors = await setup(page, { phone: true });
  await click(page, "Routes");
  await page.getByRole("combobox", { name: "Coverage", exact: true }).first().selectOption("corridor");
  for (const [x, y] of [
    [50, 60],
    [65, 69],
  ])
    await page.locator("svg.edit").click({ position: { x, y } });
  await click(page, "Undo");
  await click(page, "Redo");
  await page.getByText("GeoJSON", { exact: true }).click();
  await mode(page, "Import line geometry").fill('{"type":"LineString","coordinates":[[-111,40],[-112,41]]}');
  await click(page, "Use GeoJSON");
  await click(page, "Reverse");
  await page.getByText("Traffic cameras", { exact: true }).last().click();
  await page.locator("summary:visible").filter({ hasText: "Favorites" }).first().click();
  await click(page, "Find records");
  await mode(page, "East").check();
  await click(page, "Pin selection");
  await click(page, "Preview changes");
  await expect(page.getByText("24 estimated entities")).toBeVisible();
  await mode(page, "Records per feed").fill("7");
  await expect(page.getByRole("button", { name: "Save trip" })).toHaveCount(0);
  await click(page, "Preview changes");
  page.once("dialog", (d) => d.accept());
  await click(page, "Save trip");
  await expect
    .poll(() => page.evaluate(() => window.calls.filter((x) => x.type.endsWith("/apply")).length))
    .toBe(1);
  const data = await page.evaluate(() => window.calls.find((x) => x.type.endsWith("/apply")));
  expect(data.options.feed_options.cameras.pins).toEqual([{ id: "02", views: ["V1"] }]);
  expect(JSON.parse(data.options.corridor).coordinates[0][0]).toEqual([-112, 41]);
  expect(data.revision).toBe("a");
  expect(errors).toEqual([]);
});
test("notification preview never sends and duplicate starts disabled", async ({ page }) => {
  const errors = await setup(page);
  await click(page, "Notifications");
  await mode(page, "Profile name").fill("Weekday");
  await page.getByRole("combobox", { name: "Detail", exact: true }).selectOption("rich");
  await click(page, "Preview only");
  await expect(page.getByText("Morning")).toBeVisible();
  await click(page, "Send test");
  expect(await page.evaluate(() => window.calls.some((x) => x.op === "test"))).toBe(false);
  page.once("dialog", (d) => d.accept());
  await click(page, "Send test");
  expect(await page.evaluate(() => window.calls.find((x) => x.op === "test").confirm)).toBe(true);
  await click(page, "Save profile");
  await click(page, "Duplicate");
  await expect(mode(page, "Enable this rule")).not.toBeChecked();
  await expect(mode(page, "Profile name")).toHaveValue("Weekday (2)");
  expect(errors).toEqual([]);
});
test("Spanish navigation and hot permission revocation", async ({ page }) => {
  const errors = await setup(page, { language: "es" });
  await click(page, "Notificaciones");
  await expect(mode(page, "Perfil")).toBeVisible();
  await page.evaluate(
    () =>
      (document.querySelector("udot-utah-panel").hass = {
        ...window.hass,
        user: { id: "guest", is_admin: false },
      }),
  );
  await expect(page.getByText("Se requiere acceso de administrador.")).toBeVisible();
  expect(errors).toEqual([]);
});

test("illustrated guide uses local synthetic reports and a private card", async ({ page }) => {
  const errors = await setup(page);
  await page.setViewportSize({ width: 880, height: 1200 });
  await page.evaluate(() => {
    const h = window.hass,
      call = h.callWS;
    const entries = {
      "Road weather stations": "5",
      "Full closure reported": "Yes",
      "Closures in window": "0",
      "Lowest pavement": "29 °F",
      "Highest gust": "18 mph",
      "Recent plows": "2",
    };
    const entities = Object.entries(entries).map(([name, state], i) => {
      const id = "sensor.example_" + i;
      h.entities[id] = { platform: "udot_utah", config_entry_id: "0" };
      h.states[id] = { attributes: { friendly_name: name }, state };
      return id;
    });
    const card = document.querySelector("udot-utah-trip");
    card.style.cssText = "display:block;max-width:410px;background:white";
    card.setConfig({ title: "Parleys Canyon · Example", entities });
    h.callWS = async (m) => {
      if (m.service === "get_trip_summary") {
        const now = "2026-01-15T14:05:00Z";
        const reading = (value, unit) => ({ value, unit, updated_at: now, eligible: 5, excluded: 0 });
        return {
          response: {
            summary: "One closure is scheduled. No published closure window includes your departure.",
            sources: {
              events: {
                status: "complete",
                matching_records: 4,
                last_success: now,
                full_closures: {
                  omitted_details: 0,
                  records: [
                    {
                      roadway: "I-80",
                      direction: "Eastbound",
                      location: "Example canyon",
                      phase: "scheduled",
                      lanes_affected: "All lanes",
                      start: "2026-01-15T17:00:00Z",
                      end: "2026-01-15T19:00:00Z",
                    },
                  ],
                },
              },
            },
            winter: {
              lowest_surface: reading(29, "°F"),
              highest_gust: reading(18, "mph"),
              lowest_visibility: reading(4, "mi"),
            },
            evaluated_at: now,
            generated_at: now,
          },
        };
      }
      return call(m);
    };
  });
  await click(page, "Show briefing");
  await expect(page.getByText(/One closure is scheduled/)).toBeVisible();
  await page.locator("udot-utah-panel").screenshot({ path: "test-results/udot-briefing.png" });
  await page.locator("udot-utah-trip").screenshot({ path: "test-results/udot-card.png" });
  expect(errors).toEqual([]);
});

test("missing panel, stale browser and competing edits recover without applying a draft", async ({
  page,
}) => {
  const errors = await setup(page, { query: "?routes=1" });
  await page.evaluate(() => {
    const h = window.hass,
      call = h.callWS;
    let i = 0;
    h.callWS = async (m) => {
      if (m.type.endsWith("/scopes")) {
        switch (i++) {
          case 0:
            throw new Error("Hidden backend details");
          case 1:
            return { scopes: [] };
          case 2:
            return { scopes: [], version: "0.0.0" };
        }
      }
      if (m.type.endsWith("/preview")) throw { code: "stale_revision" };
      return call(m);
    };
    h.language = "en-CA";
    document.querySelector("udot-utah-panel").hass = { ...h, language: "en-AU" };
  });
  await expect(page.getByText("Hidden backend details")).toHaveCount(0);
  await click(page, "Retry");
  await expect(page.getByText(/Add or load/)).toBeVisible();
  const reset = (language) =>
    page.evaluate((value) => {
      document.querySelector("udot-utah-panel").hass = { ...window.hass, language: value };
    }, language);
  await reset("en-GB");
  await expect(page.getByText(/Refresh the browser/)).toBeVisible();
  await reset("en-US");
  await click(page, "Preview changes");
  await expect(page.getByText(/Saved settings changed/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Save trip" })).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("metric scopes, inherited geography and per-feed settings survive review", async ({ page }) => {
  const errors = await setup(page);
  await page.evaluate(() => {
    const h = window.hass,
      call = h.callWS;
    h.states["zone.home"] = { attributes: { latitude: 40, longitude: -111 } };
    h.callWS = async (m) => {
      if (m.type.endsWith("/scopes"))
        return {
          version: "2.0.0-rc.1",
          scopes: [
            {
              entry_id: "0",
              title: "Canyon",
              revision: "2",
              metric: true,
              options: {
                sources: ["events", "alerts"],
                latitude: 40,
                longitude: -111,
                radius_km: 50,
                freshness_minutes: { snowplows: 16 },
                feed_options: {
                  alerts: { regions: ["Utah"] },
                  events: { event_types: ["Fire"], limit: 5, is_unlocated_included: true },
                },
              },
            },
          ],
        };
      if (m.type.endsWith("/catalog")) return { records: [{ id: "a", title: "Location", camera_id: "cam" }] };
      if (m.type.endsWith("/preview")) {
        window.reviewed = m.options.feed_options;
        return {
          entities: 80,
          warnings: ["Wait"],
          feeds: {
            events: {
              available: true,
              matching: 4,
              selected: 2,
              entities: 6,
              last_success: "2026-01-01",
              samples: [],
            },
            alerts: { available: false, samples: [] },
          },
        };
      }
      return call(m);
    };
    document.querySelector("udot-utah-panel").hass = { ...h, language: "en-GB" };
  });
  await click(page, "Routes");
  const cover = page.getByRole("combobox", { name: "Coverage", exact: true });
  await select(page, "Follow a zone", "zone.home");
  await select(page, "Follow a zone", "");
  await mode(page, "Latitude").first().fill("40.2");
  await mode(page, "Longitude").first().fill("-111.5");
  await mode(page, "Radius (km)").fill("12");
  await cover.first().selectOption("statewide");
  await cover.first().selectOption("corridor");
  await expect(mode(page, "Buffer each side (km)")).toBeVisible();
  await cover.first().selectOption("radius");
  await page.getByText("Freshness limits in minutes").click();
  await page.getByRole("spinbutton", { name: "Snowplows" }).fill("20");
  await page.getByText("Traffic events", { exact: true }).last().click();
  const events = page
    .locator("details")
    .filter({ has: page.locator("summary", { hasText: "Traffic events" }) });
  await events.getByLabel("Record limit").fill("10");
  await events.getByLabel("Roads", { exact: true }).fill("I-15");
  await events.getByLabel("Severity (CSV)").fill("High");
  await events.getByLabel("Start milepost").fill("1");
  await events.getByLabel("End milepost").fill("3");
  await events.getByLabel("End milepost").fill("");
  await events.getByLabel("Start milepost").fill("");
  await events.getByText("Custom coverage", { exact: true }).click();
  // The details element mounts its controls on the asynchronous toggle event.
  // Wait for the feed's selector so we never change the trip-wide coverage.
  const eventCoverage = events.getByRole("combobox", { name: "Coverage", exact: true });
  await expect(eventCoverage).toHaveValue("");
  await eventCoverage.selectOption({ value: "radius" });
  await expect(events.getByLabel("Radius (km)")).toBeVisible();
  await eventCoverage.selectOption({ label: "Use trip coverage" });
  await expect(eventCoverage).toHaveValue("");
  await expect(events.getByLabel("Radius (km)")).toHaveCount(0);
  await expect(mode(page, "Radius (km)")).toHaveValue("12");
  await events.getByText("Favorites", { exact: true }).click();
  await click(page, "Find records");
  await click(page, "Pin selection");
  await click(page, "Find records");
  await click(page, "Pin selection");
  await click(page, "Unpin");
  await events.getByLabel("Record limit").fill("");
  await select(page, "Direction", "southbound");
  await select(page, "Direction", "");
  await select(page, "Reports without locations", "no");
  await click(page, "Preview changes");
  await expect(page.getByText("Pending", { exact: false })).toBeVisible();
  const reviewed = await page.evaluate(() => window.reviewed.events);
  for (const key of ["mode", "radius_km", "latitude", "longitude"]) expect(reviewed).not.toHaveProperty(key);
  await mode(page, "Public alerts").first().uncheck();
  await click(page, "Preview changes");
  await expect(page.getByText(/Feeds being removed/)).toBeVisible();
  await expect(page.getByText(/Filters and favorites to clear/)).toBeVisible();
  expect(await page.evaluate(() => window.reviewed.alerts)).toBeUndefined();
  const result = await page.evaluate(() => window.calls.filter((x) => x.type.endsWith("/apply")));
  expect(result).toHaveLength(0);
  expect(errors).toEqual([]);
});

test("visible local pictures and Companion notification links", async ({ page }) => {
  const errors = await setup(page, { query: "?notifications=1" });
  await expect(mode(page, "Profile name")).toBeVisible();
  const card = page.locator("udot-utah-trip");
  await card.evaluate((el) => {
    window.hass.states["camera.one"].attributes.entity_picture = "/api/camera_proxy/camera.one?image";
    el.setConfig({ entities: ["camera.one"], gallery: true, low_data: false });
  });
  await card.scrollIntoViewIfNeeded();
  await expect(card.getByText(/Loaded at/)).toBeVisible();
  await page.evaluate(() => {
    document.querySelector("udot-utah-trip").hass = { ...window.hass, user: { id: "new" }, states: {} };
  });
  await expect(card.locator("img")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("accessible narrow panels, captions and field labels", async ({ page }) => {
  const errors = await setup(page, { phone: true });
  await page.addScriptTag({ path: require.resolve("axe-core/axe.min.js") });
  for (const tab of ["Briefing", "Routes", "Notifications"]) {
    await click(page, tab);
    if (tab === "Routes") await select(page, "Coverage", "corridor");
    if (tab === "Notifications") await expect(mode(page, "Profile name")).toBeVisible();
    for (const dark of [false, true]) {
      const audit = await page.evaluate(async (dark) => {
        document.body.style.cssText = dark
          ? "background:#101818;--primary-text-color:#f4faf8;--secondary-text-color:#c3d7d2;--primary-color:#60b9bd;--card-background-color:#142928;color-scheme:dark"
          : "";
        const { violations } = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
        });
        return violations.map((v) => [v.id, v.nodes.map((n) => n.target)]);
      }, dark);
      expect(audit).toEqual([]);
    }
  }
  expect(errors).toEqual([]);
});

const select = (p, name, value) => p.getByRole("combobox", { name, exact: true }).first().selectOption(value);

test("new notification presets respect the selected trip and stale destinations remain isolated", async ({
  page,
}) => {
  const errors = await setup(page);
  await select(page, "Trip for briefing and route editor", "1");
  await page.evaluate(() => {
    const h = window.hass,
      call = h.callWS;
    h.callWS = async (msg) => {
      if (msg.op === "list")
        return {
          profiles: [
            {
              id: "old",
              scopes: ["lost"],
              enabled: false,
              style: "private",
              destination: "notify.old",
              language: "en",
              triggers: ["closure"],
              name: "Previous",
            },
          ],
          decisions: [],
          destinations: ["persistent_notification.create"],
        };
      return call(msg);
    };
  });
  await click(page, "Notifications");
  await select(page, "Notification profile", "old");
  await expect(page.getByLabel(/Unavailable trip/)).toBeChecked();
  await expect(page.getByRole("option", { name: "Unavailable · notify.old" })).toHaveCount(1);
  await select(page, "New from preset", "closures");
  await expect(page.getByRole("option", { name: /notify.old/ })).toHaveCount(0);
  await expect(mode(page, "Canyon")).toBeChecked();
  await expect(mode(page, "Commute")).not.toBeChecked();
  await click(page, "Preview only");
  expect(await page.evaluate(() => window.calls.find((m) => m.op === "preview").profile.scopes)).toEqual([
    "1",
  ]);
  // Server-side validation can include internal details. Only show a safe
  // recovery message to the user and keep their current draft editable.
  await page.evaluate(() => {
    const h = window.hass;
    h.callWS = async (m) => {
      throw {
        code: m.op ? "invalid_settings" : "invalid_scope",
        message: "internal-only test detail",
      };
    };
  });
  await click(page, "Preview only");
  await expect(page.getByText(/Check your profile/)).toBeVisible();
  await click(page, "Routes");
  await click(page, "Preview changes");
  await expect(page.getByText(/Check the coverage/)).toBeVisible();
  await expect(page.getByText(/internal-only/)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test.describe("touch drawing", () => {
  test.use({ hasTouch: true });
  test("selecting a vertex preserves its exact coordinates and zoom retains keyboard focus", async ({
    page,
  }) => {
    const errors = await setup(page, { phone: true, query: "?routes=1" });
    await select(page, "Coverage", "corridor");
    const canvas = page.locator("svg.edit");
    await canvas.tap({ position: { x: 75, y: 55 } });
    await canvas.tap({ position: { x: 160, y: 115 } });
    await page.getByText("GeoJSON", { exact: true }).click();
    const geometry = mode(page, "Import line geometry");
    const before = await geometry.inputValue();
    await page.locator("[data-vertex]").first().tap();
    await expect(geometry).toHaveValue(before);
    const zoom = page.getByRole("button", { name: "Zoom in", exact: true });
    await zoom.focus();
    await zoom.press("Enter");
    await expect(zoom).toBeFocused();
    expect(errors).toEqual([]);
  });
});

test("edit numeric coordinates, split and recover from invalid geometry", async ({ page }) => {
  const errors = await setup(page);
  await click(page, "Routes");
  await select(page, "Coverage", "corridor");
  await click(page, "Append");
  await expect(page.getByText(/Use valid GeoJSON/)).toBeVisible();
  await page.getByText("GeoJSON", { exact: true }).click();
  const area = mode(page, "Import line geometry");
  for (const invalid of [
    { type: "Polygon" },
    { type: "LineString", coordinates: [[0, 1]] },
    {
      type: "LineString",
      coordinates: [
        [1, 2],
        [3, 190],
      ],
    },
    {
      type: "MultiLineString",
      coordinates: [
        [
          [0, 0],
          ["1", "2"],
        ],
      ],
    },
    { type: "Feature", geometry: { type: "Feature", geometry: { type: "Feature", geometry: null } } },
  ]) {
    await area.fill(JSON.stringify(invalid));
    await click(page, "Use GeoJSON");
    await expect(page.getByText(/Use valid GeoJSON/)).toBeVisible();
  }
  await area.fill(
    JSON.stringify({
      type: "FeatureCollection",
      features: [
        {
          type: "Feature",
          geometry: {
            type: "MultiLineString",
            coordinates: [
              [
                [-111, 40],
                [-112, 41],
                [-112, 40],
                [-113, 40],
              ],
            ],
          },
        },
      ],
    }),
  );
  await click(page, "Use GeoJSON");
  await mode(page, "Point").fill("3");
  await mode(page, "Point").press("Enter");
  await mode(page, "Point").blur();
  await click(page, "Split");
  await select(page, "Line", "1");
  await click(page, "Later");
  await click(page, "Earlier");
  await mode(page, "Longitude").fill("-111.7");
  await mode(page, "Latitude").fill("40.5");
  await click(page, "Replace");
  await click(page, "Append");
  await click(page, "Delete point");
  await click(page, "New line");
  await click(page, "Delete line");
  for (const c of ["Zoom in", "Zoom out", "Pan west", "Pan south", "Pan east", "Pan north", "Fit"])
    await click(page, c);
  await mode(page, "Buffer each side (mi)").fill("2");
  await mode(page, "Buffer each side (mi)").blur();
  const vertex = page.locator("[data-vertex]").first();
  const box = await vertex.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + 35, box.y + 25);
  await page.mouse.up();
  await click(page, "Preview changes");
  const msg = await page.evaluate(() => window.calls.find((x) => x.type.endsWith("/preview")));
  expect(msg.options.buffer_mi).toBe(2);
  expect(JSON.parse(msg.options.corridor).coordinates).toHaveLength(2);
  expect(errors).toEqual([]);
});

test("transfer controls protect private exports and never save imports", async ({ page }) => {
  const errors = await setup(page);
  await click(page, "Routes");
  const fold = () => page.getByText("Copy or transfer saved settings").click();
  await fold();
  await click(page, "Export private route");
  expect(await page.evaluate(() => window.calls.some((x) => x.type.endsWith("/export")))).toBe(false);
  for (const name of ["Export preset", "Export private route"]) {
    if (name.startsWith("Export private")) page.once("dialog", (d) => d.accept());
    const download = page.waitForEvent("download");
    await click(page, name);
    expect((await download).suggestedFilename()).toMatch(/.json$/);
  }
  await click(page, "Import draft");
  await expect(page.getByText(/Couldn’t complete/)).toBeVisible();
  await mode(page, "JSON file").setInputFiles({
    name: "preset.json",
    mimeType: "application/json",
    buffer: Buffer.from("{}"),
  });
  await click(page, "Import draft");
  await expect(page.getByText(/Unsaved draft/)).toBeVisible();
  await click(page, "Discard");
  await fold();
  await click(page, "Duplicate");
  page.once("dialog", (d) => d.accept("New trip"));
  await click(page, "Duplicate");
  await expect(page.getByRole("combobox", { name: /Trip for briefing/ })).toHaveValue("1");
  expect(await page.evaluate(() => window.calls.some((x) => x.type.endsWith("/apply")))).toBe(false);
  expect(errors).toEqual([]);
});

test("notification presets, schedule filters and delivery controls", async ({ page }) => {
  const errors = await setup(page);
  await click(page, "Notifications");
  await click(page, "Save profile");
  await expect(page.getByText(/Choose a name/)).toBeVisible();
  for (const value of ["closures", "digest", "canyon", "commute"])
    await select(page, "New from preset", value);
  await page.getByText("Timing and quiet hours").click();
  await mode(page, "Mon").uncheck();
  await mode(page, "Messages per 10 min").fill("5");
  await mode(page, "Cooldown (min)").fill("");
  await page.getByText("Report changes").click();
  await mode(page, "Skip empty digests").check();
  await mode(page, "Closure withdrawn").check();
  await mode(page, "Enable this rule").check();
  await click(page, "Preview only");
  await expect(page.getByText(/Also covered by/)).toBeVisible();
  await click(page, "Save profile");
  expect(await page.evaluate(() => window.calls.some((x) => x.op === "save"))).toBe(false);
  page.once("dialog", (d) => d.accept());
  await click(page, "Save profile");
  for (const op of ["Acknowledge", "Snooze", "Mute", "Unmute", "Delete"]) {
    if (["Acknowledge", "Snooze"].includes(op)) await page.getByText("Recent decisions").click();
    if (op === "Acknowledge") await expect(page.getByText(/Report changed before delivery/)).toBeVisible();
    page.once("dialog", (d) => d.accept());
    await click(page, op);
  }
  const data = await page.evaluate(() => window.calls.filter((x) => x.type.endsWith("/notifications")));
  expect(data.map((x) => x.op)).toEqual([
    "list",
    "preview",
    "save",
    "ack",
    "snooze",
    "mute",
    "unmute",
    "delete",
  ]);
  expect(data.find((x) => x.op === "save").profile).toMatchObject({
    name: "Weekday commute",
    days: [1, 2, 3, 4],
    kinds: ["closure_withdrawn"],
    only_changes: true,
    burst: 5,
  });
  expect(errors).toEqual([]);
});

test("dashboard editor, visible state changes, failed stills and sensitive links", async ({ page }) => {
  const errors = await setup(page);
  const card = page.locator("udot-utah-trip");
  await page.evaluate(() => {
    const card = document.querySelector("udot-utah-trip");
    const type = customElements.get("udot-utah-trip");
    const editor = type.getConfigForm();
    if (!editor.schema.every((field) => editor.computeLabel(field)))
      throw Error("Missing visual editor labels");
    card.setConfig(type.getStubConfig(window.hass));
    card.addEventListener("hass-more-info", (e) => (window.more = e.detail.entityId));
  });
  await card.getByRole("button", { name: /Reports/ }).click();
  expect(await page.evaluate(() => window.more)).toBe("sensor.traffic");
  await card.evaluate((el) => el.setConfig({ compact: true, entities: ["sensor.hidden"] }));
  await expect(page.getByText(/Choose a visible/)).toBeVisible();
  await page.evaluate(() => {
    const h = window.hass;
    const c = document.querySelector("udot-utah-trip");
    const ids = [];
    for (let n = 0; n < 101; n++) {
      const id = "sensor.example_" + n;
      h.entities[id] = { platform: "udot_utah", config_entry_id: "0" };
      h.states[id] = { state: "12", attributes: {} };
      ids.push(id);
    }
    c.setConfig({ compact: true, entities: ids });
    c.hass = h;
  });
  await expect(card.getByText(/Showing up to/)).toBeVisible();
  await card.evaluate((el) => el.setConfig({ entities: ["camera.one"], gallery: true, low_data: false }));
  await card.scrollIntoViewIfNeeded();
  await expect(card.getByText("Still unavailable")).toBeVisible();
  await card.evaluate((el) => {
    window.hass.states["camera.one"] = {
      state: "idle",
      last_updated: "1",
      attributes: { entity_picture: "https://invalid.example/still.jpg" },
    };
    el.hass = window.hass;
  });
  await expect(card.locator("img")).toHaveCount(0);
  await page.evaluate(() => {
    const c = document.querySelector("udot-utah-trip");
    c.remove();
    document.body.append(c);
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(errors).toEqual([]);
});

test("local layers show full lines, clusters, missing states and unknown overlap", async ({ page }) => {
  const errors = await setup(page);
  await page.evaluate(() => {
    const h = window.hass,
      call = h.callWS;
    h.callWS = async (m) => {
      if (m.service === "get_geojson") {
        const features = [
          ["Point", [-111, 40]],
          ["Point", [-111, 40]],
          ["Point", [-111, 40]],
          [
            "LineString",
            [
              [-112, 41],
              [-112, 40],
            ],
            "reported_detour",
          ],
          [
            "MultiLineString",
            [
              [
                [-111, 40],
                [-112, 40],
              ],
            ],
            "reported_trail",
          ],
        ].map(([type, coordinates, geometry_role], i) => ({
          properties: { title: "Site " + i, geometry_role, source: i === 3 ? "events" : "snowplows" },
          geometry: { type, coordinates },
          id: String(i),
        }));
        return { response: { features, omitted: 5, unavailable_feeds: ["weatherstations"] } };
      }
      if (m.service === "compare_trips") {
        const a = {
          summary: "Partial feed",
          sources: { events: { matching_records: null, status: "unavailable" } },
          winter: { highest_pass_gust: { value: null, excluded: null }, pavement_freezing: { value: false } },
        };
        return {
          response: {
            shared_events: null,
            trips: {
              0: a,
              1: { ...a, winter: { nearest_plow: { value: 7 }, pavement_freezing: { value: true } } },
            },
          },
        };
      }
      if (m.service === "get_forecast")
        return { response: { is_available: false, segments: [{ periods: [] }] } };
      return call(m);
    };
  });
  await page.getByText("Departure and comparison").click();
  await mode(page, "Canyon").check();
  await mode(page, "Departure in device time").fill("2026-12-20T09:00");
  await click(page, "Show briefing");
  await expect(page.getByText("Shared incidents · Unknown")).toBeVisible();
  await click(page, "Forecast periods");
  await expect(page.getByText("Forecast unavailable")).toBeVisible();
  await mode(page, "Include plow trails").check();
  await mode(page, "Include detours").check();
  await click(page, "Show map");
  await click(page, "Snowplows · Site 4 · Trail");
  await click(page, "Zoom in");
  await click(page, "Zoom out");
  await click(page, "Fit");
  await select(page, "Layer", "events");
  await click(page, "Traffic events · Site 3 · Detour");
  await expect(page.locator('polyline[stroke-dasharray="8 4"]')).toHaveCount(1);
  expect(errors).toEqual([]);
});
