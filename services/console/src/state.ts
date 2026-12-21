/** Mise à jour pure de l'état des lignes à partir du flux live (testée sans navigateur). */
import type { LineState } from "./api";
import type { LiveMessage } from "./live";

export type States = Record<string, { state: LineState; reason?: string }>;

export function applyLive(states: States, msg: LiveMessage): States {
  if (msg.type !== "line_status") return states;
  const { line_ref, state, reason } = msg.data;
  if (states[line_ref]?.state === state && states[line_ref]?.reason === reason) return states;
  return { ...states, [line_ref]: { state, reason } };
}
