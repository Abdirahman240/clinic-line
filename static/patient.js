// The patient's page. It asks the server for the latest line every 2 seconds.
const $ = (id) => document.getElementById(id);
const CHECK_EVERY = 2000;
let view = JSON.parse($("first-view").textContent);
let shownState = null;
let lastGood = Date.now();
let sound = null;

const people = (n) => (n === 1 ? "1 person" : `${n} people`);

// Turns what the server says into what the patient should see.
function describe(v) {
  if (v.status === "called") {
    return v.coming
      ? { state: "turn", headline: `Go to ${v.room}`, detail: "Staff know you're on your way." }
      : { state: "turn", headline: `It's your turn. Go to ${v.room}`,
          detail: "Let staff know you've seen this.", button: ["I'm coming", "coming"] };
  }
  if (v.status === "done") return { state: "over", headline: "Your visit is finished", detail: "You can close this page." };
  if (v.status === "left") return { state: "over", headline: "You left the line", detail: "Changed your mind? Tell the desk, or take a new number.", again: true };
  if (v.status === "removed") return { state: "over", headline: "You're no longer in line", detail: "Staff removed this number. If you're still waiting, tell the desk.", again: true };

  const next = v.ahead === 0;
  const back = ["I'm back", "back"];
  if (v.head_back) {
    return { state: "back", headline: "Head\u00a0back now", button: back, chairs: true,
             detail: next ? "You're next." : `${people(v.ahead)} ahead of you.` };
  }
  if (v.away) {
    return { state: "away", headline: next ? "You're next" : `${people(v.ahead)} ahead of you`, button: back, chairs: true,
             detail: v.away === "out"
               ? "Your place is saved. We'll tell you to head back when 3 people are ahead. Keep this page open."
               : "Your place is saved. Be quick, you're close to the front." };
  }
  let detail = next ? "Stay close. We'll show you which room to go to."
    : v.ahead <= 3 ? "You're close to the front, so please stay nearby."
    : "This updates by itself. Someone who needs care sooner may go first.";
  if (v.missed) detail = "We called you, but you didn't come. You're still in line. " + (next ? "Please stay here." : "Please stay nearby.");
  return { state: "waiting", headline: next ? "You're next" : `${people(v.ahead)} ahead of you`, detail, chairs: true,
           button: [v.ahead <= 3 ? "I need a short break" : "I'm stepping out", "step-out"] };
}

const CHAIR = '<svg viewBox="0 0 28 40"><path d="M5 2h4v18h14a2 2 0 0 1 2 2v16h-4V26H9v12H5z"/></svg>';

function drawChairs(ahead, away) {
  const most = 7;
  const row = $("chairs");
  row.replaceChildren();
  if (ahead > most) {
    const more = document.createElement("span");
    more.className = "more";
    more.textContent = `+${ahead - most}`;
    row.append(more);
  }
  // The front of the line is on the right, next to the door you'll go through.
  const you = document.createElement("span");
  you.className = away ? "chair you saved" : "chair you";
  you.innerHTML = `${CHAIR}<b>You</b>`;
  const others = Array.from({ length: Math.min(ahead, most) }, () => {
    const chair = document.createElement("span");
    chair.className = "chair";
    chair.innerHTML = CHAIR;
    return chair;
  });
  const extra = row.firstChild;
  row.replaceChildren(you, ...(extra ? [extra] : []), ...others);
}

function show(problem) {
  const now = describe(view);
  if ($("headline").textContent !== now.headline) $("headline").textContent = now.headline;
  $("detail").textContent = now.detail;
  document.body.dataset.state = now.state;
  document.title = `${now.headline} (number ${view.number})`;

  $("chairs").hidden = !now.chairs;
  if (now.chairs) drawChairs(view.ahead, view.away);

  const button = $("main-button");
  button.hidden = !now.button;
  if (now.button) [button.textContent, button.dataset.action] = now.button;
  $("again").hidden = !now.again;
  $("leave").hidden = view.status !== "waiting";

  $("problem").hidden = !problem;
  $("problem").textContent = problem || "";

  const alertKey = now.state + (now.state === "turn" ? view.room : "");
  if (shownState !== null && alertKey !== shownState && ["back", "turn"].includes(now.state)) buzz();
  shownState = alertKey;
}

// Vibration works on most Android phones. iPhones don't allow it from a web
// page, so there is a sound too. Phones only allow sound after a first tap.
function buzz() {
  if (navigator.vibrate) navigator.vibrate([300, 150, 300, 150, 300]);
  if (!sound) return;
  [0, 0.35, 0.7].forEach((wait) => {
    const tone = sound.createOscillator();
    const volume = sound.createGain();
    tone.frequency.value = 740;
    volume.gain.setValueAtTime(0.25, sound.currentTime + wait);
    volume.gain.exponentialRampToValueAtTime(0.001, sound.currentTime + wait + 0.25);
    tone.connect(volume).connect(sound.destination);
    tone.start(sound.currentTime + wait);
    tone.stop(sound.currentTime + wait + 0.26);
  });
}
document.addEventListener("click", () => {
  const Audio = window.AudioContext || window.webkitAudioContext;
  if (!sound && Audio) sound = new Audio();
  if (sound) sound.resume();
});

let asked = 0; // ignore an old answer that arrives after a newer one
let sending = false; // a tap is on its way, so don't ask or tap again yet
async function ask(path = "", method = "GET") {
  if (sending) return;
  sending = method === "POST";
  const mine = ++asked;
  try {
    const reply = await fetch(window.TICKET_API + path, { method, cache: "no-store" });
    if (reply.status === 404) return location.reload();
    if (!reply.ok) throw new Error(reply.status);
    const latest = await reply.json();
    lastGood = Date.now();
    if (mine === asked) {
      view = latest;
      show(latest.problem);
    }
  } catch {
    if (method === "POST") show("That didn't go through. Check your connection and try again.");
  } finally {
    if (method === "POST") sending = false;
  }
  const late = Date.now() - lastGood > 7000;
  $("fresh").textContent = late ? "Not connected. Ask at the desk." : "Up to date";
  $("fresh").classList.toggle("late", late);
}

$("main-button").onclick = (e) => ask(`/${e.currentTarget.dataset.action}`, "POST");
$("leave").onclick = () => {
  if (confirm("Leave the line? You'll lose your place.")) ask("/leave", "POST");
};
document.addEventListener("visibilitychange", () => { if (!document.hidden) ask(); });

show();
setInterval(() => ask(), CHECK_EVERY);
