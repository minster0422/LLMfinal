import { basicContractCheck, GameEngine } from "./game_engine.mjs";

const DEMOS = {
  generated: "../fixtures/generated_team_escape.json",
  station: "../fixtures/valid_station.json",
  library: "../fixtures/valid_library.json",
  festival: "../fixtures/valid_festival.json",
};

let engine = null;
let loadedGame = null;

const elements = {
  gameSelect: document.querySelector("#game-select"),
  upload: document.querySelector("#upload"),
  reset: document.querySelector("#reset"),
  title: document.querySelector("#title"),
  theme: document.querySelector("#theme"),
  status: document.querySelector("#status"),
  resources: document.querySelector("#resources"),
  sceneLabel: document.querySelector("#scene-label"),
  narrative: document.querySelector("#narrative"),
  choices: document.querySelector("#choices"),
  history: document.querySelector("#history"),
  evidence: document.querySelector("#evidence"),
  error: document.querySelector("#error"),
};

async function loadDemo(name) {
  const response = await fetch(DEMOS[name]);
  if (!response.ok) throw new Error(`예제 게임을 불러오지 못했습니다: ${response.status}`);
  loadGame(await response.json());
}

function loadGame(game) {
  const errors = basicContractCheck(game);
  if (errors.length) throw new Error(errors.join("\n"));
  loadedGame = game;
  engine = new GameEngine(game);
  elements.error.hidden = true;
  render();
}

function render() {
  const snapshot = engine.snapshot();
  elements.title.textContent = loadedGame.metadata.title;
  elements.theme.textContent = loadedGame.metadata.theme;
  elements.status.textContent = snapshot.finished ? "ENDING" : `SCENE ${snapshot.history.length + 1}`;

  elements.resources.replaceChildren(
    ...loadedGame.resources.map((definition) => {
      const wrapper = document.createElement("div");
      wrapper.className = "resource";
      const label = document.createElement("div");
      label.className = "resource-label";
      const value = snapshot.resources[definition.id];
      const labelText = document.createElement("span");
      labelText.textContent = definition.label;
      const labelValue = document.createElement("strong");
      labelValue.textContent = String(value);
      label.append(labelText, labelValue);
      const track = document.createElement("div");
      track.className = "resource-track";
      const fill = document.createElement("div");
      fill.className = "resource-fill";
      fill.style.width = `${((value - definition.min) / (definition.max - definition.min)) * 100}%`;
      track.append(fill);
      wrapper.append(label, track);
      return wrapper;
    }),
  );

  elements.choices.replaceChildren();
  if (snapshot.finished) {
    elements.sceneLabel.textContent = "결과";
    elements.narrative.textContent = `${snapshot.current_ending.title} — ${snapshot.current_ending.text}`;
    const replay = document.createElement("button");
    replay.className = "choice primary";
    replay.textContent = "다른 선택으로 다시 시작";
    replay.addEventListener("click", () => {
      engine.reset();
      render();
    });
    elements.choices.append(replay);
  } else {
    elements.sceneLabel.textContent = snapshot.current_node.id.replaceAll("_", " ").toUpperCase();
    elements.narrative.textContent = snapshot.current_node.text;
    for (const choice of snapshot.current_node.choices) {
      const button = document.createElement("button");
      button.className = "choice";
      const title = document.createElement("span");
      title.textContent = choice.text;
      const effects = document.createElement("small");
      effects.textContent = Object.entries(choice.effects)
        .map(([id, delta]) => `${resourceLabel(id)} ${delta > 0 ? "+" : ""}${delta}`)
        .join(" · ");
      button.append(title, effects);
      button.addEventListener("click", () => safely(() => engine.choose(choice.id)) && render());
      elements.choices.append(button);
    }
  }

  elements.history.replaceChildren(
    ...snapshot.history.map((entry) => {
      const item = document.createElement("li");
      const step = document.createElement("span");
      step.textContent = String(entry.step);
      const detail = document.createElement("div");
      const choiceText = document.createElement("strong");
      choiceText.textContent = entry.choice_text;
      const effectText = document.createElement("small");
      effectText.textContent = Object.entries(entry.effects)
        .map(([id, delta]) => `${resourceLabel(id)} ${delta > 0 ? "+" : ""}${delta}`)
        .join(" · ");
      detail.append(choiceText, effectText);
      item.append(step, detail);
      return item;
    }),
  );
  if (!snapshot.history.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "선택 기록이 아직 없습니다.";
    elements.history.append(empty);
  }

  elements.evidence.replaceChildren(
    ...loadedGame.design_notes.map((note) => {
      const item = document.createElement("li");
      const constraint = document.createElement("strong");
      constraint.textContent = note.constraint;
      const evidenceIds = document.createElement("small");
      evidenceIds.textContent = note.evidence_ids.join(" · ");
      item.append(constraint, evidenceIds);
      return item;
    }),
  );
}

function resourceLabel(id) {
  return loadedGame.resources.find((resource) => resource.id === id)?.label ?? id;
}

function safely(action) {
  try {
    action();
    elements.error.hidden = true;
    return true;
  } catch (error) {
    elements.error.textContent = error.message;
    elements.error.hidden = false;
    return false;
  }
}

async function safelyAsync(action) {
  try {
    await action();
    elements.error.hidden = true;
    return true;
  } catch (error) {
    elements.error.textContent = error.message;
    elements.error.hidden = false;
    return false;
  }
}

elements.gameSelect.addEventListener("change", () => safelyAsync(() => loadDemo(elements.gameSelect.value)));
elements.reset.addEventListener("click", () => {
  if (engine) {
    engine.reset();
    render();
  }
});
elements.upload.addEventListener("change", (event) => {
  const [file] = event.target.files;
  if (!file) return;
  const reader = new FileReader();
  reader.addEventListener("load", () => safely(() => loadGame(JSON.parse(reader.result))));
  reader.readAsText(file, "utf-8");
});

safelyAsync(() => loadDemo("generated"));
