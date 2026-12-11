import type { Definition, SetupSelection } from "./types";

export type MergeResult = {
  definition: Definition;
  /** How many of each kind were new to the definition. */
  added: { tools: number; skills: number; collections: number };
};

type Binding = NonNullable<Definition["tools"]>[number];

// A binding without `include` gives the whole server, as the API reads it.
function wholeServer(binding: Binding): boolean {
  return binding.include === undefined || binding.include.includes("*");
}

/**
 * Add the chosen tools, skills and knowledge bases to an agent definition.
 *
 * Nothing already there is removed or changed: a binding that gives a whole server
 * stays as it is, and every binding keeps its overrides.
 */
export function mergeSetup(definition: Definition, selection: SetupSelection): MergeResult {
  const tools = [...(definition.tools ?? [])];
  let addedTools = 0;
  for (const { server, tool } of selection.tools) {
    const index = tools.findIndex((binding) => binding.server === server);
    const binding = tools[index];
    if (!binding) {
      tools.push({ server, version: "*", include: [tool] });
      addedTools += 1;
      continue;
    }
    if (wholeServer(binding) || binding.include?.includes(tool)) continue;
    tools[index] = { ...binding, include: [...(binding.include ?? []), tool] };
    addedTools += 1;
  }

  const skills = [...(definition.skills ?? [])];
  let addedSkills = 0;
  for (const slug of selection.skills) {
    if (skills.includes(slug)) continue;
    skills.push(slug);
    addedSkills += 1;
  }

  const collections = [...(definition.knowledge?.collections ?? [])];
  let addedCollections = 0;
  for (const slug of selection.collections) {
    if (collections.includes(slug)) continue;
    collections.push(slug);
    addedCollections += 1;
  }

  const next: Definition = { ...definition };
  if (addedTools) next.tools = tools;
  if (addedSkills) next.skills = skills;
  if (addedCollections) next.knowledge = { ...definition.knowledge, collections };
  return {
    definition: next,
    added: { tools: addedTools, skills: addedSkills, collections: addedCollections },
  };
}
