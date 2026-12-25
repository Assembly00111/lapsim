// One editable car value: input, unit, badge, range check. Used by Setup and Compare.
import { h } from "./dom.js";
import { plainUnit } from "./format.js";
import { isPlaceholder, isUnverified, problem } from "./store.js";

export function badge(entry) {
  if (isPlaceholder(entry)) return h("span", { class: "badge badge-placeholder", title: entry.source }, "Placeholder");
  if (isUnverified(entry)) return h("span", { class: "badge", title: entry.source }, "Check rulebook");
  if (entry.source === "user-entered") return h("span", { class: "badge badge-own" }, "User-entered");
  return h("span", { class: "badge", title: entry.source }, entry.source);
}

// "1,200" could mean 1200 or 1.2, so commas are refused rather than guessed.
function parse(text) {
  const clean = text.trim().replace("\u2212", "-");
  if (/,/.test(clean)) return { error: "Use a point for decimals and no thousands separator." };
  if (clean === "" || !Number.isFinite(Number(clean))) return { error: "Enter a number." };
  return { value: Number(clean) };
}

const unusual = (field, value) =>
  field.usual && (value < field.usual[0] || value > field.usual[1])
    ? `Unusual: most cars are between ${field.usual[0]} and ${field.usual[1]}${field.unit === "-" ? "" : " " + plainUnit(field.unit)}. Check the unit.`
    : "";

// `label` false: the caller already names the row, so only an accessible name is set.
export function valueInput(store, setup, field, { label = false } = {}) {
  const entry = setup.config[field.name];
  const id = `${field.name}-${setup.id}-${label ? "row" : "cell"}`;
  const message = h("p", { class: "field-message", id: `${id}-message` }, unusual(field, entry.value));
  const named = label ? {} : { "aria-label": `${field.label}, ${setup.config.name}` };

  if (field.name === "regen_enabled") {
    const box = h("input", {
      type: "checkbox", id, checked: entry.value, ...named,
      onchange: () => store.setValue(setup.id, field.name, box.checked),
    });
    return { id, control: h("span", { class: "value value-check" }, box, h("label", { for: id }, entry.value ? "On" : "Off")), message };
  }

  const input = h("input", {
    type: "text", id, value: String(entry.value), autocomplete: "off", spellcheck: "false",
    inputmode: field.minimum === null ? "text" : "decimal", "aria-describedby": `${id}-message`, ...named,
    class: isPlaceholder(entry) ? "taped" : null,
  });
  const commit = (confirming) => {
    const { value, error } = parse(input.value);
    const reason = error ?? problem(field, value);
    input.setAttribute("aria-invalid", reason ? "true" : "false");
    message.classList.toggle("is-error", Boolean(reason));
    if (reason) {
      message.textContent = `${reason} Not saved; still using ${entry.value}.`;
    } else if (value !== entry.value || (confirming && isPlaceholder(entry))) {
      store.setValue(setup.id, field.name, value);
    } else {
      message.textContent = unusual(field, value);
    }
  };
  input.addEventListener("change", () => commit(false));
  input.addEventListener("keydown", (event) => event.key === "Enter" && commit(true));
  const unit = plainUnit(field.unit);
  return { id, control: h("span", { class: "value" }, input, unit && h("span", { class: "unit" }, unit)), message };
}
