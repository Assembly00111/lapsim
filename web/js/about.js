// About screen. Its text is plain HTML in the template "about-text" in index.html.
import { h } from "./dom.js";

export function createAbout() {
  const root = h("section", { class: "screen prose", id: "screen-about" }, document.getElementById("about-text").content.cloneNode(true));
  return { root, update() {}, inUse: () => [] };
}
