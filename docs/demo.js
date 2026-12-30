"use strict";
// DEMO ONLY. There is no server behind this page. This file answers page.js in the visitor's
// browser, using the made-up incidents in demo-data.js. Nothing is sent or saved.
// These few checks only copy how the real API behaves. The real checks are in api.py and store.py.
{
  const DEMO_USERS = {
    "demo-approver-not-a-real-token": { name: "demo-approver", role: "approver" },
    "demo-viewer-not-a-real-token": { name: "demo-viewer", role: "viewer" },
  };
  const NEW_STATUS = { approve: "approved", reject: "rejected", more_info: "needs_info" };
  const decisions = [];

  function timeNow() {
    const now = new Date();
    return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
  }

  function answer(path, options) {
    const user = DEMO_USERS[options.headers.Authorization.replace("Bearer ", "")];
    if (!user) return [401, { error: "a valid token is required" }];
    if (path === "/me") return [200, user];
    if (path === "/incidents") {
      return [200, { incidents: DEMO_INCIDENTS.map((i) => ({
        id: i.id, group_key: i.group_key, priority: i.priority, status: i.status, alert_count: i.alerts.length,
      })) }];
    }
    const [, , id, action] = path.split("/");
    const incident = DEMO_INCIDENTS.find((i) => i.id === id);
    if (!incident) return [404, { error: "no such incident" }];
    if (!action) return [200, incident];
    if (action === "decisions") return [200, { decisions: decisions.filter((d) => d.incident_id === id) }];

    if (user.role !== "approver") return [403, { error: "your role (" + user.role + ") may not approve or reject" }];
    if (incident.status === "approved" || incident.status === "rejected") {
      return [409, { error: "this incident is already " + incident.status }];
    }
    const { decision } = JSON.parse(options.body);
    decisions.push({ id: decisions.length + 1, incident_id: id, decision, decided_by: user.name, decided_at: timeNow() });
    incident.status = NEW_STATUS[decision];
    return [201, { decision: decisions[decisions.length - 1] }];
  }

  // page.js calls fetch() to reach the server. Here that call never leaves the browser.
  window.fetch = async (path, options) => {
    const [status, body] = answer(path, options);
    return new Response(JSON.stringify(body), { status });
  };

  for (const button of document.querySelectorAll("#sign-in button")) {
    button.addEventListener("click", () => {
      document.getElementById("token").value = "demo-" + button.value + "-not-a-real-token";
    });
  }
}
