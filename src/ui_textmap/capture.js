() => {
  const entries = [];
  const segmenter = new Intl.Segmenter(undefined, {granularity: "grapheme"});
  const roles = {a: "link", button: "button", nav: "navigation", main: "main",
    dialog: "dialog", menu: "list", ul: "list", ol: "list", li: "listitem",
    select: "combobox", textarea: "textbox", label: "label"};
  const skip = new Set(["script", "style", "noscript", "template", "head", "option"]);
  const regionRoles = new Set(["dialog", "navigation", "menu", "menubar", "main", "list"]);

  function rect(box) {
    return {x: box.x, y: box.y, width: box.width, height: box.height};
  }

  function roleOf(el) {
    if (el.hasAttribute("role")) {
      const explicitRole = el.getAttribute("role").trim().split(/\s+/)[0];
      if (explicitRole) return explicitRole;
    }
    if (/^h[1-6]$/.test(el.localName)) return "heading";
    if (el.localName === "input") {
      if (["button", "reset", "submit"].includes(el.type)) return "button";
      return ["checkbox", "radio", "range"].includes(el.type) ? el.type : "textbox";
    }
    return roles[el.localName];
  }

  function record(text, origin, path, element, role, context, node) {
    if (!text.trim()) return;
    const characters = [];
    const range = node ? document.createRange() : null;
    let start = 0;
    let hasLayout = false;
    for (const {segment, index} of segmenter.segment(text)) {
      const end = start + Array.from(segment).length;
      let rects = null;
      if (node) {
        range.setStart(node, index);
        range.setEnd(node, index + segment.length);
        rects = Array.from(range.getClientRects())
          .filter(box => box.width > 0 && box.height > 0).map(rect);
        if (rects.length) hasLayout = true;
      }
      characters.push({text: segment, start, end, rects});
      start = end;
    }
    const box = element.getBoundingClientRect();
    if (node ? !hasLayout : !box.width || !box.height) return;
    entries.push({text, origin, path, role, context, identifier: element.id || null,
                  bounds: rect(box), characters});
  }

  function visit(el, path, parentRole, context) {
    if (skip.has(el.localName)) return;
    if (el.localName === "input" && el.type === "password") return;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.contentVisibility === "hidden" ||
        Number(style.opacity) === 0) return;
    const visible = style.visibility === "visible";
    const ownRole = roleOf(el);
    const role = ownRole || parentRole;
    const region = regionRoles.has(ownRole);
    const nested = region ? [...context, el.getAttribute("aria-label") || el.id || ownRole] : context;
    if (visible) {
      if (el.matches("input[type=button],input[type=submit],input[type=reset]") && el.value) {
        record(el.value, "button-value", path, el, role, nested);
      } else if (el.matches("input:placeholder-shown,textarea:placeholder-shown")) {
        record(el.placeholder, "placeholder", path, el, role, nested);
      } else if (el.localName === "select") {
        for (const option of el.selectedOptions)
          record(option.label, "selected-option", path + "/option-" + option.index, el, role, nested);
      }
    }
    if (["select", "textarea", "input"].includes(el.localName)) return;
    const root = el.shadowRoot || el;
    const prefix = el.shadowRoot ? path + "/shadow" : path;
    const children = el.localName === "slot" && el.assignedNodes().length
      ? el.assignedNodes() : root.childNodes;
    Array.from(children).forEach((child, index) => {
      const childPath = prefix + "/" + index;
      if (child.nodeType === Node.ELEMENT_NODE) visit(child, childPath, role, nested);
      if (visible && child.nodeType === Node.TEXT_NODE)
        record(child.data, "dom-text", childPath, el, role, nested, child);
    });
  }

  visit(document.documentElement, "0", "text", []);
  return {screen: {title: document.title, url: location.href,
                   viewport: {width: innerWidth, height: innerHeight},
                   scroll: {x: scrollX, y: scrollY}}, entries};
}
