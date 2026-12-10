/**
 * Availability hint for new work; APIs remain responsible for authorisation.
 * A template is never offered: people copy it, they do not run it.
 */
export function isAvailableAgent(agent: unknown): boolean {
  if (!agent || typeof agent !== "object") return false;
  const row = agent as { status?: unknown; disabled?: unknown; isTemplate?: unknown };
  return row.status === "published" && row.disabled === false && row.isTemplate !== true;
}
