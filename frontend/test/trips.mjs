// Copyright 2026 - Foobucket

/** All requests stay inside the isolated Home Assistant fixture. */
export function runTripTests(test, expect, setup, click, mode, select, axePath) {
  const panel = (p) => p.locator("udot-utah-panel");
  const act = async (p, name) => p.getByRole("button", { name }).first().click();
  const audit = async (page) => {
    await page.addScriptTag({ path: axePath });
    expect(
      await page.evaluate(async () => {
        const { violations } = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
        });
        return violations.map((v) => [v.id, v.nodes.map((n) => n.target)]);
      }),
    ).toEqual([]);
  };

  async function trip(page, language = "en") {
    const errors = await setup(page, { language, phone: true });
    await page.setViewportSize({ width: 320, height: 760 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.evaluate(() => {
      const h = window.hass,
        call = h.callWS;
      h.locale = { time_format: "24" };
      const start = "2030-01-15T14:30:00Z",
        end = "2030-01-15T15:00:00Z";
      const report = {
        id: "EV1",
        roadway: "I-80",
        direction: "East",
        location: "Parleys",
        updated_at: start,
        interval_count: 1,
        start,
        end,
        lanes_affected: "One lane",
        restriction: "Posted restriction",
      };
      const reading = {
        eligible: 2,
        excluded: 3,
        max_age_minutes: 30,
        source: "weatherstations",
        coverage: "partial",
        updated_at: start,
        station: "Canyon",
        record_id: "007",
        unit: "°F",
        value: 29,
      };
      window.fixture = { revision: "a", status: "complete", records: [report], boundary: "end" };
      const response = (request, key, ids) => {
        const config = window.fixture;
        const duration = request.duration_minutes ?? 35;
        const base = Date.parse(request.departure ?? "2030-01-15T14:10:00Z");
        const choices = request.offsets.map((offset, i) => {
          const time = base + offset * 60000;
          const records = config.records.map((r, j) => ({
            ...r,
            trips: config.nullTrips ? null : j === 0 ? ids : [key],
            overlap_seconds: [900, 1800, 1200][i],
          }));
          return {
            departure: new Date(time).toISOString(),
            end: new Date(time + duration * 60000).toISOString(),
            next_boundary: config.boundary === "end" ? end : start,
            boundary_type: config.boundary,
            unknown_flags: 2,
            unknown_timing: 1,
            omitted_details: config.omitted ?? 0,
            overlaps: config.status === "complete" ? records.length : null,
            records,
          };
        });
        const events = {
          last_success: start,
          status: config.status,
          matching_records: 3,
          full_closures: { records: [{ ...report, phase: "scheduled" }], omitted_details: 1 },
        };
        return {
          summary: "Example departure",
          generated_at: start,
          evaluated_at: start,
          sources: {
            events,
            mountainpasses: {
              ...events,
              full_closures: null,
              passes: [
                { id: "P1", name: "Summit", recent: true, surface_status: "Damp", updated_at: start },
                { id: "P2", recent: false },
              ],
              omitted_passes: 1,
            },
          },
          winter: {
            lowest_surface: reading,
            nearest_plow: {
              ...reading,
              reference: "corridor",
              source: "snowplows",
              unit: "mi",
              value: 2.5,
              record_id: "P3",
            },
            recent_plows: { ...reading, reference: "center", record_id: null, unit: null },
          },
          plan: {
            duration_minutes: duration,
            last_success: config.status === "disabled" ? null : "2030-01-15T14:26:00Z",
            different_filters: ids.length > 1,
            different_snapshots: ids.length > 1,
            status: config.status,
            revision: config.revision,
            route_order: key === "0",
            unknown_directions: key === "0" ? 0 : 2,
            choices,
            evidence: {
              roadconditions: {
                records: [{ ...report, adverse: true, details: ["Snow"] }],
                omitted_details: 2,
              },
              alerts: { records: [], omitted_details: 0 },
              events: {
                records: [
                  {
                    ...report,
                    direction: null,
                    details: ["MP 123", "MP 127", "Speed · 45 mph"],
                    limits: [
                      { field: "height", unit: "ft", value: 12 },
                      { field: "weight", unit: "t", value: 4.5 },
                      { field: "speed", unit: "mph", value: 45 },
                      { field: "width", unit: "in", value: 120 },
                      { field: "length", unit: "m", value: 0 },
                    ],
                  },
                  {
                    ...report,
                    id: "EV2",
                    details: ["Speed · 45 mph"],
                    limits: [{ field: "speed", unit: "mph", value: 45 }],
                  },
                ],
                omitted_details: 0,
              },
              forecast: {
                records: [{ ...report, adverse: true, details: ["3 to 6 hours · Yellow · Fog"] }],
                omitted_details: 0,
              },
              messagesigns: {
                records: [{ id: "SIGN", details: ["Line one\nLine two", "Second page"] }],
                omitted_details: 0,
              },
            },
          },
        };
      };
      h.callWS = async (m) => {
        const result = await call(m);
        const d = m.service_data;
        if (m.service === "get_trip_summary")
          return { response: response(d, d.config_entry_id, [d.config_entry_id]) };
        if (m.service === "compare_trips")
          return {
            response: {
              trips: Object.fromEntries(
                d.config_entry_ids.map((id) => [id, response(d, id, d.config_entry_ids)]),
              ),
              shared_events: 2,
              unique_events: { 0: 0, 1: 1 },
            },
          };
        if (m.service === "get_report") {
          const record = {
            title: "Weather sample",
            attributes: { surface_temp: 29, precipitation: "Rain" },
            measurement_units: { surface_temp: "°F" },
          };
          return {
            response: {
              record: window.missing ? null : { ...record, details_omitted: d.record_id === "P1" },
              is_available: window.missing !== "unavailable",
            },
          };
        }
        if (m.service === "get_forecast") {
          const f = result.response;
          f.segments[0].first_yellow_or_red = 0;
          f.segments[0].periods.push({ condition: "Red" });
          if (window.emptyForecast) f.segments = [];
        }
        if (m.type.endsWith("/health"))
          return {
            sources: {
              events: {
                status: "paused",
                http_starts: 4,
                cache_hits: 6,
                last_success: start,
                age_s: 90,
                due_in_s: 3,
              },
              alerts: { status: "ready", age_s: null, due_in_s: null },
            },
          };
        return result;
      };
    });
    return errors;
  }

  test("compare departures, inspect evidence and open a future watch without sending", async ({ page }) => {
    const errors = await trip(page);
    await page.getByText("Departure and comparison").click();
    const duration = mode(page, "Drive minutes for this comparison");
    const third = mode(page, "Third departure (+ min)");
    for (const value of ["721", "-4", "0.5"]) {
      await duration.fill(value);
      await click(page, "Show briefing");
      await expect(page.getByText(/Use whole minutes/)).toBeVisible();
    }
    await duration.fill("35");
    await third.fill("15");
    await click(page, "Show briefing");
    await expect(page.getByText(/Use whole minutes/)).toBeVisible();
    await third.fill("30");
    await click(page, "Show briefing");
    await expect(page.locator(".trip-choice")).toHaveCount(3);
    await expect(page.getByText(/4 min. ago/)).toBeVisible();
    for (const [i, n] of [15, 30, 20].entries()) {
      const card = page.locator(".trip-choice").nth(i);
      await expect(card.getByText("Time overlapping · " + n + " min")).toBeVisible();
      await card.locator("summary").click();
      await expect(card.getByText("Overlap · " + n + " min")).toBeVisible();
      await expect(card.getByText("Timing unknown · 1")).toBeVisible();
    }
    const request = await page.evaluate(() => window.calls.at(-1).service_data);
    expect(request).toMatchObject({ offsets: [0, 15, 30], duration_minutes: 35 });
    await act(page, /Check posted end/);
    expect(await page.evaluate(() => window.calls.at(-1).service_data.departure)).toBe(
      "2030-01-15T15:00:00.000Z",
    );
    await click(page, "View report 007");
    await expect(page.getByText(/Pavement · 29 °F/)).toBeVisible();
    await click(page, "Hide report");
    await page.getByText("Pass observations").click();
    await click(page, "View report P1");
    await expect(page.getByText(/Details omitted/)).toBeVisible();
    for (const [state, label] of [
      ["unavailable", "Feed unavailable."],
      ["missing", "No longer matching this trip."],
    ]) {
      await page.evaluate((value) => (window.missing = value), state);
      await click(page, "View report P2");
      await expect(page.getByText(label)).toBeVisible();
    }
    await click(page, "Canyon briefing");
    await expect(panel(page).getByText("Load visible views")).toBeVisible();
    await expect(page.getByText(/Page 1 · Line one/)).toHaveText("Page 1 · Line one\nLine two");
    await page.getByText("US-89").click();
    await expect(page.getByText(/First yellow/)).toBeVisible();
    await page.evaluate(() => (window.emptyForecast = true));
    await click(page, "Forecast periods");
    await expect(page.getByText(/No forecast for/)).toBeVisible();
    await click(page, "Feed health");
    await expect(page.getByText(/Paused by provider/)).toBeVisible();
    await expect(page.getByText(/Cache hits · 6/)).toBeVisible();
    await act(page, /Follow this departure/);
    await expect(mode(page, "Profile name")).toBeVisible();
    expect(await page.evaluate(() => window.calls.filter((m) => m.op && m.op !== "list"))).toEqual([]);
    expect(errors).toEqual([]);
  });

  for (const es of [false, true])
    test("compare only posted dimensions and weight locally · " + (es ? "es" : "en"), async ({ page }) => {
      const errors = await trip(page, es ? "es-MX" : "en");
      await click(page, es ? "Mostrar resumen" : "Show briefing");
      await click(page, es ? "Resumen de montaña" : "Canyon briefing");
      const form = panel(page).locator("details[data-optional]");
      await expect(form).toHaveCount(1);
      await expect(form).not.toHaveAttribute("open", "");
      await expect(page.getByText(es ? "Sentido desconocido." : "Direction unknown.")).toBeVisible();
      // Opening the canyon loads the gallery module before asking for the
      // forecast. Count requests only after that asynchronous setup is done.
      await expect
        .poll(() => page.evaluate(() => window.calls.some((m) => m.service === "get_forecast")))
        .toBe(true);
      const calls = await page.evaluate(() => window.calls.length);
      await form.locator("summary").press("Enter");
      await expect(form.getByRole("spinbutton")).toHaveCount(2);
      const height = form.getByRole("spinbutton", { name: es ? "Altura (ft)" : "Height (ft)" });
      await height.fill("-1");
      await expect(form.getByText(es ? /número positivo/ : /positive number/)).toBeVisible();
      await height.fill("11.99");
      await expect(form.getByText(es ? /es mayor/ : /is higher/)).toBeVisible();
      await height.fill("12");
      const atOrBelow = form.getByText(es ? /igual o inferior/ : /at or below/);
      await expect(atOrBelow).toHaveCount(1);
      await form.getByRole("spinbutton", { name: es ? "Peso (t)" : "Weight (t)" }).fill("4.51");
      await expect(atOrBelow).toHaveCount(2);
      await height.fill("");
      await expect(atOrBelow).toHaveCount(1);
      if (es) await audit(page);
      expect(await page.evaluate(() => window.calls.length)).toBe(calls);
      await click(page, es ? "Mostrar resumen" : "Show briefing");
      await expect(form.getByRole("spinbutton").last()).toHaveValue("");
      expect(errors).toEqual([]);
    });
  test("baseline tracks edits, elapsed windows, omissions, lost coverage and revision changes", async ({
    page,
  }) => {
    await page.clock.install();
    const errors = await trip(page);
    const show = () => click(page, "Show briefing");
    const mark = () => click(page, "Mark first departure for 15 min");
    await show();
    await mark();
    await expect(page.getByText("Changes since marking")).toBeVisible();
    await page.evaluate(() => {
      const f = window.fixture;
      f.records[0].lanes_affected = "Two lanes";
      f.records.push(
        { ...f.records[0], id: "EV2", interval_count: 2 },
        { ...f.records[0], id: "EV3", end: "2030-01-15T14:00:00Z" },
      );
    });
    await show();
    await expect(page.getByText(/Longest overlap/)).toHaveCount(3);
    await page.getByText("Changes since marking").click();
    await expect(page.getByText(/Amended ·/)).toBeVisible();
    await expect(page.getByText(/New overlap ·/)).toHaveCount(2);
    await click(page, "Clear marker");
    await mark();
    await page.evaluate(() => (window.fixture.records = []));
    await show();
    await page.getByText("Changes since marking").click();
    await expect(page.getByText(/Posted window elapsed ·/)).toBeVisible();
    await expect(page.getByText(/No longer overlaps ·/)).toHaveCount(2);
    await page.evaluate(() => (window.fixture.revision = "b"));
    await show();
    await expect(page.getByText(/marker reset/)).toBeVisible();
    await mark();
    await page.evaluate(() => (window.fixture.omitted = 3));
    await show();
    await expect(page.getByText(/marker reset/)).toBeVisible();
    await page.evaluate(() => Object.assign(window.fixture, { omitted: 0, status: "complete" }));
    await show();
    await mark();
    await page.evaluate(() => (window.fixture.status = "incomplete"));
    await show();
    await expect(page.getByText(/Incomplete closure/)).toBeVisible();
    await page.evaluate(() => (window.fixture.status = "complete"));
    await show();
    await mark();
    await page.clock.fastForward(901000);
    await expect(page.getByText("Mark first departure for 15 min")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("Spanish instant comparison shows unknown sources, route coverage and keyboard settings", async ({
    page,
  }) => {
    const errors = await trip(page, "es-MX");
    await page.getByText("Salida y comparación").click();
    await mode(page, "Minutos de viaje para esta comparación").fill("0");
    await mode(page, "Tercera salida (+ min)").fill("");
    await mode(page, "Canyon").check();
    await page.evaluate(() => {
      const f = window.fixture;
      f.boundary = "start";
      f.records.push({ ...f.records[0], id: "EV2" });
      f.omitted = 1;
    });
    await click(page, "Mostrar resumen");
    await expect(page.locator(".trip-choice")).toHaveCount(4);
    await expect(page.getByText(/Los filtros son distintos/)).toHaveCount(2);
    await page.locator(".trip-choice summary").first().press("Enter");
    await expect(page.getByText(/Todos los viajes · Commute, Canyon/).first()).toBeVisible();
    await expect(page.getByText(/Solo · Commute/).first()).toBeVisible();
    await audit(page);
    await page.evaluate(() => (window.fixture.nullTrips = true));
    await click(page, "Mostrar resumen");
    await expect(page.getByText(/Coincidencia entre viajes desconocida/).first()).toBeVisible();
    await page.evaluate(() => (window.fixture.status = "unavailable"));
    await click(page, "Mostrar resumen");
    await expect(page.getByText(/No hay información sobre cierres/)).toHaveCount(2);
    await page.evaluate(() => (window.fixture.status = "disabled"));
    await click(page, "Mostrar resumen");
    await expect(page.getByText(/Incidentes desactivados/)).toHaveCount(2);
    expect(await page.evaluate(() => document.body.scrollWidth)).toBe(320);
    await page.getByRole("button", { name: "Revisar ajustes del viaje" }).last().press("Enter");
    await expect(page.getByRole("combobox", { name: "Viaje para resumen y editor" })).toHaveValue("1");
    await expect(mode(page, "Registros por fuente")).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("search and keyboard paging cover every member of a dense local map", async ({ page }) => {
    const errors = await setup(page, { phone: true });
    await page.evaluate(() => {
      const h = window.hass,
        call = h.callWS;
      const features = Array.from({ length: 1500 }, (_, i) => ({
        id: "event:" + (10000 + i),
        properties: {
          source: "events",
          title: "Report " + i,
          roadway: "I-15",
          direction: "NB",
          location: i === 0 ? "Summit" : "Canyon",
          mp_start: 298,
          mp_end: 288,
        },
        geometry: { type: "Point", coordinates: [-111, 40] },
      }));
      h.callWS = async (m) =>
        m.service === "get_geojson"
          ? { response: { features, unavailable_feeds: [], omitted: 2, unmapped: 4 } }
          : call(m);
    });
    await click(page, "Show map");
    const search = mode(page, "Search road, location, report ID or milepost");
    const controls = panel(page).locator(".list button");
    await expect(controls).toHaveCount(25);
    await expect(page.getByText("Reports without geometry · 4")).toBeVisible();
    await page.locator("circle.marker").first().click();
    await expect(page.getByText(/In this group · 1–25 of 1500/)).toBeVisible();
    await page.getByRole("button", { name: "Next results" }).press("Enter");
    await expect(controls.first()).toBeFocused();
    await expect(controls.first()).toContainText("Report 25");
    await click(page, "Previous results");
    await click(page, "Show all results");
    for (const term of ["I-15", "294", "Summit", "event:11499", "absent"]) {
      await search.fill(term);
      await expect(controls).toHaveCount(
        term === "absent" ? 0 : term === "Summit" || term === "event:11499" ? 1 : 25,
      );
    }
    await search.fill("event:11499");
    await controls.first().press("Enter");
    await click(page, "Show map");
    await expect(search).toHaveValue("event:11499");
    await expect(controls.first()).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByText("Filtered out · 1499")).toBeVisible();
    await audit(page);
    expect(errors).toEqual([]);
  });

  test("a delayed automatic refresh preserves focus and dirty route and profile edits survive a language change", async ({
    page,
  }) => {
    await page.clock.install();
    const errors = await setup(page);
    await select(page, "Trip for briefing and route editor", "1");
    await page.evaluate(() => {
      const call = window.hass.callWS;
      window.hass.callWS = async (m) => {
        if (m.service === "get_trip_summary") await new Promise((resolve) => (window.delayed = resolve));
        return call(m);
      };
    });
    await page.clock.fastForward(61000);
    const details = page.getByText("Matching reports and last complete fetch");
    await details.focus();
    await page.evaluate(() => window.delayed());
    await expect(details).toBeFocused();
    await click(page, "Routes");
    const minutes = mode(page, "Drive duration in minutes (optional)");
    await minutes.fill("750");
    await click(page, "Preview changes");
    await expect(page.getByText("Save trip")).toHaveCount(0);
    await minutes.fill("30");
    const language = (lang) =>
      panel(page).evaluate((host, language) => (host.hass = { ...window.hass, language }), lang);
    await language("es");
    await expect(minutes).toBeFocused();
    await click(page, "Discard");
    await expect(minutes).toHaveValue("30");
    await expect(page.getByRole("combobox", { name: "Trip for briefing and route editor" })).toHaveValue("1");
    page.once("dialog", (d) => d.accept());
    await click(page, "Notifications");
    await mode(page, "Perfil").fill("Viaje de invierno");
    await language("en");
    await expect(mode(page, "Perfil")).toHaveValue("Viaje de invierno");
    await expect(mode(page, "Perfil")).toBeFocused();
    await panel(page).evaluate(
      (el) => (el.hass = { ...window.hass, user: { id: "other", is_admin: false } }),
    );
    await expect(page.getByText(/Administrator access required/)).toBeVisible();
    await expect(mode(page, "Perfil")).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test("a missing pinned view stays reserved through explanations and explicit replacement", async ({
    page,
  }) => {
    const errors = await setup(page, { language: "es" });
    await page.evaluate(() => {
      const call = window.hass.callWS;
      window.hass.callWS = async (m) => {
        const result = await call(m);
        if (m.type.endsWith("/scopes")) {
          for (const s of result.scopes)
            s.options.feed_options = { cameras: { pins: [{ id: "042", views: ["B"] }] } };
        }
        if (m.type.endsWith("/preview")) {
          const camera = {
            available: true,
            selected: 1,
            matching: 2,
            excluded: 3,
            entities: 1,
            reasons: { corridor: 2, missing_direction: 1, reserved: 1 },
            samples: [{ title: "Camera 42", reasons: ["favorite", "override", "direction"] }],
            favorites: [{ id: "042", view: "B", reason: "missing_view" }],
          };
          return {
            previous_entities: 2,
            entities: 152,
            large_selection: true,
            warnings: ["Message that should never appear"],
            feeds: {
              cameras: camera,
              events: { ...camera, matching: 0, samples: [], favorites: [] },
              forecast: { ...camera, matching: 0, excluded: 0, samples: [], favorites: [] },
            },
          };
        }
        if (m.type.endsWith("/catalog")) {
          if (m.search === "unknown") return { records: [], available: false };
          if (!m.search) return { records: [], available: true };
          return {
            total: 2,
            available: true,
            next_offset: m.offset ? null : 1,
            records: [
              m.offset
                ? {
                    id: "043",
                    title: "West",
                    reason: "missing_direction",
                    views: [{ id: "C", title: "North", status: "unsupported_view" }],
                  }
                : {
                    id: "042",
                    title: "Summit",
                    reasons: ["override"],
                    views: [
                      { id: "A", title: "East", status: "available" },
                      { id: "B", title: "South", status: "disabled_view" },
                    ],
                  },
            ],
          };
        }
        return result;
      };
    });
    await select(page, "Viaje para resumen y editor", "1");
    await click(page, "Rutas");
    await mode(page, "Áreas de descanso").check();
    await click(page, "Revisar cambios");
    await expect(page.getByText(/Message that/)).toHaveCount(0);
    await expect(page.getByText(/042 · B · La vista/)).toBeVisible();
    await page.getByText("Por qué faltan informes").first().click();
    await expect(page.getByText(/Fuera del corredor · 2/).first()).toBeVisible();
    await page.getByText("Por qué coinciden estos informes").first().click();
    await expect(page.getByText(/Favorito · Ajuste/)).toBeVisible();
    await click(page, "Revisar favorito 042");
    await expect(page.getByText(/South · Vista desactivada/)).toBeVisible();
    await click(page, "Más resultados");
    await expect(page.getByText(/Origen de imagen/)).toBeVisible();
    await click(page, "Primeros resultados");
    await click(page, "Fijar selección");
    await expect(page.getByText("042 · B", { exact: true })).toBeVisible();
    await mode(page, "East").check();
    await click(page, "Fijar selección");
    await expect(page.getByText("042 · B", { exact: true })).toBeVisible();
    page.once("dialog", (dialog) => dialog.accept());
    await click(page, "Fijar selección");
    await expect(page.getByText("042 · A", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Buscar registros" })).toBeFocused();
    for (const term of ["unknown", ""]) {
      await page.getByRole("textbox", { name: "Buscar por título o ID" }).fill(term);
      await click(page, "Buscar registros");
      await expect(
        page.getByText(term ? /Fuente no disponible\. Reintenta/ : /Sin coincidencias\. Prueba/),
      ).toBeVisible();
    }
    expect(await page.evaluate(() => window.calls.some((m) => m.type.endsWith("/apply")))).toBe(false);
    expect(errors).toEqual([]);
  });

  test("return trip reverses each line and direction while preserving individual overrides", async ({
    page,
  }) => {
    const errors = await setup(page, { query: "?routes=1" });
    await page.evaluate(() => {
      const call = window.hass.callWS;
      window.hass.callWS = async (m) => {
        const r = await call(m);
        if (m.type.endsWith("/scopes"))
          r.scopes[1].options = {
            mode: "corridor",
            direction: "eastbound",
            sources: ["events", "cameras"],
            feed_options: { events: { direction: "northbound" } },
            corridor: JSON.stringify({
              type: "MultiLineString",
              coordinates: [
                [
                  [1, 1],
                  [2, 2],
                ],
                [
                  [3, 3],
                  [4, 4],
                ],
              ],
            }),
          };
        return r;
      };
    });
    await page.getByText("Copy or transfer saved settings").click();
    page.on("dialog", (d) => d.accept("West"));
    await click(page, "Create return trip");
    await expect(page.getByRole("combobox", { name: "Travel direction" })).toHaveValue("westbound");
    await mode(page, "Longitude").fill("3.5");
    await mode(page, "Latitude").fill("3.5");
    await click(page, "Insert after point");
    await click(page, "Preview changes");
    const request = await page.evaluate(() => window.calls.at(-1));
    expect(request.options.feed_options.events.direction).toBe("northbound");
    expect(JSON.parse(request.options.corridor).coordinates).toEqual([
      [
        [4, 4],
        [3.5, 3.5],
        [3, 3],
      ],
      [
        [2, 2],
        [1, 1],
      ],
    ]);
    expect(request.type).toBe("udot_utah/preview");
    expect(errors).toEqual([]);
  });

  test("household departures use readable summaries and label unavailable timing", async ({ page }) => {
    const errors = await setup(page, { admin: false });
    const card = page.locator("udot-utah-trip");
    await card.evaluate((el) =>
      el.setConfig({ scope_entity: "sensor.traffic", departure_only: true, gallery: true }),
    );
    await expect(card.getByText(/Closure information unavailable/)).toBeVisible();
    await card.evaluate((el) => {
      const h = window.hass,
        entities = { ...h.entities },
        states = { ...h.states };
      for (const key of [
        "full_closure_reported",
        "closures_in_window",
        "next_closure",
        "last_fetch",
        "feed_available",
      ]) {
        const id = "sensor." + key;
        entities[id] = { config_entry_id: "0", platform: "udot_utah" };
        states[id] = {
          state: key === "next_closure" ? "unavailable" : "1",
          attributes: { source: "events", traffic_summary: key },
        };
      }
      el.hass = { ...h, states, entities };
    });
    await expect(card.getByText("Unknown")).toBeVisible();
    await expect(card.locator(".reading")).toHaveCount(5);
    await expect(card.getByText(/Last download unknown/)).toHaveCount(0);
    await expect(card.locator("img")).toHaveCount(0);
    expect(await page.evaluate(() => window.calls)).toEqual([]);
    expect(errors).toEqual([]);
  });

  test("pausing, hiding and removing the gallery abort pending proxy reads", async ({ page }) => {
    const errors = await setup(page, { admin: false });
    const card = page.locator("udot-utah-trip");
    await card.evaluate((el) => {
      window.attempts = 0;
      window.cancelled = 0;
      window.fetch = (url, options) =>
        new Promise((_, reject) => {
          if (
            !url.startsWith("/api/camera_proxy/") ||
            options.mode !== "same-origin" ||
            options.redirect !== "error" ||
            options.cache !== "no-store"
          )
            return reject();
          ++window.attempts;
          options.signal.addEventListener("abort", () => {
            ++window.cancelled;
            reject(new DOMException("Cancelled", "AbortError"));
          });
        });
      el.setConfig({ entities: ["camera.one"], gallery: true, low_data: false });
    });
    await card.scrollIntoViewIfNeeded();
    const counts = async (requests, cancelled) =>
      expect
        .poll(() => page.evaluate(() => [window.attempts, window.cancelled]))
        .toEqual([requests, cancelled]);
    await counts(1, 0);
    await click(page, "Pause · Exit 33");
    await counts(1, 1);
    await click(page, "Resume · Exit 33");
    await counts(2, 1);
    const hide = (value) =>
      page.evaluate((v) => {
        Object.defineProperty(document, "hidden", { value: v, configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
      }, value);
    await hide(true);
    await counts(2, 2);
    await hide(false);
    await counts(3, 2);
    await card.evaluate((el) => el.remove());
    await counts(3, 3);
    expect(errors).toEqual([]);
  });
  test("pause, repeated and failed stills, full screen keyboard navigation and late visibility", async ({
    page,
  }) => {
    const errors = await setup(page, { admin: false });
    const card = page.locator("udot-utah-trip");
    const requests = [];
    await page.route("**/api/camera_proxy/**", (route) => {
      requests.push(route.request().url());
      return route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"/>',
      });
    });
    await card.evaluate((el) => {
      const h = window.hass;
      h.entities["camera.two"] = { ...h.entities["camera.one"] };
      h.states = {};
      el.hass = { ...h };
      el.setConfig({
        entities: ["camera.two", "camera.one"],
        favorite_cameras: ["camera.one", "camera.two"],
        cameras_only: true,
      });
    });
    await expect(card.locator("img")).toHaveCount(0);
    await card.evaluate((el) => {
      const h = window.hass;
      for (const name of ["one", "two"])
        h.states["camera." + name] = {
          state: "idle",
          attributes: { entity_picture: "/api/camera_proxy/camera." + name, friendly_name: name },
        };
      el.hass = { ...h };
    });
    await click(page, "Load visible views");
    await expect(card.getByText(/Capture time unknown/)).toHaveCount(2);
    await click(page, "Pause · one");
    await expect(card.getByText(/Paused/)).toHaveCount(1);
    await click(page, "Resume · one");
    await click(page, "Pause all");
    await expect(card.getByText(/Paused/)).toHaveCount(2);
    await click(page, "Resume all");
    await card.evaluate((el) => {
      const h = window.hass;
      Object.assign(h.states["camera.one"].attributes, {
        image_status: "repeated",
        last_retrieved: "2026-12-01T07:00:00Z",
      });
      Object.assign(h.states["camera.two"].attributes, {
        image_status: "failed",
        last_failed: "2026-12-01T08:00:00Z",
      });
      el.hass = { ...h };
    });
    await expect(card.getByText(/Repeated image/)).toBeVisible();
    await expect(card.getByText(/retained still/)).toBeVisible();
    await click(page, "Full screen · one");
    await click(page, "Next view");
    await expect(card.getByRole("dialog", { name: "two" })).toBeVisible();
    await expect(card.locator("dialog img")).toHaveJSProperty("naturalWidth", 32);
    await audit(page);
    await click(page, "Previous view");
    await page.keyboard.press("Escape");
    await expect(card.getByRole("button", { name: "Full screen · one" })).toBeFocused();
    await expect(card.getByRole("img", { name: "one" })).toHaveJSProperty("naturalWidth", 32);
    expect(requests).toHaveLength(2);
    await click(page, "Full screen · one");
    await card.evaluate((el) => {
      const h = window.hass;
      h.states["camera.one"].attributes.image_revision = "new";
      delete h.states["camera.two"];
      el.hass = { ...h };
    });
    await expect(card.getByRole("dialog")).toHaveCount(0);
    await expect(card.getByText("two")).toHaveCount(0);
    await card.evaluate((el) => (el.hass = { ...window.hass, user: { id: "guest", is_admin: false } }));
    await expect(card.locator("img")).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}
