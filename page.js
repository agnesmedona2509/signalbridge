"use strict";
// The token lives in this variable only. It is never saved, logged or put in an address.
let token = "";
let user = null;
let shown = null;              // the incident on the screen, exactly as the API sent it
const retryKeys = {};          // the same click sent twice must carry the same Idempotency-Key

const $ = (id) => document.getElementById(id);

// Alert text is untrusted. textContent shows it as plain letters, so it can never run as code.
function add(parent, tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}

function notice(text, isProblem) {
  $("notice").textContent = text;
  $("notice").className = isProblem ? "problem" : "";
}

async function api(path, options = {}) {
  const usedToken = token;
  const headers = { "Authorization": "Bearer " + usedToken, ...options.headers };
  const response = await fetch(path, { ...options, headers });
  if (usedToken !== token) throw new Error("You signed out before the answer arrived.");
  const body = await response.json().catch(() => ({}));
  if (response.ok) return body;
  if (response.status === 401) signOut();
  const problem = new Error(body.error || "The server answered with status " + response.status);
  problem.status = response.status;
  throw problem;
}

// Run one action at a time and show any failure in plain words.
let busy = false;
async function run(action) {
  if (busy) return;
  busy = true;
  document.querySelectorAll("button:not(#sign-out)").forEach((b) => { b.disabled = true; });
  notice("");
  try {
    await action();
  } catch (error) {
    notice(error instanceof TypeError ? "Cannot reach SignalBridge. Is it still running?" : error.message, true);
  } finally {
    busy = false;
    document.querySelectorAll("button").forEach((b) => { b.disabled = false; });
  }
}

function signOut() {
  token = "";
  user = null;
  shown = null;
  $("list").replaceChildren();
  $("details").replaceChildren();
  $("work").hidden = $("who").hidden = true;
  $("sign-in").hidden = false;
}

async function signIn() {
  const typed = $("token").value.trim();
  $("token").value = "";
  if (!/^[A-Za-z0-9_-]{20,100}$/.test(typed)) throw new Error("That does not look like a token. Copy it again.");
  token = typed;
  try {
    user = await api("/me");
  } catch (error) {
    signOut();
    throw error;
  }
  $("who-text").textContent = "Signed in as " + user.name + " (" + user.role + ")";
  $("sign-in").hidden = true;
  $("work").hidden = $("who").hidden = false;
  $("details").replaceChildren();
  add($("details"), "p", "Choose an incident to read its evidence.");
  await showList();
}

async function showList() {
  const { incidents } = await api("/incidents");
  $("list").replaceChildren();
  for (const incident of incidents) {
    const button = add($("list"), "button");
    button.type = "button";
    button.setAttribute("aria-current", String(shown !== null && shown.id === incident.id));
    add(button, "strong", incident.id + " " + incident.group_key);
    add(button, "br");
    add(button, "span", incident.priority, "tag " + incident.priority);
    add(button, "span", incident.status.replace("_", " "), "tag");
    add(button, "span", "alerts: " + incident.alert_count);
    button.addEventListener("click", () => run(() => open(incident.id)));
  }
}

async function open(id) {
  const incident = await api("/incidents/" + id);
  const { decisions } = await api("/incidents/" + id + "/decisions");
  shown = incident;
  draw(incident, decisions);
  await showList();
}

function draw(incident, decisions) {
  const box = $("details");
  box.replaceChildren();
  add(box, "h2", incident.id + " " + incident.group_key);
  add(box, "span", "priority: " + incident.priority, "tag " + incident.priority);
  add(box, "span", "status: " + incident.status.replace("_", " "), "tag");

  add(box, "h3", "Summary (a draft from rules, not a fact)");
  add(box, "p", incident.summary, "summary");

  add(box, "h3", "Alerts");
  for (const alert of incident.alerts) {
    add(box, "div", alert.service + ": " + alert.signal + " " + alert.value + " " + alert.unit);
    add(box, "div", alert.priority + ", because " + alert.reason);
    add(box, "div", "Message from the tool: " + alert.message, "quote");
  }

  add(box, "h3", "Runbook");
  const book = incident.runbook;
  add(box, "p", book ? "[" + book.id + "] " + book.title + ". " + book.step : "No matching runbook.");
  add(box, "h3", "Similar past incident");
  const past = incident.similar_past_incident;
  add(box, "p", past ? "[" + past.id + "] " + past.title + ". Fix then: " + past.fix : "None found.");

  add(box, "h3", "Decisions so far");
  if (!decisions.length) add(box, "p", "None yet.");
  for (const d of decisions) {
    add(box, "p", d.decision.replace("_", " ") + " by " + (d.decided_by || "unknown") + " at " + d.decided_at);
  }

  add(box, "h3", "Your decision");
  if (incident.status === "approved" || incident.status === "rejected") {
    add(box, "p", "This incident is already " + incident.status + ". That is final.");
  } else if (user.role !== "approver") {
    add(box, "p", "Your role (" + user.role + ") can read, but only an approver can decide.");
  } else {
    const row = add(box, "div", undefined, "actions");
    for (const [decision, label] of [["approve", "Approve"], ["reject", "Reject"], ["more_info", "Need more info"]]) {
      const button = add(row, "button", label);
      button.type = "button";
      button.addEventListener("click", () => run(() => decide(incident.id, decision, label)));
    }
  }
}

async function decide(id, decision, label) {
  // A new alert may have joined since the page was drawn. Never approve unseen evidence.
  const latest = await api("/incidents/" + id);
  if (JSON.stringify(latest) !== JSON.stringify(shown)) {
    await open(id);
    throw new Error("This incident changed while you were reading. Please read it again, then decide.");
  }
  const final = decision === "more_info" ? "" : " This is final and cannot be changed.";
  if (!window.confirm(label + " " + id + "?" + final)) return;

  const slot = id + decision;
  retryKeys[slot] = retryKeys[slot] || crypto.randomUUID();
  try {
    await api("/incidents/" + id + "/decision", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": retryKeys[slot] },
      body: JSON.stringify({ decision }),
    });
  } catch (error) {
    // A clear "no" ends this attempt. After a lost connection or a 5xx, keep the key for the retry.
    if (error.status >= 400 && error.status < 500 && error.status !== 429) delete retryKeys[slot];
    throw error;
  }
  delete retryKeys[slot];
  await open(id);
  notice("Saved: " + label.toLowerCase() + " for " + id + ". No real system was changed.");
}

$("sign-in").addEventListener("submit", (event) => { event.preventDefault(); run(signIn); });
$("sign-out").addEventListener("click", () => { signOut(); notice("You are signed out."); });
$("refresh").addEventListener("click", () => run(() => (shown ? open(shown.id) : showList())));