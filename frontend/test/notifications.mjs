// Copyright 2026 - Foobucket

/** Use the panel's isolated, instrumented browser, including its stale-editor paths. */
export function runAlertsTests(test, expect, setup) {
  const select = (p, name, value) => p.getByRole("combobox", { name, exact: true }).selectOption(value);
  const click = (p, name) => p.getByRole("button", { name, exact: true }).click();
  const confirm = async (p, name) => {
    p.once("dialog", (d) => d.accept());
    await click(p, name);
  };
  async function open(page) {
    const errors = await setup(page, { phone: true });
    await page.setViewportSize({ width: 320, height: 720 });
    await page.evaluate(() => {
      const h = window.hass,
        call = h.callWS;
      let revision = 3;
      h.callWS = async (m) => {
        const response = await call(m);
        if (!m.type.endsWith("/notifications")) return response;
        if (m.op === "preview") {
          const message = { title: "Weather threshold reached", message: "Pavement −1.7 °C" };
          return {
            ...message,
            reason: m.scenario === "forecast" ? "filtered" : "quiet_hold",
            filter: m.scenario === "forecast" ? "triggers" : "",
            next_times: [],
            next_departure: 1900000000,
            hypothetical: !m.profile.enabled,
            future: true,
            until: 1800000000,
            views: { short: message, rich: message, voice: message },
          };
        }
        if (m.op === "delete") throw { code: "stale_revision" };
        if (m.op === "test") return response;
        if (m.op !== "list") revision++;
        return {
          profiles: [
            {
              id: "one",
              revision,
              enabled: true,
              style: "rich",
              name: "Morning",
              language: "en",
              triggers: ["closure"],
              destination: "notify.phone",
              departure: "07:30",
              scopes: ["0"],
            },
          ],
          destinations: ["notify.phone"],
          summaries: { one: { token: "summary-id", items: [{ scope: "0", kind: "closure_updated" }] } },
          decisions: [
            {
              profile_id: "one",
              incident: "action",
              at: 1700000000,
              kind: "closure_updated",
              reason: "accepted",
            },
          ],
          waiting: {
            one: ["snoozed", "queued"].map((reason, i) => ({
              reason,
              token: "pending" + i,
              expires: 1900000000,
              next_check: 1800000000,
              scopes: ["0"],
              kind: i ? "closure_reported" : "",
              recover: i === 1,
            })),
          },
        };
      };
    });
    await click(page, "Notifications");
    return errors;
  }
  test("simulate a metric weather rule without changing its stored threshold or sending", async ({
    page,
  }) => {
    const errors = await open(page);
    await select(page, "New from preset", "canyon");
    await page.getByLabel("Canyon", { exact: true }).check();
    await select(page, "Example trip", "1");
    await page.getByText("Filters and thresholds", { exact: true }).click();
    await select(page, "Threshold units", "metric");
    await expect(page.getByLabel("Temperature (°C)")).toHaveValue("0");
    await page.getByLabel("Visibility (km)").fill("1.609344");
    await page.getByLabel("Temperature (°C)").fill("-5");
    await page.getByLabel("Gust (km/h)").fill("72.42048");
    await select(page, "Threshold units", "us");
    await expect(page.getByLabel("Temperature (°F)")).toHaveValue("23");
    await expect(page.getByLabel("Visibility (mi)")).toHaveValue("1");
    await page.getByLabel("Require two consecutive", { exact: false }).check();
    await page.getByLabel(/Example date and time/).fill("2027-01-04T05:45");
    await click(page, "Preview only");
    await expect(page.getByText(/This profile is disabled/)).toBeVisible();
    await expect(page.getByText(/No eligible dates/)).toBeVisible();
    await expect(page.getByText(/Recheck at/)).toBeVisible();
    await page.getByText("Compare message details").click();
    await expect(page.getByText("Lock screen", { exact: true })).toBeVisible();
    const requests = await page.evaluate(() => window.calls.filter((m) => m.op && m.op !== "list"));
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({
      op: "preview",
      when: "2027-01-04T05:45",
      scenario: "weather",
      scope: "1",
      profile: { temperature: 23, visibility: 1, gust: 45, consecutive_weather: true },
    });
    await select(page, "Sample scenario", "forecast");
    await click(page, "Preview only");
    await expect(page.getByText(/Trigger category/)).toBeVisible();
    await click(page, "Edit matching settings");
    await expect(page.getByLabel("Forecast", { exact: true })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("waiting controls send the current revision and a stale delete offers reload", async ({ page }) => {
    const errors = await open(page);
    await select(page, "Notification profile", "one");
    await page.getByText("More changes in the latest summary").click();
    await expect(page.getByText("Commute · Closure update")).toBeVisible();
    await page.getByText("Waiting notices and pauses").click();
    await expect(page.getByText("Saved for restart")).toBeVisible();
    await confirm(page, "End snooze");
    await page.getByText("Waiting notices and pauses").click();
    await confirm(page, "Cancel");
    await confirm(page, "Skip next departure");
    await confirm(page, "Pause through Friday");
    await page.getByText("Recent decisions").click();
    await confirm(page, "Snooze until my next drive");
    await page.getByText("Follow this departure").click();
    await select(page, "Watched trip", "0");
    await page.getByLabel("Departure in profile zone").fill("2027-01-04T07:20");
    await page.getByLabel("Drive duration (min)").fill("42");
    await confirm(page, "Start private watch");
    await confirm(page, "Delete");
    await expect(page.getByText(/Saved settings changed/)).toBeVisible();
    await click(page, "Reload profiles");
    await expect(page.getByLabel("Profile name")).toHaveValue("Morning");
    const writes = await page.evaluate(() => window.calls.filter((m) => m.op && m.op !== "list"));
    expect(writes.map((m) => m.revision)).toEqual([3, 4, 5, 6, 7, 8, 9]);
    expect(writes[0]).toMatchObject({ incident: "pending0", op: "cancel" });
    expect(writes[5]).toMatchObject({
      op: "watch",
      when: "2027-01-04T07:20",
      scope: "0",
      duration: 42,
      confirm: true,
    });
    expect(errors).toEqual([]);
  });
}
