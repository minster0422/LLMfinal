export class GameEngine {
  constructor(game) {
    this.game = structuredClone(game);
    this.resourceDefinitions = new Map(game.resources.map((resource) => [resource.id, resource]));
    this.nodes = new Map(game.nodes.map((node) => [node.id, node]));
    this.endings = new Map(game.endings.map((ending) => [ending.id, ending]));
    this.reset();
  }

  reset() {
    this.currentNodeId = this.game.start_node;
    this.currentEndingId = null;
    this.resources = Object.fromEntries(
      this.game.resources.map((resource) => [resource.id, resource.initial]),
    );
    this.history = [];
    return this.snapshot();
  }

  get finished() {
    return this.currentEndingId !== null;
  }

  currentNode() {
    return this.finished ? null : this.nodes.get(this.currentNodeId);
  }

  currentEnding() {
    return this.finished ? this.endings.get(this.currentEndingId) : null;
  }

  choose(choiceId) {
    if (this.finished) {
      throw new Error("이미 엔딩에 도달했습니다. 새 게임을 시작하세요.");
    }
    const node = this.currentNode();
    if (!node) {
      throw new Error(`현재 노드를 찾을 수 없습니다: ${this.currentNodeId}`);
    }
    const choice = node.choices.find((candidate) => candidate.id === choiceId);
    if (!choice) {
      throw new Error(`현재 노드에 없는 선택지입니다: ${choiceId}`);
    }

    const nextResources = { ...this.resources };
    for (const [resourceId, delta] of Object.entries(choice.effects)) {
      const definition = this.resourceDefinitions.get(resourceId);
      if (!definition) {
        throw new Error(`정의되지 않은 자원입니다: ${resourceId}`);
      }
      const nextValue = nextResources[resourceId] + delta;
      if (nextValue < definition.min || nextValue > definition.max) {
        throw new Error(
          `${definition.label} 값 ${nextValue}이 허용 범위 ${definition.min}~${definition.max}를 벗어납니다.`,
        );
      }
      nextResources[resourceId] = nextValue;
    }

    const record = {
      step: this.history.length + 1,
      node_id: node.id,
      node_text: node.text,
      choice_id: choice.id,
      choice_text: choice.text,
      effects: { ...choice.effects },
      resources_before: { ...this.resources },
      resources_after: { ...nextResources },
      next: { ...choice.next },
    };
    this.resources = nextResources;
    this.history.push(record);

    if (choice.next.type === "ending") {
      this.currentEndingId = choice.next.id;
      this.currentNodeId = null;
    } else {
      this.currentNodeId = choice.next.id;
    }
    return this.snapshot();
  }

  snapshot() {
    return {
      title: this.game.metadata.title,
      current_node: this.currentNode() ? structuredClone(this.currentNode()) : null,
      current_ending: this.currentEnding() ? structuredClone(this.currentEnding()) : null,
      resources: { ...this.resources },
      history: structuredClone(this.history),
      finished: this.finished,
    };
  }
}

export function basicContractCheck(game) {
  const errors = [];
  if (!game || typeof game !== "object") errors.push("게임 파일은 JSON 객체여야 합니다.");
  for (const field of ["metadata", "resources", "start_node", "nodes", "endings", "design_notes"]) {
    if (!(field in (game ?? {}))) errors.push(`필수 필드가 없습니다: ${field}`);
  }
  if (!Array.isArray(game?.nodes) || game.nodes.length < 2) errors.push("노드는 최소 2개여야 합니다.");
  if (!Array.isArray(game?.endings) || game.endings.length < 2) errors.push("엔딩은 최소 2개여야 합니다.");
  if (!Array.isArray(game?.resources) || game.resources.length < 1) errors.push("자원이 최소 1개 필요합니다.");
  return errors;
}
