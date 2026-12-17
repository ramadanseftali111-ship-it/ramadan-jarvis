/** Marks the app idle (hidden, unfocused or no input for a while) so heavy
 *  animations and the 3D render loop can pause. Consumers read
 *  `document.documentElement.dataset.idle === "1"`. */
const IDLE_MS = 5000;

export function installActivityWatcher(idleMs = IDLE_MS): () => void {
  const root = document.documentElement;
  let timer: number | undefined;

  const setIdle = (idle: boolean) => {
    root.dataset.idle = idle ? "1" : "0";
  };
  const goIdle = () => {
    window.clearTimeout(timer);
    setIdle(true);
  };
  const wake = () => {
    setIdle(false);
    window.clearTimeout(timer);
    timer = window.setTimeout(goIdle, idleMs);
  };
  const onVisibility = () => (document.hidden ? goIdle() : wake());

  const events = ["pointermove", "pointerdown", "keydown", "wheel"] as const;
  events.forEach((name) => window.addEventListener(name, wake, { passive: true }));
  window.addEventListener("focus", wake);
  window.addEventListener("blur", goIdle);
  document.addEventListener("visibilitychange", onVisibility);
  wake();

  return () => {
    window.clearTimeout(timer);
    events.forEach((name) => window.removeEventListener(name, wake));
    window.removeEventListener("focus", wake);
    window.removeEventListener("blur", goIdle);
    document.removeEventListener("visibilitychange", onVisibility);
  };
}
