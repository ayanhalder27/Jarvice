"use strict";

const params = new URLSearchParams(location.search);
const fixture = params.get("fixture") || "find";
const validation = params.get("layout") === "validation";
const seedText = params.get("seed") || "1001";
const seed = Number(seedText);
const trialId = params.get("trial") || "";
const events = [];
const byId = (id) => document.getElementById(id);

function log(event, details = {}) {
  events.push({event, time_ms: performance.now(), ...details});
}

function randomSlot() {
  let value = seed >>> 0;
  value ^= value >>> 16;
  value = Math.imul(value, 0x45d9f3b);
  value ^= value >>> 16;
  value = Math.imul(value, 0x45d9f3b);
  return ((value ^ (value >>> 16)) >>> 0) % 9;
}

function setupReaction() {
  const area = byId("target-area");
  const status = byId("reaction-status");
  const arm = byId("arm");
  const automatic = params.get("arm") === "auto";
  let target = null;
  byId("reaction").hidden = false;
  byId("title").textContent = "Reaction test";

  function armTarget(leadTime = 0) {
    arm.disabled = true;
    status.textContent = "Waiting";
    log("armed");
    setTimeout(() => {
      requestAnimationFrame(() => {
        const slot = randomSlot();
        const positions = validation ? [23, 43, 68] : [13, 50, 84];
        target = document.createElement("button");
        target.className = "target";
        target.id = "target-" + seed + "-" + slot;
        target.textContent = validation ? "Marker" : "Target";
        target.style.left = positions[slot % 3] + "%";
        target.style.top = positions[Math.floor(slot / 3)] + "%";
        area.append(target);
        status.textContent = "Target visible";
        log("target_visible", {target_id: target.id, left: target.style.left, top: target.style.top});
      });
    }, leadTime + 900 + (seed % 7) * 110);
  }

  arm.addEventListener("click", () => armTarget());
  if (automatic) armTarget(12000);

  area.addEventListener("click", (event) => {
    if (target && !target.disabled && event.target === target) {
      log("target_click", {target_id: target.id});
      target.disabled = true;
      status.textContent = "Clicked " + target.id;
    } else if (!target || !target.disabled) {
      log("wrong_click", {target_id: event.target.id});
    }
  });
}

const records = [
  ["CAT-104", "Harbor Inventory"],
  ["CAT-106", "Harbor Schedule"],
  ["CAT-208", "Orchard Maintenance"],
  ["CAT-211", "Orchard Map"],
  ["CAT-302", "Furnace Inspection"],
  ["CAT-309", "Lantern Checklist"],
  ["CAT-310", "Lantern Stock"]
];
const validationRecords = [
  ["VAL-401", "Cobalt Ledger"],
  ["VAL-412", "Marble Roster"],
  ["VAL-426", "Granite Register"],
  ["VAL-439", "Cedar Manifest"],
  ["VAL-452", "Slate Index"]
];

function setupCatalog() {
  const query = byId("query");
  const results = byId("results");
  const status = byId("search-status");
  const selection = byId("selection");
  let pending;
  const moved = params.get("layout") === "moved";
  const visual = params.get("labels") === "visual";
  const delay = params.get("delay") === "yes" ? 750 : 0;
  byId("catalog").classList.toggle("moved", moved);
  byId("catalog").hidden = false;
  byId("title").textContent = "Local catalog";
  query.value = "";
  query.focus();

  function search() {
    const term = query.value.trim();
    clearTimeout(pending);
    results.replaceChildren();
    if (!term) {
      status.textContent = "Enter a title or record ID.";
      log("search_cleared");
      return;
    }

    log("search_started", {query: term});
    status.textContent = "Searching…";
    pending = setTimeout(() => {
      const source = validation ? validationRecords : records;
      const matches = source.filter((record) =>
        record.some((field) => field.toLowerCase().includes(term.toLowerCase()))
      );
      for (const [id, title] of matches) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        if (visual) {
          // Simulate a control that exposes no text or accessible name.
          const canvas = document.createElement("canvas");
          canvas.width = 324;
          canvas.height = 44;
          const context = canvas.getContext("2d");
          context.fillStyle = "white";
          context.fillRect(0, 0, canvas.width, canvas.height);
          context.font = "22px Arial";
          context.fillStyle = "#152133";
          context.fillText(title, 10, 30);
          button.append(canvas);
        } else {
          const titleLabel = document.createElement("span");
          titleLabel.textContent = title;
          button.append(titleLabel, " (" + id + ")");
        }
        button.addEventListener("click", () => {
          selection.textContent = "Selected " + id + " — " + title;
          selection.dataset.recordId = id;
          log("record_selected", {record_id: id, title});
        });
        item.append(button);
        results.append(item);
      }
      status.textContent = matches.length === 1 ? "1 result" : matches.length + " results";
      log("search_results", {query: term, record_ids: matches.map(([id]) => id)});
    }, fixture === "redirect" ? 4000 : delay);
  }

  byId("search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    search();
  });
}

byId("export").addEventListener("click", () => {
  const data = {fixture, trial_id: trialId, seed, validation, events};
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = (trialId || fixture) + "-events.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

if (fixture === "react" && /^\d+$/.test(seedText) && seed <= 0xffffffff) {
  setupReaction();
} else if (["find", "transfer", "redirect"].includes(fixture)) {
  if (params.get("delay") === "yes") {
    setTimeout(setupCatalog, 650);
  } else {
    setupCatalog();
  }
} else {
  byId("title").textContent = "Invalid fixture or seed";
}
