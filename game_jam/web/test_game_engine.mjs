import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

import { GameEngine } from "./game_engine.mjs";

const here = dirname(fileURLToPath(import.meta.url));

async function load(name) {
  return JSON.parse(await readFile(resolve(here, "../fixtures", name), "utf-8"));
}

test("three fixtures initialize and expose their start node", async () => {
  for (const name of ["valid_station.json", "valid_library.json", "valid_festival.json"]) {
    const game = await load(name);
    const engine = new GameEngine(game);
    assert.equal(engine.snapshot().current_node.id, game.start_node);
    assert.deepEqual(engine.snapshot().resources, Object.fromEntries(game.resources.map((item) => [item.id, item.initial])));
  }
});

test("the same choices produce the same trace and ending", async () => {
  const game = await load("valid_station.json");
  const first = new GameEngine(game);
  const second = new GameEngine(game);
  for (const choice of ["share", "repair"]) {
    first.choose(choice);
    second.choose(choice);
  }
  assert.deepEqual(first.snapshot(), second.snapshot());
  assert.equal(first.snapshot().current_ending.id, "together");
  assert.deepEqual(first.snapshot().resources, { oxygen: 2, trust: 9 });
});

test("reset restores initial state", async () => {
  const game = await load("valid_library.json");
  const engine = new GameEngine(game);
  engine.choose("compare");
  const reset = engine.reset();
  assert.equal(reset.history.length, 0);
  assert.equal(reset.current_node.id, "desk");
  assert.deepEqual(reset.resources, { time: 7, evidence: 2 });
});

test("invalid choices are rejected", async () => {
  const game = await load("valid_festival.json");
  const engine = new GameEngine(game);
  assert.throws(() => engine.choose("invented"), /없는 선택지/);
});

test("every declared ending has a graph path", async () => {
  for (const name of ["valid_station.json", "valid_library.json", "valid_festival.json"]) {
    const game = await load(name);
    const nodes = new Map(game.nodes.map((node) => [node.id, node]));
    const reachedNodes = new Set();
    const reachedEndings = new Set();
    const pending = [game.start_node];
    while (pending.length) {
      const current = pending.pop();
      if (reachedNodes.has(current)) continue;
      reachedNodes.add(current);
      for (const choice of nodes.get(current).choices) {
        if (choice.next.type === "ending") reachedEndings.add(choice.next.id);
        else pending.push(choice.next.id);
      }
    }
    assert.deepEqual(reachedEndings, new Set(game.endings.map((ending) => ending.id)));
  }
});
