// The staff screen. It asks the server for the latest line every 2 seconds.
const $ = (id) => document.getElementById(id);
const CHECK_EVERY = 2000;
let data = null;
let room = null;
let drawn = "";
let lastGood = Date.now();
let asked = 0; // ignore an old answer that arrives after a newer one
let sending = false; // a tap is on its way, so don't ask or tap again yet

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(label, action, id, about, className) {
  const node = el("button", className, label);
  node.dataset.key = `${action}-${id}`;
  node.setAttribute("aria-label", `${label}, number ${about}`);
  node.onclick = () => act(action, { id });
  return node;
}

const waited = (m) => (m < 1 ? "just now" : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`);

function fill(id, rows, empty) {
  $(id).replaceChildren(...(rows.length ? rows : [el("li", "empty", empty)]));
}

function draw() {
  const { waiting, called, finished, messages, rooms } = data;
  // Move to a free room when the chosen one is taken.
  if (!rooms.some((r) => r.name === room && !r.busy)) room = rooms.find((r) => !r.busy)?.name ?? null;

  const picture = JSON.stringify([data.waiting, called, finished, messages, rooms, room]);
  if (picture === drawn) return;
  drawn = picture;
  const focused = document.activeElement?.dataset?.key;

  $("count").textContent = waiting.length === 1 ? "1 person waiting" : `${waiting.length} people waiting`;
  document.title = `${waiting.length} waiting`;

  $("rooms").replaceChildren(...rooms.map((r) => {
    const chip = el("button", "room", r.name);
    chip.type = "button";
    chip.dataset.key = `room-${r.name}`;
    chip.disabled = r.busy;
    chip.setAttribute("aria-pressed", r.name === room);
    if (r.busy) chip.append(el("small", "", "in use"));
    chip.onclick = () => { room = r.name; draw(); };
    return chip;
  }));

  const next = waiting[0];
  $("call-next").disabled = !next || !room;
  $("call-next").textContent = !next ? "Nobody is waiting" : !room ? "All rooms are in use" : `Call ${next.number} to ${room}`;

  fill("called", called.map((p) => {
    const row = el("li");
    const facts = el("div", "facts");
    facts.append(el("strong", "", `${p.number} to ${p.room}`));
    facts.append(p.coming ? el("span", "tag good", "Coming")
      : el("span", "tag wait", p.has_phone ? `No answer yet, called ${waited(p.minutes)}${p.minutes ? " ago" : ""}` : "No phone, call out loud"));
    row.append(facts, button("Didn't come", "did-not-come", p.id, p.number), button("Done", "done", p.id, p.number, "solid"));
    return row;
  }), "Nobody has been called.");

  fill("waiting", waiting.map((p) => {
    const row = el("li");
    const facts = el("div", "facts");
    facts.append(el("strong", "", p.number), el("span", "time", waited(p.minutes)));
    if (p.away) facts.append(el("span", "tag out", p.away === "out" ? "Stepped out" : "Short break"));
    if (!p.has_phone) facts.append(el("span", "tag", "No phone"));
    if (p.missed) facts.append(el("span", "tag wait", p.missed === 1 ? "Missed 1 call" : `Missed ${p.missed} calls`));
    const callThem = button("Call now", "call", p.id, p.number);
    callThem.onclick = () => act("call", { id: p.id, room });
    callThem.disabled = !room;
    row.append(facts, button("Remove", "remove", p.id, p.number, "quiet"), callThem);
    return row;
  }), "Nobody is waiting. Patients join by scanning the QR sign.");

  fill("finished", finished.map((p) => {
    const row = el("li");
    const facts = el("div", "facts");
    facts.append(el("strong", "", p.number), el("span", "time", { done: "Done", removed: "Removed", left: "Left the line" }[p.status]));
    row.append(facts, button("Put back", "put-back", p.id, p.number, "quiet"));
    return row;
  }), "Nobody yet.");

  fill("messages", messages.map((m) => {
    const row = el("li");
    row.append(el("strong", "", `To ${m.number}`), el("p", "", m.body));
    return row;
  }), "No texts yet.");

  if (focused) document.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus();
}

async function ask(path = "", body) {
  if (sending) return;
  sending = Boolean(body);
  const mine = ++asked;
  try {
    const reply = await fetch("/api/staff" + path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    if (reply.status === 401) return location.assign("/staff/sign-in");
    if (!reply.ok) throw new Error(reply.status);
    const latest = await reply.json();
    lastGood = Date.now();
    if (mine === asked) { data = latest; draw(); }
    if (body) say(latest.problem || latest.notice || "", Boolean(latest.problem));
  } catch {
    if (body) say("That didn't go through. Check the connection and try again.", true);
  } finally {
    if (body) sending = false;
  }
  const late = Date.now() - lastGood > 7000;
  $("fresh").textContent = late ? "Not connected. This list may be old." : "Up to date";
  $("fresh").classList.toggle("late", late);
}

function say(text, isProblem) {
  $("notice").textContent = text;
  $("notice").classList.toggle("bad", isProblem);
}

const act = (action, body = {}) => ask(`/${action}`, body);

$("call-next").onclick = () => act("call", { id: data.waiting[0].id, room });
$("add").onclick = () => act("add");
$("demo").onclick = () => act("demo");
$("reset").onclick = () => {
  if (confirm("Clear the line? Everyone waiting will lose their place.")) act("reset");
};

ask();
setInterval(() => ask(), CHECK_EVERY);
