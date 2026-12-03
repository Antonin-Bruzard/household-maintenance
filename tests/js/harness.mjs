// Shared fake DOM + loader for the frontend Node tests (not a test file).
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
export const FRONTEND = path.resolve(here, "..", "..", "custom_components", "household_maintenance", "frontend");
export const CARD = path.join(FRONTEND, "household-maintenance-card.js");
export const PANEL = path.join(FRONTEND, "panel.js");

export class FakeEvent {
  constructor(type, init = {}) {
    this.type = type;
    Object.assign(this, init);
    this.defaultPrevented = false;
    this.button = 0;
  }
  preventDefault() {
    this.defaultPrevented = true;
  }
  stopPropagation() {}
}

export class FakeNode {
  constructor(tagName) {
    this.tagName = tagName;
    this.children = [];
    this.parentNode = null;
    this.dataset = {};
    this.style = {};
    this.attributes = {};
    this._listeners = {};
    this.className = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.id = "";
    this.required = false;
    this.name = "";
    this.readOnly = false;
    this.type = "";
    this.tabIndex = 0;
    this._text = "";
  }
  addEventListener(type, fn) {
    (this._listeners[type] ||= []).push(fn);
  }
  removeEventListener(type, fn) {
    const list = this._listeners[type] || [];
    const index = list.indexOf(fn);
    if (index !== -1) list.splice(index, 1);
  }
  dispatchEvent(ev) {
    for (const fn of (this._listeners[ev.type] || []).slice()) fn(ev);
    return !ev.defaultPrevented;
  }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
  }
  getAttribute(name) {
    return this.attributes[name];
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }
  append(...nodes) {
    for (let node of nodes) {
      // Like the real DOM: append(null) renders the text "null", never nothing.
      if (typeof node !== "object" || node === null || Array.isArray(node)) {
        const text = new FakeNode("#text");
        text._text = String(node);
        node = text;
      }
      node.parentNode = this;
      this.children.push(node);
    }
  }
  appendChild(node) {
    this.append(node);
    return node;
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  get textContent() {
    if (this._text) return this._text;
    return this.children.map((child) => child.textContent).join("");
  }
  set textContent(value) {
    this._text = String(value);
    this.children = [];
  }
  get firstChild() {
    return this.children[0] || null;
  }
  focus() {}
  click() {
    for (const fn of (this._listeners.click || []).slice()) fn(new FakeEvent("click", { target: this }));
  }
  querySelector() {
    return null;
  }
}

export class FakeShadowRoot extends FakeNode {
  constructor() {
    super("#shadow-root");
    this.activeElement = null;
  }
}

export class FakeHTMLElement extends FakeNode {
  constructor() {
    super("htmlelement");
  }
  attachShadow() {
    this.shadowRoot = new FakeShadowRoot();
    return this.shadowRoot;
  }
}

export function loadFrontend(file) {
  const source = fs.readFileSync(file, "utf8");
  const registry = new Map();
  const sandbox = {
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    console,
    CSS: { escape: (value) => String(value) },
    CustomEvent: FakeEvent,
    HTMLElement: FakeHTMLElement,
    customElements: {
      get: (name) => registry.get(name),
      define: (name, cls) => {
        if (registry.has(name)) throw new Error(`already defined: ${name}`);
        registry.set(name, cls);
      },
    },
    document: { createElement: (tag) => new FakeNode(tag), execCommand: () => false },
    navigator: {},
    history: { pushState() {} },
  };
  sandbox.window = sandbox;
  sandbox.dispatchEvent = () => true;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox, { filename: file });
  return { sandbox, registry };
}


export function hassWith(states, locale) {
  return {
    locale: { language: "en", time_zone: "UTC", ...(locale || {}) },
    config: { time_zone: "UTC" },
    user: { id: "u1", name: "User", is_admin: true },
    areas: {},
    states: states || {},
    callWS: async () => ({}),
  };
}

export function findAll(node, predicate, out = []) {
  if (node === null || typeof node !== "object") return out;
  if (predicate(node)) out.push(node);
  for (const child of node.children || []) findAll(child, predicate, out);
  return out;
}

export function allText(node) {
  if (node === null || typeof node !== "object") return "";
  const own = [node._text, ...Object.values(node.attributes || {}), node.value, node.title].filter((v) => typeof v === "string");
  return own.concat((node.children || []).map(allText)).join("\n");
}
