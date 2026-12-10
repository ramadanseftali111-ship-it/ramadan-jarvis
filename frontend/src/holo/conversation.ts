// Session-only conversation log (user ↔ JARVIS). Kept in memory, cleared on sign-out; no AI involved yet.
import { useSyncExternalStore } from "react";

export interface ChatMessage { id: string; from: "user" | "jarvis"; text: string; at: number }

let messages: ChatMessage[] = [];
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
let seq = 0;

export function addMessage(from: ChatMessage["from"], text: string) {
  messages = [...messages, { id: `m${Date.now()}-${seq++}`, from, text, at: Date.now() }].slice(-100);
  emit();
}

export function clearConversation() {
  messages = [];
  emit();
}

export function useConversation(): ChatMessage[] {
  return useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => messages);
}
