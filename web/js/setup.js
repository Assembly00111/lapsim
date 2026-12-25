// Setup screen: edit, name, copy, import and export car setups.
import { h, options, saveFile } from "./dom.js";
import { badge, valueInput } from "./fields.js";
import { Cancelled } from "./engine.js";

const GROUPS = ["Aero", "Mass", "Tyres", "Powertrain", "Battery"];

export function createSetup({ store, engine }) {
  const root = h("section", { class: "screen", id: "screen-setup" });
  let notice = null; // { text, bad }

  const say = (text, bad = false) => {
    notice = { text, bad };
    update();
  };

  async function importFile(input) {
    const file = input.files[0];
    if (!file) return;
    try {
      if (file.size > 200_000) throw new Error(`${file.name}: too large to be a setup file.`);
      say(`Checking ${file.name}. This waits until the simulator has loaded.`);
      const name = file.name.replace(/(\.setup|\.local)?\.(ya?ml|json|txt)$/i, "");
      store.add(await engine.run("read_setup", { text: await file.text(), name }));
      say(`Imported "${store.setup("setup").config.name}".`);
    } catch (error) {
      say(`Not imported. ${error.message}`, true);
    }
  }

  async function exportSetup() {
    const { config } = store.setup("setup");
    try {
      if (engine.status.state !== "ready") say("Export starts as soon as the simulator has loaded.");
      const text = await engine.run("write_setup", { setup: config });
      const file = `${config.name.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "setup"}.setup.yaml`;
      saveFile(file, text);
      say(`Exported ${file}. It holds your car values, so share it privately.`);
    } catch (error) {
      say(error instanceof Cancelled ? "Not exported: the simulator did not load." : `Not exported. ${error.message}`, true);
    }
  }

  function toolbar(setup) {
    const file = h("input", { type: "file", accept: ".yaml,.yml,.json,.txt", hidden: true, id: "import-file", onchange: () => importFile(file) });
    const name = h("input", {
      type: "text", id: "setup-name", value: setup.config.name, maxlength: "60", autocomplete: "off",
      onchange: () => (name.value.trim() ? store.rename(setup.id, name.value.trim()) : (name.value = setup.config.name)),
    });
    return h("div", { class: "toolbar" },
      h("label", { class: "control" }, "Setup",
        h("select", { id: "setup-select", onchange: (e) => { notice = null; store.choose("setup", e.target.value); } }, options(store.setups, setup.id))),
      h("label", { class: "control" }, "Name", name),
      h("div", { class: "buttons" },
        h("button", { type: "button", id: "setup-copy", onclick: () => { store.add(setup.config); say("Copied. You are editing the copy."); } }, "Copy"),
        h("button", { type: "button", id: "setup-new", onclick: () => { store.add({ ...store.defaults.setups[0], name: "New setup" }); say("New setup, filled with placeholders."); } }, "New"),
        h("button", { type: "button", id: "setup-delete", disabled: store.setups.length < 2,
          onclick: () => confirm(`Delete "${setup.config.name}" from this browser?`) && (store.remove(setup.id), say("Deleted.")) }, "Delete"),
        h("button", { type: "button", id: "setup-import", onclick: () => file.click() }, "Import"),
        h("button", { type: "button", id: "setup-export", onclick: exportSetup }, "Export"),
        file));
  }

  function row(setup, field) {
    const { id, control, message } = valueInput(store, setup, field, { label: true });
    return h("div", { class: "row", "data-field": field.name },
      h("div", { class: "row-name" }, h("label", { for: id }, field.label), h("p", { class: "help" }, field.help)),
      control, badge(setup.config[field.name]), message);
  }

  function update() {
    // Keep the keyboard position: a saved edit redraws the form.
    const focused = root.contains(document.activeElement) ? document.activeElement.id : null;
    const setup = store.setup("setup");
    root.replaceChildren(
      h("h1", {}, "Setup"),
      h("p", { class: "lead" }, "Enter your car's values. Striped fields are placeholders: invented numbers until you replace them. If one happens to be right, press Enter in its field to confirm it. ",
        h("a", { href: "#about" }, "New to lap simulators? Read this first.")),
      toolbar(setup),
      h("p", { class: notice?.bad ? "notice is-error" : "notice", role: "status", id: "setup-notice" }, notice?.text ?? ""),
      h("div", { class: "groups" },
        GROUPS.map((group) =>
          h("fieldset", { class: `group group-${group.toLowerCase()}` }, h("legend", {}, group),
            store.fields.filter((f) => f.group === group).map((f) => row(setup, f))))),
      h("p", { class: "help" }, "Setups are saved in this browser only. Clearing site data deletes them, so export the ones you need."));
    if (focused) document.getElementById(focused)?.focus();
  }

  return { root, update, inUse: () => [store.setup("setup")] };
}
