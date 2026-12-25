// Setups, uploaded tracks and choices, kept in this browser only.
const KEY = "lapsim:v1";

export const isPlaceholder = (entry) => /placeholder/i.test(entry.source);
export const isUnverified = (entry) => /verify in current rulebook/i.test(entry.source);

// Why a value cannot be used, or null. The same rules as lapsim/car.py, which checks again.
export function problem(field, value) {
  if (field.name === "regen_enabled") return typeof value === "boolean" ? null : "Must be on or off.";
  if (typeof value !== "number" || !Number.isFinite(value)) return "Enter a number.";
  if (field.minimum !== null && (value < 0 || (value === 0 && !field.zeroAllowed))) {
    return field.zeroAllowed ? "Must be zero or more." : "Must be more than zero.";
  }
  if (field.maximum !== null && value > field.maximum) return `Is a fraction, so at most ${field.maximum}.`;
  return null;
}

export class Store extends EventTarget {
  constructor(defaults) {
    super();
    this.fields = defaults.fields;
    this.defaults = defaults;
    this.warning = null;
    this.read();
    addEventListener("storage", (event) => {
      if (event.key !== KEY) return; // changed in another tab
      this.read();
      this.dispatchEvent(new Event("change"));
    });
  }

  read() {
    let saved = null;
    try {
      const text = localStorage.getItem(KEY);
      if (text) {
        try {
          saved = JSON.parse(text);
        } catch {
          localStorage.setItem(`${KEY}:damaged`, text);
          this.warning = "The setups saved in this browser were damaged, so the placeholder setups are shown.";
        }
      }
    } catch {
      this.warning = "This browser does not allow saving. Export your setups before you close the page.";
    }
    const setups = Array.isArray(saved?.setups) ? saved.setups.filter((s) => this.isSetup(s)) : [];
    if (saved && setups.length < (saved.setups?.length ?? 1)) {
      this.warning = "Some saved setups could not be read and were left out.";
    }
    const samples = this.defaults.setups.map((config, i) => ({ id: `sample-${i + 1}`, config: structuredClone(config) }));
    const tracks = Array.isArray(saved?.tracks) ? saved.tracks : [];
    this.state = {
      setups: setups.length ? setups : samples,
      tracks: tracks.filter((t) => typeof t?.id === "string" && typeof t.text === "string" && typeof t.name === "string"),
      choice: { ...(saved?.choice ?? {}) },
    };
  }

  isSetup(setup) {
    return (
      typeof setup?.id === "string" &&
      typeof setup.config?.name === "string" &&
      this.fields.every((field) => {
        const entry = setup.config[field.name];
        return entry && entry.unit === field.unit && typeof entry.source === "string" && !problem(field, entry.value);
      })
    );
  }

  save() {
    try {
      localStorage.setItem(KEY, JSON.stringify(this.state));
    } catch {
      this.warning = "This browser could not save the change. Export your setups before you close the page.";
    }
    this.dispatchEvent(new Event("change"));
  }

  // --- setups ---
  get setups() {
    return this.state.setups.map(({ id, config }) => ({ id, name: config.name }));
  }

  // The setup chosen for one purpose: "setup", "a" or "b".
  setup(role) {
    const { setups, choice } = this.state;
    const fallback = role === "b" ? setups[1] ?? setups[0] : setups[0];
    return setups.find((s) => s.id === choice[role]) ?? fallback;
  }

  choose(role, id) {
    this.state.choice[role] = id;
    this.save();
  }

  setValue(id, name, value) {
    const entry = this.state.setups.find((s) => s.id === id).config[name];
    entry.value = value;
    entry.source = "user-entered";
    this.save();
  }

  rename(id, name) {
    this.state.setups.find((s) => s.id === id).config.name = name;
    this.save();
  }

  add(config) {
    const names = new Set(this.setups.map((s) => s.name));
    let name = config.name;
    for (let n = 2; names.has(name); n++) name = `${config.name} (${n})`;
    const id = crypto.randomUUID?.() ?? `s${Date.now()}${Math.random()}`;
    this.state.setups.push({ id, config: { ...structuredClone(config), name } });
    this.state.choice.setup = id;
    this.save();
  }

  remove(id) {
    this.state.setups = this.state.setups.filter((s) => s.id !== id);
    this.save();
  }

  // --- tracks ---
  get tracks() {
    return [...this.defaults.tracks, ...this.state.tracks];
  }

  get track() {
    return this.tracks.find((t) => t.id === this.state.choice.track) ?? this.defaults.tracks[0];
  }

  addTrack(track) {
    const id = `upload-${Date.now()}`;
    this.state.tracks.push({ ...track, id });
    this.state.choice.track = id;
    this.save();
  }

  removeTrack(id) {
    this.state.tracks = this.state.tracks.filter((t) => t.id !== id);
    this.save();
  }
}
