/**
 * Browsers can keep a whole page in memory and show it again on Back or Forward, exactly as it was left. After signing out, that would bring
 * back a signed-in page with its records. A page that returns this way is emptied at once and loaded again, so the server decides what it shows.
 */
export function reloadWhenRestored(reload: () => void = () => window.location.reload()) {
  const shown = (event: PageTransitionEvent) => {
    if (!event.persisted) return;
    document.body.hidden = true;
    reload();
  };
  window.addEventListener("pageshow", shown);
  return () => window.removeEventListener("pageshow", shown);
}
