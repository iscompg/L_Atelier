import { useId } from "react";
import { useGlide } from "../lib/motion";
import { useTheme, type ThemePref } from "../lib/theme";
import { Icon } from "./icons";

const OPTIONS: { id: ThemePref; label: string; icon: string }[] = [
  { id: "light", label: "Light", icon: "sun" },
  { id: "dark", label: "Dark", icon: "moon" },
  { id: "system", label: "System", icon: "system" },
];

/** Light, dark or the system's setting, as a radio group (arrow keys move between options). */
export function ThemeSwitch() {
  const [pref, setPref] = useTheme();
  const name = useId();
  const box = useGlide<HTMLDivElement>("label:has(input:checked)", pref);
  return (
    <div ref={box} className="theme-switch glide" role="radiogroup" aria-label="Colour theme">
      {OPTIONS.map((o) => (
        <label key={o.id} title={o.id === "system" ? "Follow the device's light or dark setting" : `${o.label} theme`}>
          <input type="radio" name={name} value={o.id} checked={pref === o.id} onChange={() => setPref(o.id)} aria-label={`${o.label} theme`} />
          <Icon name={o.icon} /><span className="theme-text">{o.label}</span>
        </label>
      ))}
    </div>
  );
}
