/* visualize runtime: theme widgets, tooltips, carousel, controls, Tweak, charts helpers. MIT. */
(() => {
  "use strict";

  const series = i => `var(--viz-series-${((i - 1) % 6) + 1})`;
  const esc = value =>
    String(value ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmtNum = (n, digits = 0) =>
    Number.isFinite(n) ? new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(n) : "—";
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const langText = (traditional, simplified, english) => {
    const lang = document.documentElement.lang;
    return !/^zh/i.test(lang) ? english : /Hant|TW|HK/i.test(lang) ? traditional : simplified;
  };

  // ---------------------------------------------------------------- state shim
  const stateKey = "visualize:" + location.pathname + location.search;
  let memoryState = null;
  const loadState = () => {
    try {
      const raw = localStorage.getItem(stateKey);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return memoryState;
    }
  };
  const saveState = value => {
    memoryState = value;
    try {
      if (value == null) localStorage.removeItem(stateKey);
      else localStorage.setItem(stateKey, JSON.stringify(value));
    } catch {
      /* opaque origin or storage disabled: keep in memory */
    }
  };
  // ---------------------------------------------------------------- toolbar
  const toolIcon = paths => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
  function toolButton(cls, click) {
    const button = document.createElement("button");
    button.className = "viz-toolbar-button " + cls;
    button.type = "button";
    button.addEventListener("click", click);
    return button;
  }
  function toolLabel(button, label) {
    button.setAttribute("aria-label", label);
    button.title = label;
  }
  // ---------------------------------------------------------------- theme
  const themeKey = "visualize:theme";
  const themeMedia = globalThis.matchMedia?.("(prefers-color-scheme: dark)") ?? null;
  let themePreference = null;
  try {
    const savedTheme = localStorage.getItem(themeKey);
    if (savedTheme === "light" || savedTheme === "dark") themePreference = savedTheme;
  } catch {
    /* opaque origin or storage disabled: fall back to the system theme */
  }
  let themeButton = null;
  const effectiveTheme = () => themePreference || (themeMedia?.matches ? "dark" : "light");
  const themeIcon = {
    light: toolIcon('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/>'),
    dark: toolIcon('<path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11Z"/>'),
  };
  function paintThemeToggle() {
    if (!themeButton) return;
    const next = effectiveTheme() === "dark" ? "light" : "dark";
    const label = next === "light"
      ? langText("切換至明亮主題", "切换至明亮主题", "Switch to light theme")
      : langText("切換至黑暗主題", "切换至黑暗主题", "Switch to dark theme");
    themeButton.innerHTML = themeIcon[next];
    toolLabel(themeButton, label);
  }
  const syncTheme = (notify = true) => {
    if (themePreference) document.documentElement.dataset.vizTheme = themePreference;
    else delete document.documentElement.dataset.vizTheme;
    if (themeButton) paintThemeToggle();
    if (notify) document.dispatchEvent(new CustomEvent("viz-theme-change", {
      detail: { theme: effectiveTheme(), preference: themePreference || "auto" },
    }));
  };
  const setTheme = value => {
    const next = value === "auto" || value == null ? null : value;
    if (next !== null && next !== "light" && next !== "dark")
      throw Error('VizTheme.set expects "light", "dark" or "auto"');
    const changed = next !== themePreference;
    themePreference = next;
    try {
      if (next) localStorage.setItem(themeKey, next);
      else localStorage.removeItem(themeKey);
    } catch {
      /* opaque origin or storage disabled: keep the in-memory preference */
    }
    syncTheme(changed);
  };
  const toggleTheme = () => setTheme(effectiveTheme() === "dark" ? "light" : "dark");
  const mountThemeToggle = () => {
    if (themeButton || document.querySelector("[data-viz-theme-toggle]")) return;
    const bar = document.createElement("div");
    bar.className = "viz-theme-bar";
    bar.dataset.vizThemeBar = "";
    const button = toolButton("viz-theme-toggle", toggleTheme);
    button.dataset.vizThemeToggle = "";
    bar.append(button);
    document.body.prepend(bar);
    themeButton = button;
    paintThemeToggle();
  };
  globalThis.VizTheme = Object.freeze({
    get theme() { return effectiveTheme(); },
    get preference() { return themePreference || "auto"; },
    set: setTheme,
    toggle: toggleTheme,
  });
  syncTheme(false);
  themeMedia?.addEventListener?.("change", () => { if (!themePreference) syncTheme(true); });
  // A file has no Pi message channel. Show a local, editable draft and require
  // a separate click to copy it. Never simulate a delivered message.
  function draft(input, options) {
    const text=typeof input==='string'?input:input?.prompt;
    if (typeof text!=='string' || !text.trim()) throw Error('draft: supply nonempty prompt text');
    const el=(name,value)=>{
      const node=document.createElement(name);
      if (value!=null) node.textContent=value;
      return node;
    };
    const dialog=el('dialog'), heading=options?.title || langText('帶回對話','带回对话','Continue in chat');
    dialog.className='viz-draft';
    dialog.setAttribute('aria-label',heading);
    const body=el('textarea'), copy=el('button',langText('複製','复制','Copy'));
    const close=el('button',langText('關閉','关闭','Close')), actions=el('div');
    const status=el('span',langText('複製後貼到對話，這裡不會自動傳送。','复制后贴到对话，这里不会自动发送。','Copy and paste into chat. Nothing is sent automatically.'));
    status.setAttribute('role','status');
    body.value=text;
    body.setAttribute('aria-label',heading);
    body.rows=Math.min(12, Math.max(5, String(text).split('\n').length + 1));
    body.spellcheck=false;
    copy.type=close.type='button';
    copy.className='btn btn-primary';close.className='btn';
    close.onclick=()=>dialog.close();
    copy.onclick=async()=>{
      try {
        await navigator.clipboard.writeText(body.value);
        status.textContent=langText('已複製，可貼到對話。','已复制，可贴到对话。','Copied. Paste into chat.');
      } catch {
        body.focus();body.select();
        status.textContent=langText('已選取，請手動複製。','已选取，请手动复制。','Selected. Copy the text manually.');
      }
    };
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    actions.append(close,copy);
    dialog.append(el('strong',heading),body,status,actions);
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }
  if (!globalThis.openai) {
    const initial = loadState();
    globalThis.openai = {
      widgetState: initial,
      setWidgetState(next) {
        this.widgetState = next;
        saveState(next);
        document.dispatchEvent(new CustomEvent("openai:set_globals", {
          detail: { globals: { widgetState: next } },
        }));
        return Promise.resolve();
      },
      sendFollowUpMessage(input) {
        draft(input);
        return Promise.resolve({sent:false});
      },
    };
  }
  /** Read persisted state for a fragment; returns null when absent. */
  globalThis.visualizeState = {
    draft,
    get: () => globalThis.openai?.widgetState ?? null,
    set(next) {
      saveState(next);
      if (globalThis.openai) globalThis.openai.widgetState = next;
      return Promise.resolve();
    },
  };

  /* @viz-feature:icons:start */
  // ---------------------------------------------------------------- icons
  const ICON_SRC = "https://cdn.jsdelivr.net/npm/lucide@1.17.0/dist/umd/lucide.min.js";
  let iconLoading = null;
  const loadIcons = () => {
    if (globalThis.lucide) return Promise.resolve(globalThis.lucide);
    if (!iconLoading) {
      iconLoading = new Promise(resolve => {
        const s = document.createElement("script");
        s.src = ICON_SRC;
        s.async = true;
        s.onload = () => {
          globalThis.lucide?.createIcons({ attrs: { width: 16, height: 16 } });
          resolve(globalThis.lucide);
        };
        s.onerror = () => resolve(null);
        document.head.append(s);
      });
    }
    return iconLoading;
  };
  globalThis.vizRefreshIcons = () => {
    if (globalThis.lucide) {
      globalThis.lucide.createIcons({ attrs: { width: 16, height: 16 } });
      return Promise.resolve(globalThis.lucide);
    }
    return loadIcons();
  };
  const scanIcons = () => {
    if (document.querySelector("[data-lucide]")) loadIcons();
  };
  /* @viz-feature:icons:end */

  // ---------------------------------------------------------------- tooltips
  const tooltipPlacement = new Set(["top", "right", "bottom", "left"]);
  let tooltipEl = null;
  let activeTip = null;
  let pinnedTip = null;
  const tipId = "viz-tooltip-" + Math.random().toString(36).slice(2);
  const getTip = () => {
    if (!tooltipEl) {
      tooltipEl = document.createElement("div");
      tooltipEl.className = "tooltip";
      tooltipEl.id = tipId;
      tooltipEl.setAttribute("role", "tooltip");
      document.body.append(tooltipEl);
    }
    return tooltipEl;
  };
  const setDescribed = (trigger, on) => {
    const ids = new Set((trigger.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean));
    if (on) ids.add(tipId);
    else ids.delete(tipId);
    if (ids.size) trigger.setAttribute("aria-describedby", [...ids].join(" "));
    else trigger.removeAttribute("aria-describedby");
  };
  const placeTip = trigger => {
    const tip = getTip();
    const content = (trigger.getAttribute("data-tooltip") || "").trim();
    if (!content) return;
    tip.textContent = content;
    tip.hidden = false;
    const r = trigger.getBoundingClientRect();
    const t = tip.getBoundingClientRect();
    let place = trigger.getAttribute("data-tooltip-placement") || "top";
    if (!tooltipPlacement.has(place)) place = "top";
    const gap = 6;
    let x, y;
    if (place === "top") { x = r.left + r.width / 2 - t.width / 2; y = r.top - t.height - gap; }
    else if (place === "bottom") { x = r.left + r.width / 2 - t.width / 2; y = r.bottom + gap; }
    else if (place === "left") { x = r.left - t.width - gap; y = r.top + r.height / 2 - t.height / 2; }
    else { x = r.right + gap; y = r.top + r.height / 2 - t.height / 2; }
    x = clamp(x, 8, window.innerWidth - t.width - 8);
    y = clamp(y, 8, window.innerHeight - t.height - 8);
    tip.style.left = x + "px";
    tip.style.top = y + "px";
  };
  const showTip = trigger => {
    if (!trigger?.isConnected || activeTip === trigger) return;
    hideTip();
    if (!(trigger.getAttribute("data-tooltip") || "").trim()) return;
    activeTip = trigger;
    setDescribed(trigger, true);
    placeTip(trigger);
  };
  const hideTip = () => {
    if (!activeTip) return;
    setDescribed(activeTip, false);
    activeTip = null;
    if (tooltipEl) tooltipEl.hidden = true;
  };
  const tipTrigger = target =>
    target instanceof Element ? target.closest("[data-tooltip]") : null;
  document.addEventListener("pointerover", e => {
    if (e.pointerType === "touch") return;
    const trigger = tipTrigger(e.target);
    if (trigger) showTip(trigger);
  });
  document.addEventListener("pointerout", e => {
    if (pinnedTip) return;
    const trigger = tipTrigger(e.target);
    if (trigger && !trigger.contains(e.relatedTarget)) hideTip();
  });
  document.addEventListener("focusin", e => {
    const trigger = tipTrigger(e.target);
    if (trigger) showTip(trigger);
  });
  document.addEventListener("focusout", () => { if (!pinnedTip) hideTip(); });
  document.addEventListener("click", e => {
    const trigger = tipTrigger(e.target);
    if(trigger && (!trigger.isConnected || trigger.matches(".wf-row,.fl-bar,.cal-event,.cal-month-event,polygon[aria-pressed]"))){
      pinnedTip=null;hideTip();return;
    }
    if (trigger) {
      if (pinnedTip === trigger) { pinnedTip = null; hideTip(); }
      else { pinnedTip = trigger; showTip(trigger); }
    } else if (pinnedTip) { pinnedTip = null; hideTip(); }
  });
  window.addEventListener("scroll", () => {pinnedTip=null;hideTip()}, true);
  window.addEventListener("resize", () => hideTip());
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && activeTip) { pinnedTip = null; hideTip(); }
  });

  // ---------------------------------------------------------------- tabs
  const tabDisabled = ":disabled,[aria-disabled='true']";
  const selectTab = tab => {
    const list = tab.closest("[role='tablist']");
    if (!list) return;
    const panelId = tab.getAttribute("aria-controls");
    for (const candidate of list.querySelectorAll("[role='tab']")) {
      const active = candidate === tab;
      candidate.classList.toggle("active", active);
      candidate.setAttribute("aria-selected", String(active));
      const id = candidate.getAttribute("aria-controls");
      const panel = id && document.getElementById(id);
      if (panel) {
        panel.hidden = id !== panelId;
        if (!panel.hidden && candidate.id) panel.setAttribute("aria-labelledby", candidate.id);
      }
    }
  };
  const tabFromEvent = e => {
    if (e.defaultPrevented) return;
    const tab = e.target instanceof Element ? e.target.closest(".nav[role='tablist'] [role='tab']") : null;
    if (!tab || tab.matches(tabDisabled)) return;
    if (e.type === "click") { selectTab(tab); return; }
    const tabs = [...tab.closest("[role='tablist']").querySelectorAll("[role='tab']")].filter(t => !t.matches(tabDisabled));
    const current = tabs.indexOf(tab);
    let next;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (current + 1) % tabs.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (current + tabs.length - 1) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    else return;
    e.preventDefault();
    tabs[next].focus();
    selectTab(tabs[next]);
  };
  document.addEventListener("click", tabFromEvent);
  document.addEventListener("keydown", tabFromEvent);
  const initTabs = () => {
    for (const list of document.querySelectorAll(".nav[role='tablist']")) {
      const selected = list.querySelector("[role='tab'][aria-selected='true']") ||
        list.querySelector("[role='tab'].active") || list.querySelector("[role='tab']");
      if (selected) selectTab(selected);
    }
  };

  // ---------------------------------------------------------------- carousel
  const chevron = (dir) =>
    `<svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="${dir < 0 ? "M10 3.5 5.5 8l4.5 4.5" : "M6 3.5 10.5 8 6 12.5"}" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  const variantSelector = ".viz-carousel,.viz-compare";
  let comparisonID = 0;
  const initComparison = (root, panels) => {
    const tabs = document.createElement("dash-tabs");
    const names = panels.map(p => p.dataset.variant.trim());
    if (names.some(v => !v) || new Set(names).size !== names.length)
      throw Error("viz-compare: give each data-variant a unique nonempty label");
    const label = root.getAttribute("aria-label") || (/^zh/.test(document.documentElement.lang) ? "方案" : "Variants");
    tabs.setAttribute("aria-label", label);
    tabs.items = names.map(value => ({value}));
    tabs.value = names.includes(root.dataset.activeVariant) ? root.dataset.activeVariant : names[0];
    root.prepend(tabs);
    const fresh = () => {
      let id;
      do { id = "viz-compare-" + (++comparisonID); } while (document.getElementById(id));
      return id;
    };
    panels.forEach((panel,i) => {
      const button = tabs.children[i];
      button.id = fresh();
      if (!panel.id) panel.id = fresh();
      button.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", button.id);
      panel.tabIndex = 0;
      panel.hidden = false;
    });
    const show = () => {
      root.dataset.activeVariant = tabs.value;
      panels.forEach((panel,i) => {
        // Keep the same grid track and live DOM, with just one focusable page.
        panel.inert = names[i] !== tabs.value;
        panel.setAttribute("aria-hidden", String(panel.inert));
      });
    };
    tabs.addEventListener("viz-view", show);
    show();
  };
  const initCarousel = root => {
    if (root.dataset.vizCarouselReady) return;
    if (root.matches(".viz-compare") && document.readyState === "loading") return;
    const panels = [...root.querySelectorAll(":scope > [data-variant]")];
    if (!panels.length) return;
    root.dataset.vizCarouselReady = "1";
    root.setAttribute("role", "group");
    if (root.matches(".viz-compare")) return initComparison(root, panels);
    const name = i => panels[i].dataset.variant || langText("方案 ","方案 ","Variant ") + (i + 1);
    panels.forEach((panel, i) => {
      panel.hidden = i !== 0;
      panel.setAttribute("role", "group");
      if (!panel.hasAttribute("aria-label")) panel.setAttribute("aria-label", name(i));
    });
    root.dataset.activeVariant = panels[0].dataset.variant || "";
    if (panels.length === 1) return;
    const controls = document.createElement("div");
    controls.className = "viz-carousel-controls";
    controls.innerHTML =
      `<button type="button" class="viz-carousel-prev" aria-label="${esc(root.dataset.previousLabel || langText("上一個方案","上一个方案","Previous variant"))}">${chevron(-1)}</button>` +
      `<span class="viz-carousel-count tabular-nums"></span>` +
      `<select class="viz-carousel-select" aria-label="${esc(root.getAttribute("aria-label") || langText("方案","方案","Variants"))}"></select>` +
      `<button type="button" class="viz-carousel-next" aria-label="${esc(root.dataset.nextLabel || langText("下一個方案","下一个方案","Next variant"))}">${chevron(1)}</button>`;
    const prev = controls.querySelector(".viz-carousel-prev");
    const next = controls.querySelector(".viz-carousel-next");
    const count = controls.querySelector(".viz-carousel-count");
    const select = controls.querySelector(".viz-carousel-select");
    panels.forEach((panel, i) => {
      const opt = document.createElement("option");
      opt.value = String(i);
      opt.textContent = name(i);
      select.append(opt);
    });
    const status = document.createElement("span");
    status.className = "sr-only";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    let active = 0;
    const show = index => {
      active = (index + panels.length) % panels.length;
      panels.forEach((panel, i) => { panel.hidden = i !== active; });
      root.dataset.activeVariant = panels[active].dataset.variant || "";
      count.textContent = `${active + 1} / ${panels.length}`;
      select.value = String(active);
      status.textContent = `${active + 1} / ${panels.length}: ${panels[active].dataset.variant || ""}`;
    };
    prev.addEventListener("click", () => show(active - 1));
    next.addEventListener("click", () => show(active + 1));
    select.addEventListener("change", () => show(Number(select.value)));
    root.append(controls, status);
    show(0);
  };

  /* @viz-feature:tweak:start */
  // Design controls are opt-in. A group takes its scope from the product element,
  // not its label (different variants often use identical labels).
  const tweakGroups = new Set();
  const tweakVariant = ".viz-carousel > [data-variant],.viz-compare > [data-variant]";
  const tweakScope = group => group.container.closest(tweakVariant);
  const tweakVisible = node => node.isConnected && !node.closest("[hidden],[inert],[aria-hidden=true]");
  const tweakName = g => g.container.getAttribute("aria-label") || g.container.id || langText("元件","组件","Component");
  const tweakNode = (tag, cls, text) => {
    const el = document.createElement(tag);
    el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  };
  const tweakButton = (cls, text, click) => {
    const button = tweakNode("button",cls,text);
    button.type = "button";
    button.onclick = click;
    return button;
  };
  const tweakChanged = b => !Object.is(b.object[b.property],b.initial);
  const tweakDirty = group => group.bindings.some(tweakChanged);
  let tweakUI, tweakPreview, tweakObserver;
  function tweakPath(panel) {
    const path = [];
    while (panel) {
      const root = panel.parentElement;
      path.unshift(panel.dataset.variant);
      if (root.getAttribute("aria-label")) path.unshift(root.getAttribute("aria-label"));
      panel = root.closest(tweakVariant);
    }
    return path.join(" › ");
  }
  // Update the whole model before callbacks read related properties.
  function applyTweaks(groups, saved) {
    for (const g of groups) {
      for (const b of g.bindings) b.object[b.property] = saved?.has(b) ? saved.get(b) : b.initial;
    }
    for (const g of groups) {
      try { g.onChange?.(); } catch (e) { console.error(e); }
    }
  }
  function restoreTweaks() {
    if (!tweakPreview) return;
    const { groups, saved } = tweakPreview;
    tweakPreview = null;
    applyTweaks(groups,saved);
  }
  // Opt-in, tab-local draft. Never persist a preview or apply an older design's settings.
  function tweakSession(note) {
    const key = "visualize:tweaks:" + location.pathname + location.search;
    let raw;
    try { raw = sessionStorage.getItem(key); } catch { return; }
    const label = langText("本分頁暫存","本标签页暂存","Keep in tab");
    const keep = tweakButton("viz-tweak-keep",label,() => {
      enable(!enabled);
      save();
    });
    keep.title = langText("在本分頁暫存調整與補充意見，再按清除","在本标签页暂存调整和补充意见，再按清除",
      "Keep changes and notes on reload in this tab. Press again to clear.");
    keep.setAttribute("aria-label",label);
    note.after(keep);
    let enabled;
    function enable(on) {
      enabled = on;
      keep.setAttribute("aria-pressed",String(on));
      keep.textContent = (on ? "✓ " : "") + label;
    }
    enable(false);
    const groups = () => [...tweakGroups].filter(g => g.container.isConnected);
    const schema = list => JSON.stringify([document.title,...list.map(g => [
      tweakPath(tweakScope(g)),tweakName(g),g.bindings.map(b =>
        [b.type,b.property,b.label,b.reference,b.initial,b.min,b.max,b.step,b.options])
    ])]);
    function save() {
      try {
        if (!enabled) { sessionStorage.removeItem(key); return; }
        const list = groups();
        const values = list.flatMap(g => g.bindings.map(b => b.object[b.property]));
        sessionStorage.setItem(key,JSON.stringify({schema:schema(list),values,note:note.value}));
      } catch {
        enable(false);
        keep.textContent = langText("暫存失敗","暂存失败","Save failed");
      }
    }
    function valid(b,v) {
      if (Object.is(v,b.initial)) return true;
      if (b.type === "toggle") return typeof v === "boolean";
      if (b.type === "color") return typeof v === "string" && /^#[0-9a-f]{6}$/i.test(v);
      if (b.type === "select") return b.options.some(o => (typeof o === "string" ? o : o.value) === v);
      const steps = (v - b.min) / b.step;
      return Number.isFinite(v) && v >= b.min && v <= b.max &&
        (b.step === "any" || Math.abs(steps - Math.round(steps)) < 1e-7);
    }
    function restore() {
      if (!note.isConnected) return;
      let draft;
      try { draft = JSON.parse(raw); } catch { return; }
      const list = groups(), bindings = list.flatMap(g => g.bindings);
      if (draft?.schema !== schema(list) || typeof draft.note !== "string" || !Array.isArray(draft.values) ||
          draft.values.length !== bindings.length || !bindings.every((b,i) => valid(b,draft.values[i]))) return;
      const saved = new Map(bindings.map((b,i) => [b,draft.values[i]]));
      applyTweaks(list.filter(g => g.bindings.some(b => !Object.is(b.initial,saved.get(b)))),saved);
      note.value = draft.note;
      enable(true);
      if (!tweakUI.panel.hidden) paintTweaks();
    }
    // A module may register several groups after the first control creates the panel.
    if (raw) {
      if (document.readyState === "complete") queueMicrotask(restore);
      else window.addEventListener("load",restore,{once:true});
    }
    return () => { if (enabled && !tweakPreview) save(); };
  }
  function tweakSummary(note) {
    const groups = [...tweakGroups].filter(g => g.container.isConnected);
    const variants = [...document.querySelectorAll(tweakVariant)].filter(tweakVisible);
    const lines = [langText("設計調整","设计调整","Design changes") + " · " + document.title];
    for (const panel of variants) {
      if (panel.querySelector(tweakVariant)) continue;
      lines.push(langText("目前方案","当前方案","Selected") + " · " + tweakPath(panel));
    }
    const value = (b, v) => {
      if (b.type === "toggle") return v ? langText("開","开","On") : langText("關","关","Off");
      if (b.type === "select") {
        const opt = b.options.find(o => typeof o === "object" && o.value === v);
        if (opt?.label && opt.label !== v) return opt.label + " (" + v + ")";
      }
      return String(v) + (b.unit || "");
    };
    for (const g of groups.filter(tweakDirty)) {
      const scope = tweakScope(g);
      const name = scope ? tweakPath(scope) : variants.length ? langText("共享設定","共享设置","Shared") : "";
      const component = tweakName(g);
      lines.push("",name && (component === name || component === scope?.dataset.variant) ? name :
        [name,component].filter(Boolean).join(" · "));
      for (const b of g.bindings.filter(tweakChanged)) {
        const ref = b.reference ? " (" + b.reference + ")" : "";
        lines.push("- " + b.label + ref + "  " + value(b,b.initial) + " → " + value(b,b.object[b.property]));
      }
    }
    if (note.trim()) lines.push("",langText("補充意見","补充意见","Notes"),note.trim());
    return lines.join("\n");
  }
  function reviewTweaks(note) {
    const dialog = draft(tweakSummary(note));
    // Only an explicitly connected host can offer an editor. Standalone files stay offline.
    const write = globalThis.visualizeState?.writeDraft;
    if (!write) return;
    const body = dialog.querySelector("textarea"), status = dialog.querySelector("[role=status]");
    const actions = dialog.querySelector("div");
    actions.lastElementChild.classList.remove("btn-primary");
    const controller = new AbortController();
    dialog.addEventListener("close",() => controller.abort(),{once:true});
    const use = tweakButton("btn btn-primary",langText("放入 Pi","放入 Pi","Use in Pi"),async () => {
      body.readOnly = use.disabled = true;
      status.textContent = langText("請在 Pi 確認…","请在 Pi 确认…","Confirm in Pi…");
      let code;
      try { code = await write(body.value,controller.signal); } catch { code = 0; }
      body.readOnly = use.disabled = false;
      status.textContent = code === 200 ? langText("已放入 Pi 輸入框，尚未傳送。","已放入 Pi 输入框，尚未发送。","Placed in Pi. Nothing sent.") :
        code === 409 ? langText("Pi 輸入框非空或正在確認。","Pi 输入框非空或正在确认。","Pi is busy or has a draft.") :
        code === 403 ? langText("已取消。","已取消。","Cancelled.") :
        code === 413 ? langText("草稿過長，請縮短或複製。","草稿过长，请缩短或复制。","Shorten the draft or copy it.") :
        langText("無法放入 Pi，請複製。","无法放入 Pi，请复制。","Pi unavailable. Copy the draft.");
    });
    status.textContent = langText("放入 Pi 後仍需手動傳送。","放入 Pi 后仍需手动发送。","Review in Pi before sending.");
    actions.append(use);
  }
  function refreshTweakConditions() {
    if (!tweakUI || tweakUI.panel.hidden || tweakPreview) return;
    for (const refresh of tweakUI.conditions) refresh();
  }
  function updateTweakStatus() {
    const { preview, fields, count, actions, resets } = tweakUI;
    const original = !!tweakPreview;
    const changes = [...tweakGroups].reduce((n,g) => n + (g.container.isConnected ?
      g.bindings.filter(b => original && tweakPreview.saved.has(b)
        ? !Object.is(tweakPreview.saved.get(b),b.initial) : tweakChanged(b)).length : 0),0);
    count.textContent = changes ? changes + langText(" 項調整"," 项调整",changes === 1 ? " change" : " changes") : "";
    count.hidden = !changes;
    preview.textContent = original ? langText("回到調整","返回调整","Back to edits") : langText("預覽原始","预览原始","Preview original");
    preview.setAttribute("aria-pressed",String(original));
    preview.setAttribute("aria-disabled",String(!original && ![...tweakGroups].some(g => tweakVisible(g.container) && tweakDirty(g))));
    fields.disabled = original;
    actions.disabled = original;
    for (const [button,groups] of resets) button.setAttribute("aria-disabled",String(!groups.some(tweakDirty)));
    refreshTweakConditions();
  }
  function toggleTweakPreview() {
    if (tweakPreview) restoreTweaks();
    else {
      const groups = [...tweakGroups].filter(g => tweakVisible(g.container));
      if (!groups.some(tweakDirty)) return;
      const saved = new Map();
      for (const g of groups) for (const b of g.bindings) saved.set(b,b.object[b.property]);
      tweakPreview = {groups,saved};
      applyTweaks(groups);
    }
    for (const sync of tweakUI.sync) sync();
    updateTweakStatus();
  }
  function tweakRow(group,b) {
    const row = tweakNode("div","viz-tweak viz-tweak-" + b.type);
    const caption = tweakNode("label","viz-tweak-label",b.label);
    const control = tweakNode("div","viz-tweak-control");
    const id = "viz-tweak-" + (++tweakUI.sequence);
    const hint = tweakNode("small","viz-tweak-error");
    hint.id = id + "-help";
    hint.setAttribute("role","status");
    caption.htmlFor = id;
    if (b.reference) {
      const ref = tweakNode("code","",b.reference);
      ref.title = b.reference;
      caption.append(ref);
    }
    row.append(caption,control);
    const input = tweakNode(b.type === "select" ? "select" : "input","");
    input.id = id;
    input.setAttribute("aria-label",b.label);
    let sync = () => { input.value = b.object[b.property]; };
    const change = value => {
      if (tweakPreview || input.disabled || Object.is(value,b.object[b.property])) return;
      b.object[b.property] = value;
      try { group.onChange?.(); } catch (e) { console.error(e); }
      sync();
      updateTweakStatus();
      tweakUI.save?.();
      if (tweakUI.active !== group) followTweakGroup(group);
    };
    if (b.type === "toggle") {
      input.type = "checkbox";
      input.setAttribute("role","switch");
      sync = () => { input.checked = b.object[b.property]; };
      input.onchange = () => change(input.checked);
      control.append(input);
    } else if (b.type === "select") {
      for (const opt of b.options) {
        const item = typeof opt === "string" ? {value:opt} : opt;
        input.append(new Option(item.label ?? item.value,item.value));
      }
      input.onchange = () => change(input.value);
      control.append(input);
    } else {
      const color = b.type === "color";
      const editor = tweakNode("input","viz-tweak-entry");
      editor.setAttribute("aria-label",b.label + (color ? " HEX" : langText("數值","数值"," value")));
      editor.setAttribute("aria-describedby",hint.id);
      const help = color ? "#RRGGBB" :
        b.min + " – " + b.max + (b.step === "any" ? "" : " · " + langText("步長 ","步长 ","Step ") + b.step);
      editor.title = help;
      const valid = () => color ? /^#?[0-9a-f]{6}$/i.test(editor.value.trim()) : editor.value !== "" && editor.validity.valid;
      let down, up;
      const clear = () => { hint.textContent = ""; editor.removeAttribute("aria-invalid"); };
      sync = () => {
        const value = b.object[b.property];
        input.value = value;
        if (document.activeElement !== editor) { editor.value = value; clear(); }
        if (down) {
          down.setAttribute("aria-disabled",String(+value <= +b.min));
          up.setAttribute("aria-disabled",String(+value + +b.step > +b.max + +b.step * 1e-8));
        }
      };
      if (color) {
        input.type = "color";
        input.oninput = () => change(input.value);
        editor.spellcheck = false;
        editor.maxLength = 7;
        editor.autocomplete = "off";
        control.append(input,editor);
      } else {
        const limits = {min:b.min,max:b.max,step:b.step};
        Object.assign(input,{type:"range",...limits});
        Object.assign(editor,{type:"number",inputMode:"decimal",...limits});
        const step = dir => tweakButton("viz-tweak-step",dir > 0 ? "+" : "−",e => {
          if (e.currentTarget.getAttribute("aria-disabled") === "true") return;
          if (dir > 0) input.stepUp(); else input.stepDown();
          change(input.valueAsNumber);
        });
        if (b.step !== "any") {
          down = step(-1); up = step(1);
          down.setAttribute("aria-label",langText("減少","减少","Decrease ") + b.label);
          up.setAttribute("aria-label",langText("增加","增加","Increase ") + b.label);
          control.append(down);
        }
        control.append(editor);
        if (b.unit) control.append(tweakNode("span","viz-tweak-unit",b.unit));
        if (up) control.append(up);
        input.oninput = () => change(input.valueAsNumber);
        row.append(input);
      }
      const commit = () => {
        if (!valid()) {
          hint.textContent = help;
          editor.setAttribute("aria-invalid","true");
          return false;
        }
        clear();
        const value = color ? "#" + editor.value.trim().replace(/^#/,"").toLowerCase() : editor.valueAsNumber;
        change(value);
        return true;
      };
      editor.oninput = () => { if (valid()) commit(); else clear(); };
      editor.onblur = () => { editor.value = b.object[b.property]; clear(); };
      editor.onkeydown = e => {
        if (e.key === "Enter") {
          e.preventDefault();
          if (commit()) editor.select();
        } else if (e.key === "Escape" && (editor.value !== String(b.object[b.property]) || !valid())) {
          e.preventDefault(); e.stopPropagation();
          editor.value = b.object[b.property]; clear(); editor.select();
        }
      };
      row.append(hint);
    }
    if (b.when) {
      const note = tweakNode("small","viz-tweak-condition",b.hint ||
        langText("目前無法調整","当前无法调整","Currently unavailable"));
      note.id = id + "-condition";
      row.append(note);
      const controls = [...row.querySelectorAll("input,button,select")].map(el => [el,el.getAttribute("aria-describedby")]);
      let enabled;
      tweakUI.conditions.push(() => {
        const available = !!b.when();
        if (enabled === available) return;
        enabled = note.hidden = available;
        for (const [el,help] of controls) {
          el.disabled = !available;
          if (!available || help) el.setAttribute("aria-describedby",available ? help : note.id);
          else el.removeAttribute("aria-describedby");
        }
      });
    }
    tweakUI.sync.push(sync);
    sync();
    return row;
  }
  function followTweakGroup(group) {
    tweakUI.active = group;
    requestAnimationFrame(frameTweakTarget);
  }
  // Frame the artwork in the space left above or beside the controls.
  function frameTweakTarget() {
    const panel = tweakUI?.panel;
    if (!panel || panel.hidden) return;
    const groups = [...tweakGroups].filter(g => g.bindings.length && tweakVisible(g.container));
    const group = groups.includes(tweakUI.active) ? tweakUI.active : groups.find(tweakScope) || groups[0];
    const root = group?.container || [...document.querySelectorAll(tweakVariant)].find(tweakVisible);
    if (!root) return;
    const limit = innerHeight - (parseFloat(getComputedStyle(document.documentElement).scrollPaddingBottom) || 0);
    const variants = root.closest(variantSelector);
    const visible = node => tweakVisible(node) && node.getBoundingClientRect().height;
    const first = selector => [...root.querySelectorAll(selector)].find(visible);
    const target = (root.matches("[data-tweak-target]") ? root : first("[data-tweak-target]")) ||
      (variants && variants.getBoundingClientRect().height <= limit ? variants : null) ||
      first(".vf-plot, .vf-line-plot, .viz-widget-surface, canvas") || root;
    const rect = target.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > limit)
      target.scrollIntoView({block:rect.height > limit ? "start" : "center",inline:"nearest",behavior:"instant"});
  }
  function paintTweaks() {
    const { fields, sync, resets, conditions } = tweakUI;
    fields.replaceChildren();
    sync.length = resets.length = conditions.length = 0;
    tweakUI.active = null;
    const sections = new Map();
    const variants = !!document.querySelector(tweakVariant);
    for (const g of tweakGroups) {
      if (!g.bindings.length || !g.container.isConnected) continue;
      const scope = tweakScope(g);
      if (!tweakVisible(g.container)) continue;
      if (!sections.has(scope)) sections.set(scope,[]);
      sections.get(scope).push(g);
    }
    if (!sections.size) fields.append(tweakNode("p","viz-tweaks-empty",
      langText("此方案沒有可調選項","此方案没有可调选项","No controls for this design")));
    for (const [scope,groups] of [...sections].sort(([a],[b]) => Number(!a)-Number(!b))) {
      const title = scope ? tweakPath(scope) : variants ? langText("共享設定","共享设置","Shared settings")
        : groups.length === 1 ? tweakName(groups[0]) : langText("設定","设置","Settings");
      const head = tweakNode("div","viz-tweaks-scope");
      const reset = tweakButton("viz-tweak-reset",langText("重設","重置","Reset"),() => {
        if (tweakPreview || !groups.some(tweakDirty)) return;
        applyTweaks(groups);
        for (const fn of sync) fn();
        updateTweakStatus();
        tweakUI.save?.();
      });
      reset.setAttribute("aria-label",reset.textContent + " " + title);
      reset.title = reset.getAttribute("aria-label");
      resets.push([reset,groups]);
      head.append(tweakNode("strong","",title),reset);
      fields.append(head);
      for (const g of groups) {
        const section = tweakNode("div","viz-tweaks-group");
        const name = tweakName(g);
        section.setAttribute("role","group");
        section.setAttribute("aria-label",name);
        section.ariaControlsElements = [g.container];
        section.addEventListener("focusin",() => followTweakGroup(g));
        if (name !== title && name !== scope?.dataset.variant && (groups.length > 1 || !g.container.matches(variantSelector)))
          section.append(tweakNode("h4","",name));
        for (const b of g.bindings) section.append(tweakRow(g,b));
        fields.append(section);
      }
    }
    fields.parentElement.scrollTop = 0;
    tweakUI.panel.scrollTop = 0;
    updateTweakStatus();
    requestAnimationFrame(frameTweakTarget);
  }
  function setTweaksOpen(open) {
    const { panel, toggle } = tweakUI;
    restoreTweaks();
    panel.hidden = !open;
    document.documentElement.toggleAttribute("data-viz-design",open);
    toggle.setAttribute("aria-expanded",String(open));
    if (open) {
      paintTweaks();
      panel.focus({preventScroll:true});
      const { signal } = tweakUI.listeners = new AbortController();
      window.addEventListener("resize",frameTweakTarget,{signal});
      // Read conditions after the page's own click, form and reset handlers.
      let pending = false;
      const changed = e => {
        if (pending || !tweakUI.conditions.length || panel.contains(e.target)) return;
        pending = true;
        requestAnimationFrame(() => {
          pending = false;
          if (!signal.aborted) refreshTweakConditions();
        });
      };
      for (const type of ["click","input","change","reset"])
        document.addEventListener(type,changed,{capture:true,signal});
    } else {
      tweakUI.listeners?.abort();
      toggle.focus();
    }
  }
  function makeTweakPanel() {
    const panel = tweakNode("div","viz-tweaks-root viz-tweaks-panel");
    panel.id = "viz-tweaks-panel";
    panel.hidden = true;
    panel.tabIndex = -1;
    panel.setAttribute("role","region");
    const title = langText("設計控件","设计控件","Design controls");
    panel.setAttribute("aria-label",title);
    const toggle = toolButton("viz-tweaks-toggle",() => setTweaksOpen(panel.hidden));
    toggle.innerHTML = toolIcon('<path d="M2.5 5H6m5 0h10.5M2.5 12H13m5 0h3.5M2.5 19H6m5 0h10.5"/><circle cx="8.5" cy="5" r="2.5"/><circle cx="15.5" cy="12" r="2.5"/><circle cx="8.5" cy="19" r="2.5"/>');
    toolLabel(toggle,langText("調整設計","调整设计","Adjust design"));
    toggle.setAttribute("aria-expanded","false");
    toggle.setAttribute("aria-controls",panel.id);
    const header = tweakNode("div","viz-tweaks-header");
    const preview = tweakButton("viz-tweak-preview","",toggleTweakPreview);
    const close = tweakButton("viz-tweak-close","×",() => setTweaksOpen(false));
    close.setAttribute("aria-label",langText("關閉設計控件","关闭设计控件","Close design controls"));
    header.append(tweakNode("strong","",title),preview,close);
    const scroll = tweakNode("div","viz-tweaks-scroll");
    const fields = tweakNode("fieldset","viz-tweaks-fields");
    scroll.append(fields);
    const actions = tweakNode("fieldset","viz-tweaks-actions");
    const note = tweakNode("textarea","viz-tweaks-note");
    note.rows = 2;
    note.placeholder = langText("補充修改意見…","补充修改意见…","Describe further changes…");
    note.setAttribute("aria-label",note.placeholder);
    const count = tweakNode("span","viz-tweaks-count");
    count.setAttribute("role","status");
    const feedback = tweakButton("viz-tweak-feedback",langText("帶回對話","带回对话","Continue in chat"),() => {
      reviewTweaks(note.value);
    });
    actions.append(note,count,feedback);
    const save = tweakSession(note);
    if (save) note.addEventListener("input",save);
    panel.append(header,scroll,actions);
    document.body.append(panel);
    document.addEventListener("keydown",tweakEscape);
    window.addEventListener("pagehide",endTweakPreview);
    return {panel,toggle,preview,count,fields,actions,save,resets:[],sync:[],conditions:[],sequence:0};
  }
  function endTweakPreview() {
    if (tweakPreview) toggleTweakPreview();
  }
  function tweakEscape(e) {
    if (e.key !== "Escape" || e.defaultPrevented || tweakUI.panel.hidden ||
        document.querySelector("dialog[open],.viz-annot-overlay")) return;
    e.preventDefault();
    if (tweakPreview) toggleTweakPreview();
    else setTweaksOpen(false);
  }
  // Watch only changes to a variant or an ancestor of a bound component.
  // An onChange that redraws children must not rebuild the focused input.
  function watchTweaks() {
    if (tweakObserver) return;
    tweakObserver = new MutationObserver(records => {
      const owns = el => el.nodeType === 1 && [...tweakGroups].some(g => el.contains(g.container));
      for (const record of records) {
        if (record.type === "attributes" ? (owns(record.target) ||
            (record.attributeName === "data-active-variant" && record.target.matches(variantSelector))) :
            [...record.removedNodes,...record.addedNodes].some(owns)) {
          renderTweaks(); break;
        }
      }
    });
    tweakObserver.observe(document.body,{childList:true,subtree:true,attributes:true,
      attributeFilter:["hidden","inert","aria-hidden","data-active-variant"]});
  }
  function renderTweaks() {
    if (document.readyState === "loading") return;
    restoreTweaks();
    if (!tweakGroups.size) {
      tweakObserver?.disconnect();
      tweakObserver = null;
      if (tweakUI) {
        document.removeEventListener("keydown",tweakEscape);
        tweakUI.listeners?.abort();
        window.removeEventListener("pagehide",endTweakPreview);
        document.documentElement.removeAttribute("data-viz-design");
        tweakUI.panel.remove(); tweakUI.toggle.remove();
        tweakUI = null;
      }
      return;
    }
    watchTweaks();
    const ready = [...tweakGroups].some(g => g.bindings.length && g.container.isConnected);
    if (ready && !tweakUI) tweakUI = makeTweakPanel();
    if (tweakUI) {
      const bar = document.querySelector("[data-viz-theme-bar]") || document.body;
      if (tweakUI.toggle.parentElement !== bar) bar.prepend(tweakUI.toggle);
      tweakUI.toggle.hidden = !ready;
      if (!tweakUI.panel.hidden) {
        if (ready) paintTweaks();
        else setTweaksOpen(false);
      }
    }
  }
  class Tweak {
    constructor({container,onChange} = {}) {
      if (!(container instanceof Element)) throw TypeError("Tweak requires a container element");
      this.container = container;
      this.onChange = onChange;
      this.bindings = [];
      this.supported = true;
      this.disposed = false;
    }
    _add(type,object,property,options) {
      if (this.disposed) throw Error("Tweak has been disposed");
      if (this.bindings.length >= 12) throw RangeError("Tweak supports at most 12 controls per component");
      if (options.reference && !/^[\p{L}\p{N}_./:@$#-]+$/u.test(options.reference))
        throw TypeError("Tweak reference must be a token or property name");
      const {label = property, reference, when, hint} = options;
      if (when != null && typeof when !== "function") throw TypeError("Tweak when must be a function");
      const binding = {type,object,property,label,reference,when,hint,initial:object[property]};
      if (type === "range") {
        const {min=0,max=100,step=1,unit=""} = options;
        Object.assign(binding,{min,max,step,unit});
      }
      if (type === "select") {
        binding.options = options.options ?? [];
        if (binding.options.length > 12) throw RangeError("Tweak supports at most 12 options per select");
      }
      this.bindings.push(binding);
      tweakGroups.add(this);
      renderTweaks();
      return this;
    }
    addSlider(object,property,options={}) { return this._add("range",object,property,options); }
    addColorPicker(object,property,options={}) { return this._add("color",object,property,options); }
    addToggle(object,property,options={}) { return this._add("toggle",object,property,options); }
    addSelect(object,property,options={}) { return this._add("select",object,property,options); }
    refresh() {
      if (!this.disposed) refreshTweakConditions();
      return this;
    }
    dispose() {
      restoreTweaks();
      this.disposed = true;
      tweakGroups.delete(this);
      renderTweaks();
    }
  }
  globalThis.Tweak = Tweak;
  /* @viz-feature:tweak:end */

  /* @viz-feature:dash:start */
  // ---------------------------------------------------------------- dash-date-range
  const DAY = 86400000;
  const parseISO = s => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
    return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : null;
  };
  const isoOf = t => new Date(t).toISOString().slice(0, 10);
  const addDays = (s, n) => isoOf(parseISO(s) + n * DAY);
  const rangeDays = (start, end) => Math.max(1, Math.round((parseISO(end) - parseISO(start)) / DAY) + 1);
  class DashDateRange extends HTMLElement {
    connectedCallback() {
      if (!this._wired) {
        this._wired = true;
        this.addEventListener("click", e => {
          const btn = e.target.closest("button");
          if (!btn || !this._bounds) return;
          if (btn.hasAttribute("data-preset")) this._commit(this._range(btn.dataset.preset));
          if (btn.hasAttribute("data-apply")) this._read(true);
        });
        this.addEventListener("input", e => {
          if (e.target.matches("input")) this._read(this.hasAttribute("live"));
        });
        this.addEventListener("change", e => {
          if (!e.target.matches("input")) return;
          e.stopImmediatePropagation();
          this._read(this.hasAttribute("live"));
        });
        this.addEventListener("keydown", e => {
          if (!e.target.matches("input")) return;
          if (e.key === "Enter") { e.preventDefault(); this._read(true); }
          if (e.key === "Escape" && this.hasAttribute("data-pending")) {
            e.preventDefault(); e.stopPropagation(); this._sync();
          }
        });
      }
      this._render();
    }
    get bounds() { return this._bounds || null; }
    set bounds(v) {
      this._bounds = v && parseISO(v.start) != null && parseISO(v.end) != null && v.start <= v.end
        ? { start: v.start, end: v.end } : null;
      if (!this._bounds || !this._value || this._value.start < v.start || this._value.end > v.end) this._value = null;
      if (this.isConnected) this._render();
    }
    get value() { return this._value ?? this._defaultRange(); }
    set value(v) {
      this._value = v && parseISO(v.start) != null && parseISO(v.end) != null ? { start: v.start, end: v.end } : null;
      if (this.isConnected) this._sync();
    }
    _range(days) {
      const {start,end} = this._bounds;
      const from = days === "all" ? start : addDays(end, 1 - Number(days));
      return {start: from < start ? start : from, end};
    }
    _defaultRange() {
      if (!this._bounds) return null;
      const raw = (this.getAttribute("default-range") || "14d").trim().toLowerCase();
      if (raw === "all" || raw === "max") return this._range("all");
      const m = /^(\d+)\s*d$/.exec(raw);
      return this._range(m ? Math.max(1, Number(m[1])) : 14);
    }
    _commit(next) {
      const current = this.value;
      this._value = next;
      this._sync();
      if (current?.start === next.start && current?.end === next.end) return;
      this.dispatchEvent(new CustomEvent("change", { detail: { value: next }, bubbles: true }));
    }
    _read(commit) {
      const start = this._start.value, end = this._end.value;
      let error = "";
      if (!start || !end) error = langText("請填完整日期","请填完整日期","Complete both dates");
      else if (start > end) error = langText("結束日早於開始日","结束日早于开始日","End precedes start");
      else if (start < this._bounds.start || end > this._bounds.end)
        error = langText("日期超出範圍","日期超出范围","Date outside range");
      if (commit && !error) {
        this._commit({start,end});
        return;
      }
      const active = this.value;
      const pending = !!error || start !== active.start || end !== active.end;
      this.toggleAttribute("data-pending", pending);
      for (const field of [this._start,this._end]) {
        field.setAttribute("aria-invalid", String(!!error && (!field.validity.valid || !field.value || start > end)));
      }
      this._status.textContent = pending
        ? (error || langText("尚未套用","尚未应用","Not applied")) +
          langText("，仍顯示 ","，仍显示 ",". Still showing ") + active.start + " – " + active.end : "";
    }
    _sync() {
      if (!this._bounds || !this._start) return;
      const {start,end} = this.value;
      this._start.value = start;
      this._end.value = end;
      this._start.removeAttribute("aria-invalid");
      this._end.removeAttribute("aria-invalid");
      this.removeAttribute("data-pending");
      this._status.textContent = "";
      const full = start === this._bounds.start && end === this._bounds.end;
      for (const btn of this.querySelectorAll("[data-preset]")) {
        const p = btn.dataset.preset;
        const active = p === "all" ? full : !full && rangeDays(start,end) === Number(p) && end === this._bounds.end;
        btn.setAttribute("aria-pressed", String(active));
        btn.classList.toggle("btn-primary", active);
      }
      this.dispatchEvent(new Event("range-sync"));
    }
    _render() {
      if (!this._bounds) { this.replaceChildren(); return; }
      this.innerHTML =
        `<div class="range-presets" role="group" aria-label="${langText("日期範圍","日期范围","Date range")}">` +
        ["7","14","30","all"].map(p => {
          const label = p === "all" ? langText("全部","全部","All") : p + langText(" 天"," 天"," days");
          return `<button type="button" class="btn btn-sm" data-preset="${p}">${label}</button>`;
        }).join("") + "</div>" +
        `<label>${langText("開始","开始","Start")}<input class="form-control" type="date" data-start></label>` +
        `<label>${langText("結束","结束","End")}<input class="form-control" type="date" data-end></label>` +
        (this.hasAttribute("live") ? "" : `<button type="button" class="btn btn-sm" data-apply>${langText("套用","应用","Apply")}</button>`) +
        '<span class="range-status" role="status"></span>';
      this._start = this.querySelector("[data-start]");
      this._end = this.querySelector("[data-end]");
      this._status = this.querySelector(".range-status");
      for (const field of [this._start,this._end]) {
        field.min = this._bounds.start;
        field.max = this._bounds.end;
      }
      this._sync();
    }
  }

  // ---------------------------------------------------------------- dash-filters
  class DashFilters extends HTMLElement {
    connectedCallback() {
      if (this._wired) return;
      this._wired = true;
      if (this._value === undefined) this._value = {};
      this.addEventListener("change", e => {
        const select = e.target.closest?.("select[data-filter]");
        if (!select) return;
        const id = select.dataset.filter;
        const next = { ...this._value };
        if (select.value === "") delete next[id];
        else next[id] = select.value;
        this._value = next;
        this._labelSelection(select);
        e.stopImmediatePropagation();
        this.dispatchEvent(new CustomEvent("change", { detail: { value: next }, bubbles: true }));
      });
      this._render();
    }
    get items() { return this._items || []; }
    set items(v) { this._items = Array.isArray(v) ? v : []; this._render(); }
    get value() { return this._value || {}; }
    set value(v) { this._value = v && typeof v === "object" ? { ...v } : {}; this._render(); }
    _labelSelection(select) {
      const label = select.parentElement;
      if (select.value) label.dataset.choice = select.selectedOptions[0].text;
      else delete label.dataset.choice;
    }
    _render() {
      if (!this.isConnected) return;
      this.replaceChildren();
      for (const item of this.items) {
        const label = document.createElement("label");
        label.textContent = item.label || item.id;
        const select = document.createElement("select");
        select.className = "form-select";
        select.dataset.filter = item.id;
        const all = document.createElement("option");
        all.value = "";
        all.textContent = langText("全部","全部","All");
        select.append(all);
        for (const opt of item.options || []) {
          const o = document.createElement("option");
          const value = typeof opt === "object" ? opt.value : opt;
          o.value = value;
          o.textContent = typeof opt === "object" ? (opt.label ?? value) : opt;
          select.append(o);
        }
        select.value = this._value?.[item.id] ?? "";
        label.append(select);
        this._labelSelection(select);
        this.append(label);
      }
    }
  }
  if (!customElements.get("dash-date-range")) customElements.define("dash-date-range", DashDateRange);
  if (!customElements.get("dash-filters")) customElements.define("dash-filters", DashFilters);

  // The pinned summary opens the same controls in place, without duplicating their state.
  let filterBarID = 0;
  class DashFilterBar extends HTMLElement {
    connectedCallback() {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", () => { if (this.isConnected) this._connect(); }, {once:true});
      } else this._connect();
    }
    disconnectedCallback() { this._observer?.disconnect(); this._events?.abort(); }
    _connect() {
      const panel = this.querySelector(":scope > .viz-controls");
      if (!panel || this._events && !this._events.signal.aborted) return;
      this._events = new AbortController();
      const {signal} = this._events;
      const dates = panel.querySelector("dash-date-range");
      const filters = panel.querySelector("dash-filters");
      if (!dates && !filters) return;
      panel.id ||= "dash-filter-controls-" + (++filterBarID);
      const summary = document.createElement("button"), reset = document.createElement("button");
      summary.type = reset.type = "button";
      summary.className = "dash-filter-summary";
      summary.setAttribute("aria-controls", panel.id);
      summary.setAttribute("aria-expanded", "false");
      summary.hidden = true;
      const values = document.createElement("span"), action = document.createElement("strong");
      summary.append(values, action);
      reset.className = "btn btn-sm dash-filter-reset";
      reset.textContent = langText("重設","重置","Reset");
      reset.setAttribute("aria-label", langText("重設所有篩選","重置所有筛选","Reset all filters"));
      this.prepend(summary);
      panel.append(reset);
      const refresh = () => {
        const current = dates?.value, initial = dates?._defaultRange();
        const labels = [...panel.querySelectorAll("[data-choice]")].map(el => el.dataset.choice);
        const changed = labels.length || dates?.hasAttribute("data-pending") ||
          current?.start !== initial?.start || current?.end !== initial?.end;
        reset.setAttribute("aria-disabled", String(!changed));
        if (current) {
          const {start,end} = current;
          labels.unshift(start === end ? start : start + " – " + (start.slice(0,4) === end.slice(0,4) ? end.slice(5) : end));
        }
        values.textContent = labels.join(" · ") || langText("全部資料","全部数据","All records");
        summary.title = values.textContent;
      };
      const expand = open => {
        if (open) this.style.setProperty("--filter-height", this.offsetHeight + "px");
        this.toggleAttribute("data-open", open);
        summary.setAttribute("aria-expanded", String(open));
        action.textContent = open ? langText("收起","收起","Close") : langText("篩選","筛选","Filters");
        panel.inert = !summary.hidden && !open;
      };
      reset.onclick = () => {
        if (reset.getAttribute("aria-disabled") === "true") return;
        if (dates) dates.value = null;
        if (filters) filters.value = {};
        this.dispatchEvent(new CustomEvent("change", {bubbles:true}));
      };
      summary.onclick = () => expand(!this.hasAttribute("data-open"));
      dates?.addEventListener("range-sync", refresh, {signal});
      this.addEventListener("change", refresh, {signal});
      this.addEventListener("input", refresh, {signal});
      this.addEventListener("keydown", e => {
        if (e.key === "Escape" && this.hasAttribute("data-open")) {
          e.preventDefault(); expand(false); summary.focus({preventScroll:true});
        }
      }, {signal});
      const outside = e => { if (this.hasAttribute("data-open") && !this.contains(e.target)) expand(false); };
      document.addEventListener("pointerdown", outside, {signal});
      document.addEventListener("focusin", outside, {signal});
      this._observer = new IntersectionObserver(([entry]) => {
        // Hidden tabs and PNG capture can temporarily remove the whole bar from layout.
        if (!entry.boundingClientRect.height || document.documentElement.hasAttribute("data-viz-snapshot")) return;
        const dock = !entry.isIntersecting && entry.boundingClientRect.bottom <= 0;
        if (dock === !summary.hidden) return;
        const focused = this.contains(document.activeElement);
        summary.hidden = !dock;
        expand(false);
        if (focused && dock) summary.focus({preventScroll:true});
      });
      this._observer.observe(this);
      signal.addEventListener("abort", () => { expand(false); panel.inert = false; summary.remove(); reset.remove(); });
      expand(false);
      refresh();
    }
  }
  if (!customElements.get("dash-filter-bar")) customElements.define("dash-filter-bar", DashFilterBar);

  /* @viz-feature:dash:end */

  // ---------------------------------------------------------------- dash-tabs
  class DashTabs extends HTMLElement {
    connectedCallback() {
      if (this._wired) return;
      this._wired = true;
      this.addEventListener("click", e => {
        const btn = e.target.closest?.("button[role='tab']");
        if (!btn || btn.disabled) return;
        this._select(btn.dataset.value, true);
      });
      this.addEventListener("keydown", e => {
        const btn = e.target.closest?.("button[role='tab']");
        if (!btn) return;
        const buttons = [...this.querySelectorAll("button[role='tab']:not(:disabled)")];
        const i = buttons.indexOf(btn);
        let next;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % buttons.length;
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i + buttons.length - 1) % buttons.length;
        else if (e.key === "Home") next = 0;
        else if (e.key === "End") next = buttons.length - 1;
        else return;
        e.preventDefault();
        buttons[next].focus();
        this._select(buttons[next].dataset.value, true);
      });
      this._render();
    }
    get items() { return this._items || []; }
    set items(v) { this._items = Array.isArray(v) ? v : []; this._render(); }
    get value() { return this._value; }
    set value(v) {
      if (this.isConnected && this.children.length && this.items.some(x => String(x.value) === String(v))) this._select(v, false);
      else { this._value = v; this._render(); }
    }
    _select(value, emit) {
      const item = this.items.find(entry => String(entry.value) === String(value));
      if (!item || this._value === item.value) return;
      this._value = item.value;
      // Updating in place preserves keyboard focus and panel associations.
      for (const btn of this.querySelectorAll(":scope > button[role='tab']")) {
        const selected = btn.dataset.value === String(item.value);
        btn.classList.toggle("active", selected);
        btn.setAttribute("aria-selected", String(selected));
        btn.tabIndex = selected ? 0 : -1;
      }
      this.dispatchEvent(new Event("viz-view"));
      if (emit) this.dispatchEvent(new CustomEvent("change", { detail: { value: item.value }, bubbles: true }));
    }
    _render() {
      if (!this.isConnected) return;
      this.setAttribute("role", "tablist");
      if (!this.hasAttribute("aria-label")) this.setAttribute("aria-label", "Views");
      const items = this.items;
      if (!items.length) return;
      if (!items.some(item => item.value === this._value)) this._value = items[0].value;
      this.innerHTML = items.map(item =>
        `<button type="button" role="tab" data-value="${esc(item.value)}" aria-selected="${item.value === this._value}"${item.value === this._value ? ' class="active"' : ""} tabindex="${item.value === this._value ? 0 : -1}">${esc(item.label ?? item.value)}</button>`
      ).join("");
    }
  }

  if (!customElements.get("dash-tabs")) customElements.define("dash-tabs", DashTabs);

  /* @viz-feature:dash:start */
  // ---------------------------------------------------------------- dash-layout/block/metric/table
  class DashBlock extends HTMLElement {
    static get observedAttributes() { return ["heading", "span"]; }
    connectedCallback() { this._sync(); }
    attributeChangedCallback() { if (this.isConnected) this._sync(); }
    _sync() {
      const span = Number(this.getAttribute("span") || 12);
      this.style.setProperty("--dash-span", String(Number.isFinite(span) && span > 0 ? span : 12));
      const heading = this.getAttribute("heading");
      let header = this.querySelector(":scope > .dash-block-header");
      if (heading) {
        if (!header) {
          header = document.createElement("div");
          header.className = "dash-block-header";
          const h = document.createElement("h2");
          header.append(h);
          this.prepend(header);
        }
        const h = header.querySelector("h2");
        if (h && h.textContent !== heading) h.textContent = heading;
      } else if (header) {
        header.remove();
      }
    }
  }
  class DashMetric extends HTMLElement {
    get config() { return this._config || {}; }
    set config(v) {
      this._config = v && typeof v === "object" ? v : {};
      this._render();
    }
    connectedCallback() { this._render(); }
    _render() {
      if (!this.isConnected) return;
      const c = this.config;
      const { value, unit, label, delta, deltaLabel, betterWhen = "up", trendValues, trendLabel, decimals } = c;
      this.replaceChildren();
      if (label) {
        const l = document.createElement("div");
        l.className = "dash-metric-label";
        l.textContent = label;
        this.append(l);
      }
      const row = document.createElement("div");
      row.className = "dash-metric-row";
      const v = document.createElement("span");
      v.className = "dash-metric-value tabular-nums";
      v.textContent = typeof value === "number"
        ? new Intl.NumberFormat(undefined, { maximumFractionDigits: Number.isFinite(decimals) ? decimals : (c.maxDecimals ?? 2) }).format(value)
        : String(value ?? "—");
      row.append(v);
      if (unit) {
        const u = document.createElement("span");
        u.className = "dash-metric-unit";
        u.textContent = unit;
        row.append(u);
      }
      this.append(row);
      if (delta != null && delta !== "") {
        const meta = document.createElement("div");
        meta.className = "dash-metric-meta";
        const isNum = typeof delta === "number" && Number.isFinite(delta);
        const sign = isNum ? Math.sign(delta) : 0;
        const tone = isNum && sign !== 0 && betterWhen !== "none"
          ? ((sign > 0) === (betterWhen === "up") ? "is-good" : "is-bad")
          : "is-neutral";
        const chip = document.createElement("span");
        chip.className = `dash-metric-delta ${tone}`;
        const text = isNum
          ? `${sign > 0 ? "+" : ""}${c.deltaFormat === "number" ? delta.toFixed(1) : (delta * 100).toFixed(1) + "%"}`
          : String(delta);
        chip.textContent = text;
        meta.append(chip);
        if (deltaLabel) {
          const dl = document.createElement("span");
          dl.className = "dash-metric-foot";
          dl.textContent = deltaLabel;
          meta.append(dl);
        }
        this.append(meta);
      }
      const valid = Array.isArray(trendValues) ? trendValues.map(v => v == null ? NaN : Number(v)) : [];
      const values = valid.filter(Number.isFinite);
      if (values.length > 1) {
        const min = Math.min(...values);
        const max = Math.max(...values);
        const span = max - min || 1;
        const W = 160, H = 32;
        const pt = (x, i) => `${(i / Math.max(1, valid.length - 1) * W).toFixed(1)} ${(H - 3 - ((x - min) / span) * (H - 6)).toFixed(1)}`;
        let d = "", base = null;
        valid.forEach((x, i) => {
          if (!Number.isFinite(x)) { base = null; return; }
          d += `${base === null ? "M" : "L"}${pt(x, i)} `;
          if (base === null) base = i;
        });
        const lastIdx = valid.findLastIndex(Number.isFinite);
        const lastX = Number.isFinite(valid[lastIdx]) ? pt(valid[lastIdx], lastIdx).split(" ") : null;
        const svg = `<svg class="dash-metric-spark" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(trendLabel || label || "趋势")}" preserveAspectRatio="none"><path d="${d.trim()}" fill="none" stroke="var(--viz-series-1)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>${lastX ? `<circle cx="${lastX[0]}" cy="${lastX[1]}" r="1.8" fill="var(--viz-series-1)"/>` : ""}</svg>`;
        this.insertAdjacentHTML("beforeend", svg);
      }
      if (trendLabel && !deltaLabel) {
        const foot = document.createElement("div");
        foot.className = "dash-metric-foot";
        foot.textContent = trendLabel;
        this.append(foot);
      }
    }
  }
  class DashTable extends HTMLElement {
    get config() { return this._config || {}; }
    set config(v) {
      this._config = v && typeof v === "object" ? v : {};
      if (this._config.pageSize !== 0) this._page = 0;
      this._render();
    }
    connectedCallback() {
      if (this.hasAttribute("wrap")) {
        this._observer = new ResizeObserver(() => {
          if (this.clientWidth !== this._width) this._fit();
        });
        this._observer.observe(this);
      }
      if (!this._wired) {
        this._wired = true;
        this.addEventListener("click", e => {
          const btn = e.target.closest?.("[data-table-page]");
          if (!btn || btn.disabled) return;
          const total = this._pageCount || 1;
          this._page = clamp((this._page || 0) + Number(btn.dataset.tablePage), 0, total - 1);
          this._render();
          const next = this.querySelector(`[data-table-page="${btn.dataset.tablePage}"]:enabled`) ||
            this.querySelector("[data-table-page]:enabled");
          // A long page otherwise opens at its last record on narrow screens.
          const first = this.querySelector("tbody tr");
          const top = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
          if (first && first.getBoundingClientRect().top < top) this.scrollIntoView({block:"start"});
          const offscreen = next && next.getBoundingClientRect().bottom > innerHeight;
          (offscreen ? this.querySelector("tbody tr[tabindex]") || this.querySelector("th button") : next)?.focus({preventScroll:true});
        });
      }
      this._render();
    }
    disconnectedCallback() { this._observer?.disconnect(); }
    _fit() {
      const table = this.querySelector("table");
      this._width = this.clientWidth;
      if (!table || !this._width) return;
      table.classList.remove("dash-table-wrap");
      if (table.offsetWidth > this._width + 1) table.classList.add("dash-table-wrap");
    }
    _toggleDetail(r, row) {
      const previous = this.querySelector("tr[aria-expanded=true]");
      previous?.setAttribute("aria-expanded", "false");
      previous?.removeAttribute("aria-selected");
      this.querySelector(".dash-table-detail")?.remove();
      r.focus({preventScroll:true});
      if (previous === r) return false;
      const detail = document.createElement("tr");
      detail.className = "dash-table-detail";
      const cell = detail.insertCell();
      cell.colSpan = r.cells.length;
      cell.setAttribute("aria-live","polite");
      r.after(detail);
      cell.append(this.config.rowDetail(row));
      r.setAttribute("aria-expanded", "true");
      r.setAttribute("aria-selected", "true");
      detail.scrollIntoView({block:"nearest",inline:"nearest"});
      return true;
    }
    _render() {
      if (!this.isConnected) return;
      const { columns = [], rows = [], rowKey, rowDetail, pageSize: rawPageSize = 10, emptyText = "—" } = this.config;
      if (rowDetail) this._selectedKey = null;
      const pageSize = Number(rawPageSize) > 0 ? Number(rawPageSize) : 0;
      this._sort = this._sort || { field: null, dir: 1 };
      const sorted = [...rows];
      if (this._sort.field) {
        const f = this._sort.field;
        sorted.sort((a, b) => {
          const av = a[f], bv = b[f];
          if (av == null && bv == null) return 0;
          if (av == null) return 1;
          if (bv == null) return -1;
          return (typeof av === "number" && typeof bv === "number" ? av - bv : String(av).localeCompare(String(bv))) * this._sort.dir;
        });
      }
      const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
      this._page = clamp(this._page || 0, 0, pageCount - 1);
      this._pageCount = pageCount;
      const start = pageSize > 0 ? this._page * pageSize : 0;
      const visible = pageSize > 0 ? sorted.slice(start, start + pageSize) : sorted;
      const table = document.createElement("table");
      table.className = "table table-sm";
      const thead = document.createElement("thead");
      const tr = document.createElement("tr");
      for (const col of columns) {
        const th = document.createElement("th");
        const btn = document.createElement("button");
        btn.type = "button";
        const sample = visible.find(row => row[col.field] != null);
        if (col.align === "end" || (col.align === undefined && typeof sample?.[col.field] === "number")) th.classList.add("text-end");
        if (col.align === "center") th.classList.add("text-center");
        btn.textContent = col.label ?? col.field;
        const arrow = document.createElement("span");
        arrow.setAttribute("aria-hidden", "true");
        arrow.textContent = this._sort.field === col.field ? (this._sort.dir > 0 ? " ↑" : " ↓") : " ↕";
        btn.append(arrow);
        th.setAttribute("aria-sort", this._sort.field === col.field ? (this._sort.dir > 0 ? "ascending" : "descending") : "none");
        const pos=tr.children.length;
        btn.addEventListener("click", () => {
          if (this._sort.field === col.field) this._sort.dir *= -1;
          else this._sort = { field: col.field, dir: 1 };
          this._page = 0;
          this._render();
          this.querySelectorAll("th button")[pos]?.focus({preventScroll:true});
        });
        th.append(btn);
        tr.append(th);
      }
      thead.append(tr);
      const tbody = document.createElement("tbody");
      visible.forEach(row => {
        const r = document.createElement("tr");
        const key = rowKey != null ? String(row[rowKey]) : null;
        if (key != null) {
          r.dataset.rowKey = key;
          r.tabIndex=0;
          if (rowDetail) r.setAttribute("aria-expanded","false");
          r.onkeydown = e => {
            if (e.key === "Enter" || e.key === " " || (e.key === "Escape" && r.getAttribute("aria-expanded") === "true")) {
              e.preventDefault(); r.click();
            }
          };
          if (key === this._selectedKey) r.setAttribute("aria-selected", "true");
          r.addEventListener("click", () => {
            if (rowDetail) {
              if (!this._toggleDetail(r,row)) return;
            } else {
              this._selectedKey = key;
              this._render();
              this.querySelector("tr[aria-selected=true]")?.focus({preventScroll:true});
            }
            this.dispatchEvent(new CustomEvent("row-select", { detail: { row, key: row[rowKey] }, bubbles: true }));
          });
        }
        for (const col of columns) {
          const td = document.createElement("td");
          td.dataset.label = col.label ?? col.field;
          const v = row[col.field];
          td.textContent = v == null ? emptyText : (col.format ? col.format(v, row) : (typeof v === "number" ? fmtNum(v, col.decimals ?? 2) : String(v)));
          if (col.align === "end" || (col.align === undefined && typeof v === "number")) td.classList.add("text-end");
          if (col.align === "center") td.classList.add("text-center");
          if (col.nowrap) td.classList.add("text-nowrap");
          r.append(td);
        }
        tbody.append(r);
      });
      if (!visible.length) {
        const r = document.createElement("tr");
        const td = document.createElement("td");
        td.colSpan = Math.max(1, columns.length);
        td.className = "text-muted";
        td.textContent = langText("沒有資料","没有资料","No data");
        r.append(td);
        tbody.append(r);
      }
      table.append(thead, tbody);
      this.replaceChildren(table);
      if (pageSize > 0) {
        const footer = document.createElement("div");
        footer.className = "dash-table-footer";
        const info = document.createElement("span");
        if(this._selectedKey!=null&&!rows.some(r=>String(r[rowKey])===this._selectedKey))this._selectedKey=null;
        info.textContent = sorted.length+" "+langText("筆","行","rows");
        if(this._selectedKey!=null) info.textContent+=" · "+langText("已選取","已选中","Selected")+" "+this._selectedKey;
        const pages = document.createElement("span");
        pages.className = "dash-table-pages";
        pages.innerHTML =
          `<button type="button" class="btn btn-sm" data-table-page="-1"${this._page <= 0 ? " disabled" : ""} aria-label="${langText("上一頁","上一页","Previous page")}">‹</button>` +
          `<span class="tabular-nums">${this._page + 1} / ${pageCount}</span>` +
          `<button type="button" class="btn btn-sm" data-table-page="1"${this._page >= pageCount - 1 ? " disabled" : ""} aria-label="${langText("下一頁","下一页","Next page")}">›</button>`;
        footer.append(info, pages);
        this.append(footer);
      }
      if (this.hasAttribute("wrap")) this._fit();
    }
  }

  if (!customElements.get("dash-block")) customElements.define("dash-block", DashBlock);
  if (!customElements.get("dash-metric")) customElements.define("dash-metric", DashMetric);
  if (!customElements.get("dash-table")) customElements.define("dash-table", DashTable);
  /* @viz-feature:dash:end */

  /* @viz-feature:calendar:start */
  // ---------------------------------------------------------------- calendar
  const toneVar = tone => {
    const map = { blue: "--blue", green: "--green", red: "--red", orange: "--orange", purple: "--purple", yellow: "--yellow" };
    return `var(${map[tone] || "--blue"})`;
  };
  const parseHM = s => {
    const m = /^(\d{1,2}):(\d{2})$/.exec(String(s || ""));
    if (!m) return null;
    const h = +m[1], mi = +m[2];
    if (h === 24 && mi === 0) return 1440;
    if (h > 23 || mi > 59) return null;
    return h * 60 + mi;
  };
  const localDate = iso => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
    if (!m) return null;
    const d = new Date(+m[1], +m[2] - 1, +m[3]);
    return d.getMonth() === +m[2] - 1 && d.getDate() === +m[3] ? d : null;
  };
  const localISO = d =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const shiftDate = (iso, mode, delta) => {
    const d = localDate(iso);
    if (!d) return iso;
    if (mode === "month") {
      const day=d.getDate();
      d.setDate(1);d.setMonth(d.getMonth()+delta);
      d.setDate(Math.min(day,new Date(d.getFullYear(),d.getMonth()+1,0).getDate()));
    }
    else d.setDate(d.getDate() + delta * (mode === "week" ? 7 : 1));
    return localISO(d);
  };
  class VizCalendar extends HTMLElement {
    static get observedAttributes() { return ["workweek","no-detail","date", "view", "start", "end", "time-zone", "now", "lang", "interactive", "empty-label", "events"]; }
    connectedCallback() {
      if (!this._wired) {
        this._wired = true;
        this._anchor = this.getAttribute("date") || localISO(new Date());
        this.addEventListener("click", e => {
          const nav = e.target.closest?.("[data-nav]");
          if (nav) {
            const mode = this.getAttribute("view") || "day";
            if (nav.dataset.today) this._anchor = localISO(new Date());
            else this._anchor = shiftDate(this._anchor, mode, Number(nav.dataset.nav) || 0);
            this._render();
            return;
          }
          const ev = e.target.closest?.(".cal-event, .cal-month-event");
          if (ev && this.hasAttribute("interactive")) {
            const evtDate=(this._eventsOn||[]).find(e=>e._index===Number(ev.dataset.index))?.date;
            if(evtDate)this._focusDate=evtDate;
            const idx = Number(ev.dataset.index);
            for (const old of this.querySelectorAll("[aria-selected='true']")) old.setAttribute("aria-selected", "false");
            ev.setAttribute("aria-selected", "true");
            const evt = (this._eventsOn || []).find(item => item._index === idx) || this.events?.[idx];
            if (evt){
              const detail=this.querySelector(".cal-selected");
              if(detail)detail.textContent=[evt.date,evt.start+"–"+evt.end,evt.title,evt.detail].filter(Boolean).join("  ·  ");
              this.dispatchEvent(new CustomEvent("eventselect", { detail: { event: evt, index: idx }, bubbles: true }));
            }
          }
        });
      }
      if (this.getAttribute("events") && this._events === undefined) {
        try { this._events = JSON.parse(this.getAttribute("events")); } catch { this._events = []; }
      }
      if (this._config) this._applyConfig();
      this._render();
    }
    attributeChangedCallback(name) {
      if (!this.isConnected) return;
      if (name === "date") { this._focusDate=null; this._anchor = this.getAttribute("date") || localISO(new Date()); }
      if (name === "events") {
        try { this._events = JSON.parse(this.getAttribute("events") || "[]"); } catch { this._events = []; }
      }
      this._render();
    }
    get events() { return this._events ?? []; }
    set events(v) { this._events = Array.isArray(v) ? v : []; this._render(); }
    get config() { return this._config || {}; }
    set config(v) { this._config = v && typeof v === "object" ? { ...v } : {}; this._applyConfig(); this._render(); }
    _applyConfig() {
      const c = this._config || {};
      const map = {
        date: "date", view: "view", start: "start", end: "end", now: "now",
        timeZone: "time-zone", lang: "lang", emptyLabel: "empty-label",
      };
      for (const [key, attr] of Object.entries(map)) {
        if (c[key] == null) this.removeAttribute(attr);
        else this.setAttribute(attr, key === "interactive" ? "" : String(c[key]));
      }
      if ("interactive" in c) this.toggleAttribute("interactive", Boolean(c.interactive));
      if("workweek" in c)this.toggleAttribute("workweek",Boolean(c.workweek));
      if ("events" in c) this._events = c.events;
    }
    _validEvents() {
      const anchor = this._anchor;
      const list = Array.isArray(this._events) ? this._events : [];
      const out = [];
      list.slice(0, 200).forEach((evt, index) => {
        const start = parseHM(evt?.start || ""), end = parseHM(evt?.end || "");
        if (!evt || typeof evt.title !== "string" || start == null || end == null || end <= start) return;
        out.push({ ...evt, date: evt.date || this.getAttribute("date") || anchor, _start: start, _end: end, _index: index });
      });
      out.sort((a, b) => String(a.date).localeCompare(String(b.date))||a._start-b._start);
      return out;
    }
    _render() {
      if (!this.isConnected) return;
      const view = this.getAttribute("view") || "day";
      const start = parseHM(this.getAttribute("start") || "09:00");
      const endAttr = this.getAttribute("end") || "17:00";
      const endRaw = parseHM(endAttr);
      let startMin = start == null ? 540 : start;
      let endMin = endRaw == null ? 1020 : endRaw;
      if (endMin <= startMin) endMin = Math.min(1440, startMin + 60);
      const lang = this.getAttribute("lang") || document.documentElement.lang || (typeof navigator !== "undefined" && navigator.language) || "en";
      const events = this._validEvents();
      this._eventsOn = events;
      const anchor = this._anchor;
      const today = localISO(new Date());
      const dayFmt = new Intl.DateTimeFormat(lang, { weekday: "short", month: "short", day: "numeric" });
      const monthFmt = new Intl.DateTimeFormat(lang, { year: "numeric", month: "long" });
      const timeFmt = new Intl.DateTimeFormat(lang, { hour: "2-digit", minute: "2-digit" });
      const hmToDate = hm => {
        const [h, m] = hm.split(":").map(Number);
        return timeFmt.format(new Date(2026, 0, 1, h % 24, m));
      };
      const tip = evt =>
        `${evt.title}\n${evt.start}–${evt.end}${evt.detail ? "\n" + evt.detail : ""}${evt.date ? "\n" + evt.date : ""}`;
      const eventEl = evt => {
        const el = document.createElement(this.hasAttribute("interactive")?"button":"div");
        if(el.tagName==="BUTTON")el.type="button";
        el.setAttribute("aria-label",tip(evt));
        el.className = "cal-event";
        el.dataset.index = String(evt._index);
        el.style.setProperty("--ev-tone", toneVar(evt.tone));
        el.setAttribute("data-tooltip", tip(evt));
        el.innerHTML = `<span>${esc(evt.title)}</span>` + (evt.video ? ' <span aria-label="video call">▣</span>' : "");
        return el;
      };
      const emptyLabel = this.getAttribute("empty-label");
      const root = document.createElement("div");
      root.className = "viz-calendar-surface";
      const head = document.createElement("div");
      head.className = "viz-widget-head";
      const title = document.createElement("h3");
      const aDate = localDate(anchor) || new Date();
      let heading = dayFmt.format(aDate);
      if (view === "month") heading = monthFmt.format(aDate);
      if (view === "week") heading = `${monthFmt.format(aDate)} · ${dayFmt.format(aDate)}`;
      title.textContent = heading;
      const nav = document.createElement("div");
      nav.className = "cal-nav";
      nav.innerHTML =
        `<button type="button" class="btn btn-sm" data-nav="-1" aria-label="${/^zh/i.test(lang)?"上一期":"Previous"}">‹</button>` +
        `<button type="button" class="btn btn-sm" data-nav="0" data-today="${esc(today)}">${/^zh/i.test(lang)?"今天":"Today"}</button>` +
        `<button type="button" class="btn btn-sm" data-nav="1" aria-label="${/^zh/i.test(lang)?"下一期":"Next"}">›</button>`;
      head.append(title, nav);
      root.append(head);
      if (this.hasAttribute("interactive") && !this.hasAttribute("no-detail")){
        const detail=document.createElement("div");
        detail.className="cal-selected tabular-nums";
        detail.setAttribute("aria-live","polite");
        root.append(detail);
      }
      const tz = this.getAttribute("time-zone");
      if (tz) {
        const sub = document.createElement("div");
        sub.className = "text-small text-muted";
        sub.textContent = tz;
        root.append(sub);
      }
      if (view === "month") {
        const first = new Date(aDate.getFullYear(), aDate.getMonth(), 1);
        let weekStart = 1;
        try { weekStart = (new Intl.Locale(lang).getWeekInfo?.().firstDay ?? new Intl.Locale(lang).weekInfo?.firstDay ?? 1); } catch { /* default Monday */ }
        const firstDay = ((first.getDay() + 6) % 7) + 1;
        const offset = (firstDay - weekStart + 7) % 7;
        const gridStart = new Date(first); gridStart.setDate(1 - offset);
        const weekFmt = new Intl.DateTimeFormat(lang, { weekday: "short" });
        const grid = document.createElement("div");
        grid.className = "cal-month";
        for (let i = 0; i < 7; i++) {
          const d = new Date(gridStart); d.setDate(gridStart.getDate() + i);
          const h = document.createElement("div");
          h.className = "cal-month-head";
          h.textContent = weekFmt.format(d);
          grid.append(h);
        }
        let cells = 0;
        for (let n = 0; n < 42; n++) {
          const d = new Date(gridStart); d.setDate(gridStart.getDate() + n);
          if (d.getMonth() !== aDate.getMonth() && n >= 7 && cells % 7 === 0) break;
          const iso = localISO(d);
          const cell = document.createElement("div");
          cell.className = "cal-month-cell" + (d.getMonth() !== aDate.getMonth() ? " is-outside" : "");
          cell.innerHTML = `<span class="tabular-nums">${d.getDate()}</span>`;
          for (const evt of events.filter(e => e.date === iso)) {
            const chip = document.createElement(this.hasAttribute("interactive")?"button":"div");
            if(chip.tagName==="BUTTON")chip.type="button";
            chip.setAttribute("aria-label",tip(evt));
            chip.className = "cal-month-event";
            chip.style.setProperty("--ev-tone", toneVar(evt.tone));
            chip.textContent = evt.title + (evt.video ? " ▣" : "");
            chip.dataset.index = String(evt._index);
            chip.setAttribute("data-tooltip", tip(evt));
            chip.style.cursor = this.hasAttribute("interactive") ? "pointer" : "default";
            cell.append(chip);
          }
          grid.append(cell);
          cells++;
        }
        root.append(grid);
        if (!grid.querySelector(".cal-month-event") && emptyLabel) {
          const p = document.createElement("div"); p.className = "cal-empty"; p.textContent = emptyLabel; root.append(p);
        }
        this.replaceChildren(root);
        return;
      }
      const currentHour = (() => {
        const now = this.getAttribute("now");
        const m = now ? parseHM(now) : null;
        return m == null ? null : m;
      })();
      const hourCount = Math.ceil((endMin-startMin)/60);
      const dayHeight = Math.max(160, (endMin-startMin)*.85);
      const stepHeight = dayHeight*60/(endMin-startMin);
      const makeLabels=()=>{
        const labels = document.createElement("div");
        labels.style.position="relative";
        labels.style.height=(dayHeight+18)+"px";
        for(let i=0;i<=hourCount;i++){
          const mins=i===hourCount?endMin:startMin+i*60;
          const top=(mins-startMin)*stepHeight/60;
          if(mins!==endMin&&dayHeight-top<20)continue;
          const label=document.createElement("div");
          label.className="cal-hour-label";
          label.style.position="absolute";
          label.style.right="0";
          label.style.top=top+"px";
          label.textContent=String(Math.floor(mins/60)).padStart(2,"0")+":"+String(mins%60).padStart(2,"0");
          labels.append(label);
        }
        return labels;
      };
      const makeColumn = (iso) => {
        const col = document.createElement("div");
        col.style.position = "relative";
        col.style.minHeight = dayHeight + "px";
        col.style.height = dayHeight + "px";
        col.className="cal-timeline";
        col.style.background = "repeating-linear-gradient(to bottom, var(--border) 0, var(--border) 1px, transparent 1px, transparent "+stepHeight+"px)";
        col.style.boxShadow="inset 0 -1px var(--border)";
        const dayEvents = events.filter(e => e.date === iso && e._end > startMin && e._start < endMin);
        // Interval partitioning: overlapping events occupy adjacent lanes within a connected group.
        let cluster=[], until=-1, lanes=[];
        function flush(){
          for(const item of cluster)item.count=lanes.length;
          cluster=[];lanes=[];
        }
        for(const ev of dayEvents){
          if(ev._start>=until)flush();
          let lane=lanes.findIndex(t=>t<=ev._start);
          if(lane<0)lane=lanes.length;
          lanes[lane]=ev._end;ev.lane=lane;
          until=Math.max(until,ev._end);cluster.push(ev);
        }
        flush();
        for (const evt of dayEvents) {
          const top = ((Math.max(evt._start, startMin) - startMin) / (endMin - startMin)) * 100;
          const height = ((Math.min(evt._end, endMin) - Math.max(evt._start, startMin)) / (endMin - startMin)) * 100;
          const el = eventEl(evt);
          el.style.top = top + "%";
          el.style.height = height+"%";
          el.style.left = (evt.lane*100/evt.count)+"%";
          el.style.right = "auto";
          el.style.width = "calc("+(100/evt.count)+"% - 2px)";
          if(height*dayHeight/100<19)el.classList.add("cal-short");
          if(height*dayHeight/100>=44 && (view==="day" || !evt.lane)){
            const detail=document.createElement("small");
            detail.textContent=evt.start+"–"+evt.end;el.append(detail);
          }
          col.append(el);
        }
        const live = this.getAttribute("now");
        if (iso === anchor && currentHour != null && currentHour >= startMin && currentHour <= endMin) {
          const line = document.createElement("div");
          line.style.cssText = `position:absolute;left:0;right:0;top:${((currentHour - startMin) / (endMin - startMin)) * 100}%;height:1px;background:var(--destructive);pointer-events:none`;
          col.append(line);
        }
        return col;
      };
      if (view === "day") {
        const wrap = document.createElement("div");
        wrap.className = "cal-hours";
        const labels=makeLabels();
        wrap.append(labels, makeColumn(anchor));
        root.append(wrap);
      } else {
        const weekStartDay = (() => {
          try { return (new Intl.Locale(lang).getWeekInfo?.().firstDay ?? new Intl.Locale(lang).weekInfo?.firstDay ?? 1); } catch { return 1; }
        })();
        const base = localDate(anchor) || new Date();
        const dayOfWeek = base.getDay() || 7;
        const back = (dayOfWeek - weekStartDay + 7) % 7;
        const weekDays = [];
        const days=this.hasAttribute("workweek")?5:7;
        const offset=days===5?dayOfWeek-1:back;
        for (let i = 0; i < days; i++) {
          const d = new Date(base); d.setDate(base.getDate() - offset + i);
          weekDays.push(d);
        }
        const spanFmt=new Intl.DateTimeFormat(lang,{year:"numeric",month:"short",day:"numeric"});
        title.textContent=spanFmt.formatRange(weekDays[0],weekDays.at(-1));
        const weekFmt = new Intl.DateTimeFormat(lang, { weekday: "short", day: "numeric" });
        const grid = document.createElement("div");
        grid.className = "cal-week";
        grid.style.setProperty("--cal-days",days);
        const laneCount=weekDays.map(d=>{const list=events.filter(e=>e.date===localISO(d));return Math.max(1,...list.map(e=>list.filter(x=>x._start<=e._start&&x._end>e._start).length))});
        grid.style.gridTemplateColumns="45px "+laneCount.map(n=>"minmax(0,"+n+"fr)").join(" ");
        grid.style.minWidth=(48+laneCount.reduce((s,v)=>s+v*68,0))+"px";
        const corner = document.createElement("div");
        grid.append(corner);
        for (const d of weekDays) {
          const h = document.createElement("div");
          h.className = "cal-week-head";
          h.textContent = weekFmt.format(d);
          grid.append(h);
        }
        const labels=makeLabels();
        labels.className="cal-time-axis";
        grid.append(labels);
        const picker=document.createElement("div");
        picker.className="cal-pick";
        picker.style.setProperty("--days",days);
        picker.setAttribute("role","group");
        picker.setAttribute("aria-label",title.textContent);
        const cols=weekDays.map(d=>makeColumn(localISO(d)));
        const ids=weekDays.map(d=>localISO(d));
        const count=cols.map(col=>col.querySelectorAll('.cal-event').length);
        const names=new Intl.DateTimeFormat(lang,{weekday:"short"});
        const selectDay=(i,clear)=>{
          this._focusDate=ids[i];
          for(const [idx,btn] of Array.from(picker.children).entries()){
            btn.setAttribute("aria-pressed",String(idx===i));
            cols[idx].classList.toggle('cal-current',idx===i);
          }
          if(clear){
            const detail=root.querySelector(".cal-selected");
            if(detail)detail.replaceChildren();
            for(const old of root.querySelectorAll("[aria-selected=true]"))old.setAttribute('aria-selected','false');
          }
        };
        weekDays.forEach((d,i)=>{
          const btn=document.createElement("button");
          btn.type="button";
          btn.setAttribute("aria-label",dayFmt.format(d)+" · "+count[i]+langText(" 項"," 项"," events"));
          btn.innerHTML='<span>'+esc(names.format(d))+'</span><strong>'+d.getDate()+'</strong><small>'+count[i]+langText(' 項',' 项','')+'</small>';
          btn.onclick=()=>selectDay(i,true);
          picker.append(btn);grid.append(cols[i]);
        });
        const chosen=ids.indexOf(this._focusDate),anchorIndex=ids.indexOf(anchor),first=count.findIndex(n=>n>0);
        selectDay(chosen>=0?chosen:count[anchorIndex]?anchorIndex:first>=0?first:Math.max(anchorIndex,0),false);
        const scroll=document.createElement("div");
        scroll.className="cal-scroll";scroll.append(grid);root.append(picker,scroll);
      }
      const visibleCount = root.querySelectorAll(".cal-event").length;
      if (!visibleCount && emptyLabel) {
        const p = document.createElement("div"); p.className = "cal-empty"; p.textContent = emptyLabel; root.append(p);
      }
      this.replaceChildren(root);
    }
  }
  if (!customElements.get("viz-calendar")) customElements.define("viz-calendar", VizCalendar);
  /* @viz-feature:calendar:end */

  /* @viz-feature:waterfall:start */
  // ---------------------------------------------------------------- request waterfall
  class VizWaterfall extends HTMLElement {
    connectedCallback() { if (!this._wired) { this._wired = true; this._bind(); } if (this._spans) this._render(); }
    _bind() {
      this.addEventListener("click", e => {
        const row = e.target.closest?.(".wf-row");
        if (row && this._rows) {
          this._state.selection = row.dataset.id || null;
          this._selected = this._state.selection;
          this._emit();
          this._render();
          this.querySelector('.wf-row[aria-selected=true]')?.focus({preventScroll:true});
        }
      });
      this.addEventListener("input", e => {
        if (e.target.matches?.("[data-wf-search]")) {
          this._state.search = e.target.value;
          this._render({ keepFocus: true });
        } else if (e.target.matches?.("[data-wf-zoom]")) {
          this._state.zoom = e.target.value;
          this._state.viewStart = clamp(Number(this.querySelector("[data-wf-pan]")?.value || 0), 0, 1);
          this._emit();
          this._render({ keepFocus: true });
        } else if (e.target.matches?.("[data-wf-pan]")) {
          this._state.viewStart = Number(e.target.value);
          this._render({ keepFocus: true });
        }
      });
      this.addEventListener("change", e => {
        if (e.target.matches?.("[data-wf-sort]")) { this._state.sort = e.target.value; this._render(); }
        if (e.target.matches?.("[data-wf-mode]")) { this._state.mode = e.target.value; this._render(); }
      });
    }
    get spans() { return this._spans || []; }
    set spans(v) { this._spans = Array.isArray(v) ? v : []; this._render(); }
    get durationMs() { return this._duration; }
    set durationMs(v) { this._duration = v; this._render(); }
    get criticalPath() { return this._criticalPath || []; }
    set criticalPath(v) { this._criticalPath = Array.isArray(v) ? v : []; this._render(); }
    get viewState() { return this._state; }
    set viewState(v) {
      this._state = { selection: null, search: "", sort: "start", mode: "total", zoom: "1", viewStart: 0, ...(v || {}) };
      this._render();
    }
    get ready() { return Promise.resolve(); }
    _fail(message) {
      this._error = message;
      this.innerHTML = `<div class="viz-widget-surface"><div class="viz-widget-error" role="alert">${esc(message)}</div></div>`;
      this.dispatchEvent(new CustomEvent("viz-error", { detail: { message }, bubbles: true }));
    }
    _validate() {
      const spans = this._spans || [];
      if (!Array.isArray(spans) || spans.length > 20000) return "Invalid spans: expected at most 20000 entries";
      const ids = new Set();
      for (const s of spans) {
        if (!s || typeof s.id !== "string" || !s.id || ids.has(s.id)) return "Invalid spans: each span needs a unique string id";
        ids.add(s.id);
        if (typeof s.name !== "string" || !s.name) return "Invalid spans: each span needs a name";
        if (!Number.isFinite(s.startMs) || s.startMs < 0 || !Number.isFinite(s.durationMs) || s.durationMs < 0) return "Invalid spans: startMs and durationMs must be nonnegative";
      }
      const byId = new Map(spans.map(s=>[s.id,s]));
      this._children = new Map();
      for (const s of spans) {
        if (s.parentId != null) {
          const kids = this._children.get(s.parentId) || [];
          kids.push(s);
          this._children.set(s.parentId,kids);
        }
        if (s.parentId != null && !ids.has(s.parentId)) return "Invalid spans: unknown parentId " + s.parentId;
        let p = s.parentId, seen = new Set();
        while (p != null) {
          if (seen.has(p)) return "Invalid spans: parent cycle";
          seen.add(p);
          if (seen.size >= 128) return "Invalid spans: nested too deeply";
          p = byId.get(p)?.parentId ?? null;
        }
      }
      let maxEnd = 0;
      for (const s of spans) maxEnd = Math.max(maxEnd, s.startMs + s.durationMs);
      if (this._duration != null && (!Number.isFinite(this._duration) || this._duration <= 0 || this._duration < maxEnd)) {
        return "Invalid durationMs: must be positive and cover every span";
      }
      return null;
    }
    _segments(span) {
      // The complement of the union preserves the actual position of each interval.
      const start=span.startMs,end=start+span.durationMs;
      const kids=(this._children.get(span.id)||[]).map(c=>[Math.max(start,c.startMs),Math.min(end,c.startMs+c.durationMs)])
        .filter(([a,b])=>a<b).sort((a,b)=>a[0]-b[0]);
      const result=[];
      let cursor=start;
      for(const [a,b] of kids){
        if(cursor<a)result.push([cursor,a]);
        cursor=Math.max(cursor,b);
      }
      if(cursor<end)result.push([cursor,end]);
      return result;
    }
    _selfMs(span) { return this._segments(span).reduce((s,[a,b])=>s+b-a,0); }
    _emit() {
      this.dispatchEvent(new CustomEvent("viz-state-change", {
        detail: { state: this._state, selection: this._selectionInfo() },
        bubbles: true,
      }));
    }
    _selectionInfo() {
      const s = (this._spans || []).find(x => x.id === this._state.selection);
      return s ? { spanId:s.id, name:s.name, startMs:s.startMs, durationMs:s.durationMs, endMs:s.startMs+s.durationMs,
        selfMs:this._selfMs(s),parentId:s.parentId??null } : null;
    }
    _render(opts = {}) {
      if (!this.isConnected) return;
      if (!this._state) this._state = { selection: null, search: "", sort: "start", mode: "total", zoom: "1", viewStart: 0 };
      const error = this._validate();
      if (error) { this._fail(error); return; }
      this._error = null;
      const spans = this._spans || [];
      const byId = new Map(spans.map(s => [s.id, s]));
      const total = this._duration ?? spans.reduce((m, s) => Math.max(m, s.startMs + s.durationMs), 0);
      if(!spans.length){this.innerHTML=`<div class="viz-widget-surface"><div class="cal-empty">${langText('沒有區段','没有区段','No spans')}</div></div>`;return}
      const depthOf = s => { let d = 0, p = s.parentId; while (p != null) { d++; p = byId.get(p)?.parentId ?? null; } return d; };
      const rows = spans.map(s => {
        const segments=this._segments(s);
        return {...s,_depth:depthOf(s),_segments:segments,_self:segments.reduce((n,[a,b])=>n+(b-a),0)};
      });
      if (this._state.sort === "duration") rows.sort((a, b) => this._state.mode==="self"?b._self-a._self:b.durationMs-a.durationMs);
      else if (this._state.sort === "name") rows.sort((a, b) => a.name.localeCompare(b.name));
      else rows.sort((a, b) => a.startMs - b.startMs || a.durationMs - b.durationMs);
      this._rows = rows;
      const zoom = Number(this._state.zoom) || 1;
      const spanWidth = total / zoom || 1;
      const viewStart = clamp((this._state.viewStart || 0) * Math.max(0, total - spanWidth), 0, Math.max(0, total - spanWidth));
      const viewEnd = viewStart + spanWidth;
      const previousFocus = this.contains(document.activeElement) ? document.activeElement : null;
      const query = (this._state.search || "").toLowerCase().trim();
      const critical = new Set(this._criticalPath || []);
      const root = document.createElement("div");
      root.className = "viz-widget-surface";
      const head = document.createElement("div");
      head.className = "viz-widget-head";
      const h3 = document.createElement("h3");
      h3.textContent = this.getAttribute("title") || langText("請求瀑布圖","请求瀑布图","Request waterfall");
      head.append(h3);
      const desc = this.getAttribute("description");
      if (desc) { const d = document.createElement("span"); d.className = "text-small text-muted"; d.textContent = desc; head.append(d); }
      root.append(head);
      const toolbar = document.createElement("div");
      toolbar.className = "viz-widget-toolbar";
      toolbar.innerHTML =
        `<input class="form-control" style="max-width:160px" type="search" data-wf-search placeholder="Search spans" aria-label="Search spans" value="${esc(this._state.search || "")}">` +
        `<select class="form-select" style="width:auto" data-wf-mode aria-label="Time mode"><option value="total"${this._state.mode === "total" ? " selected" : ""}>Total time</option><option value="self"${this._state.mode === "self" ? " selected" : ""}>Direct time</option></select>` +
        `<select class="form-select" style="width:auto" data-wf-sort aria-label="Sort"><option value="start"${this._state.sort === "start" ? " selected" : ""}>Start order</option><option value="duration"${this._state.sort === "duration" ? " selected" : ""}>Duration</option><option value="name"${this._state.sort === "name" ? " selected" : ""}>Name</option></select>` +
        `<select class="form-select" style="width:auto" data-wf-zoom aria-label="Zoom"><option value="1"${zoom === 1 ? " selected" : ""}>1×</option><option value="2"${zoom === 2 ? " selected" : ""}>2×</option><option value="4"${zoom === 4 ? " selected" : ""}>4×</option></select>` +
        (zoom > 1 ? `<input type="range" data-wf-pan min="0" max="1" step="0.01" value="${(total > spanWidth ? viewStart / (total - spanWidth) : 0).toFixed(2)}" aria-label="Pan time range" style="width:120px">` : "");
      const search = langText('搜尋','搜索','Search spans');
      toolbar.querySelector('input').placeholder = search;
      toolbar.querySelector('input').setAttribute('aria-label',search);
      const labels = [langText('總時間','总时间','Total time'),langText('自身時間','自身时间','Direct time'),
        langText('開始順序','开始顺序','Start order'),langText('耗時','耗时','Duration'),langText('名稱','名称','Name')];
      toolbar.querySelectorAll('option').forEach((o,i)=>{if(i<labels.length)o.textContent=labels[i]});
      toolbar.querySelector('[data-wf-mode]').setAttribute("aria-label",langText("時長口徑","时长口径","Time mode"));
      toolbar.querySelector('[data-wf-sort]').setAttribute("aria-label",langText("排序","排序","Sort"));
      toolbar.querySelector('[data-wf-zoom]').setAttribute("aria-label",langText("縮放","缩放","Zoom"));
      toolbar.querySelector('[data-wf-pan]')?.setAttribute("aria-label",langText("平移","平移","Pan time range"));
      if(!this.hasAttribute("compact"))root.append(toolbar);
      const list = document.createElement("div");
      list.className = "wf-rows";
      let visible = 0;
      for (const s of rows) {
        const match = !query || s.name.toLowerCase().includes(query) || (s.service || "").toLowerCase().includes(query);
        if (!match) continue;
        visible++;
        const row = document.createElement("button");
        row.type="button";
        row.className = "wf-row";
        row.setAttribute("aria-pressed",String(this._state.selection===s.id));
        row.dataset.id = s.id;
        row.setAttribute("aria-selected", String(this._state.selection === s.id));
        row.style.setProperty("--depth", String(s._depth));
        const amount = this._state.mode === "self" ? s._self : s.durationMs;
        const segments=this._state.mode==="self"?s._segments:[[s.startMs,s.startMs+s.durationMs]];
        const color=s.status==="error"?"var(--red)":s.status==="warning"?"var(--orange)":this._state.selection===s.id?series(2):series(1);
        const bars=segments.map(([a,b])=>{
          const left=clamp((a-viewStart)/spanWidth*100,0,100), right=clamp((b-viewStart)/spanWidth*100,0,100);
          return right<=left?"":`<div class="wf-bar${critical.has(s.id)?" is-critical":""}" style="left:${left}%;width:${right-left}%;--wf-color:${color}"></div>`;
        }).join("");
        const parent=byId.get(s.parentId);
        const service=s.service&&s.service!==s.name&&s.service!==parent?.name&&s.service!==parent?.name+"子項"&&s.service!==parent?.name+"子项"?s.service:"";
        row.innerHTML =
          `<div class="wf-name" style="--depth:${s._depth}">${esc(s.name)}${service?`<small>${esc(service)}</small>`:""}</div>` +
          `<div class="wf-track">${bars}</div><span class="wf-duration">${fmtNum(amount,2)} ms</span>`;
        row.setAttribute("aria-label",s.name+" · "+fmtNum(amount,2)+" ms");
        if(this._state.selection!==s.id)row.setAttribute("data-tooltip", `${s.name}${s.service ? " · " + s.service : ""}\n${fmtNum(s.startMs, 2)} ms → ${fmtNum(s.startMs + s.durationMs, 2)} ms (${fmtNum(s.durationMs, 2)} ms)${s.status ? "\n" + s.status : ""}${s.attributes ? "\n" + Object.entries(s.attributes).map(([k, v]) => `${k}: ${v}`).join(", ") : ""}`);
        list.append(row);
      }
      root.append(list);
      const axis = document.createElement("div");
      axis.className = "wf-axis tabular-nums";
      axis.innerHTML = `<span>${fmtNum(viewStart,2)} ms</span><span>${fmtNum(total?viewEnd:0,2)} ms</span>`;
      root.append(axis);
      const selected = byId.get(this._state.selection);
      const detail = document.createElement("div");
      detail.className = "viz-widget-detail";
      if (selected) {
        const parent=byId.get(selected.parentId);
        const attrs=Object.entries(selected.attributes||{}).filter(([key,value])=>{
          if(!/^(直接)?(父項|父项|父層|父层|parent|parentid)$/i.test(key))return true;
          return parent&&value!==parent.name&&value!==parent.id;
        }).map(([k,v])=>esc(k)+"="+esc(v)).join(" ");
        const parentLabel=langText("直接父項","直接父项","Parent");
        const duration=langText("耗時","耗时","Duration"),own=langText("自身","自身","Self");
        const service=selected.service;
        const redundant=[selected.name,parent?.name,parent?.name+"子項",parent?.name+"子项"].includes(service);
        detail.innerHTML=`<strong>${esc(selected.name)}</strong><span>${fmtNum(selected.startMs,2)}–${fmtNum(selected.startMs+selected.durationMs,2)} ms</span><span>${duration} ${fmtNum(selected.durationMs,2)} ms · ${own} ${fmtNum(this._selfMs(selected),2)} ms</span><span>${parentLabel} ${esc(parent?.name||"—")}</span>${service&&!redundant?`<span>${esc(service)}</span>`:""}${attrs?`<span>${attrs}</span>`:""}`;
      } else {
        detail.textContent = visible+' '+langText("項 · 總耗時","项 · 总耗时","spans · total")+' '+fmtNum(total,2)+' ms';
      }
      detail.setAttribute("aria-live","polite");
      root.insertBefore(detail,list);
      this.replaceChildren(root);
      if (opts.keepFocus) {
        const active = previousFocus;
        const sel = active?.matches("[data-wf-search]") ? "[data-wf-search]" : active?.matches("[data-wf-pan]") ? "[data-wf-pan]" : null;
        if (sel) {
          const el = this.querySelector(sel);
          el?.focus();
          if (el?.setSelectionRange && sel === "[data-wf-search]") el.setSelectionRange(el.value.length, el.value.length);
        }
      }
    }
  }
  if (!customElements.get("viz-waterfall")) customElements.define("viz-waterfall", VizWaterfall);
  /* @viz-feature:waterfall:end */

  /* @viz-feature:flame:start */
  // ---------------------------------------------------------------- flame chart
  class VizFlameChart extends HTMLElement {
    connectedCallback() { if (!this._wired) { this._wired = true; this._bind(); } if (this._frames || this._tree) this._render(); }
    disconnectedCallback(){this._labelObserver?.disconnect()}
    _fitLabels(canvas) {
      this._labelObserver?.disconnect();
      if(canvas.querySelectorAll('.fl-bar').length>400)return;
      // Reserve only empty pixels in the same row. Never enlarge a measured bar.
      const fit=()=>{
        const width=canvas.clientWidth;
        if(!canvas.isConnected||width<1)return;
        const placements=[];
        for(const row of canvas.children){
          const bars=[...row.children].map(bar=>({
            bar,start:parseFloat(bar.style.left)*width/100,span:parseFloat(bar.style.width)*width/100,
            need:Math.ceil(bar.firstElementChild.getBoundingClientRect().width)+11
          })).sort((a,b)=>a.start-b.start);
          let end=0;
          bars.forEach(({bar,start,span,need},i)=>{
            let side='';
            const stop=start+span;
            if(need>span){
              if(need<=(bars[i+1]?.start??width)-stop)side='after';
              else if(need<=start-end)side='before';
            }
            placements.push([bar,side]);
            end=stop+(side==='after'?need:0);
          });
        }
        for(const [bar,side] of placements)bar.dataset.labelSide=side;
      };
      this._labelObserver=new ResizeObserver(fit);
      this._labelObserver.observe(canvas);
      fit();
    }
    _bind() {
      this.addEventListener("click", e => {
        const bar = e.target.closest?.(".fl-bar,.fl-link");
        if (bar && this._calls) {
          const call = this._calls.find(c => String(c.id) === bar.dataset.id);
          if (call) {
            this._state.selection = call.id;
            const source=bar.classList.contains("fl-link")?".fl-link":".fl-bar";
            this._emit();
            this._render();
            this.querySelector(source+'[aria-pressed=true]')?.focus({preventScroll:true});
          }
          return;
        }
        if (e.target.closest?.(".fl-overview")) { this._overviewPan(e); return; }
        const action = e.target.closest?.("[data-fl-action]");
        if (!action) return;
        const full = this._fullSpan;
        if (action.dataset.flAction === "reset") {
          this._state.zoomStart = 0; this._state.zoomEnd = full;
        } else if (action.dataset.flAction === "zoom") {
          const c = this._calls.find(x => x.id === this._state.selection);
          if (c) {
            const pad = Math.max(c.durationMs * 0.08, full * 0.01);
            this._state.zoomStart = clamp(c.startMs - pad, 0, full);
            this._state.zoomEnd = clamp(c.startMs + c.durationMs + pad, 0, full);
          }
        }
        this._emit();
        this._render();
      });
      this.addEventListener("input", e => {
        if (e.target.matches?.("[data-fl-search]")) {
          this._state.search = e.target.value;
          this._render({ keepSearchFocus: true });
        }
      });
    }
    _overviewPan(e) {
      const ov = this.querySelector(".fl-overview");
      if (!ov || !this._fullSpan) return;
      const r = ov.getBoundingClientRect();
      const frac = clamp((e.clientX - r.left) / Math.max(1, r.width), 0, 1);
      const span = this._state.zoomEnd - this._state.zoomStart;
      const full = this._fullSpan;
      const start = clamp(frac * full - span / 2, 0, Math.max(0, full - span));
      this._state.zoomStart = start;
      this._state.zoomEnd = start + span;
      this._emit();
      this._render();
    }
    get frames() { return this._frames || []; }
    set frames(v) { this._frames = Array.isArray(v) ? v : []; this._render(); }
    get samples() { return this._samples || []; }
    set samples(v) { this._tree=null; this._samples = Array.isArray(v) ? v : []; this._render(); }
    get tree() { return this._tree; }
    set tree(v) { this._tree=v; this._state=undefined; this._render(); }
    get viewState() { return this._state; }
    set viewState(v) {
      const full = this._fullSpan || 1;
      this._state = { search: "", zoomStart: 0, zoomEnd: full, selection: null, ...(v || {}) };
      if (!this._state.zoomEnd) this._state.zoomEnd = full;
      this._render();
    }
    get ready() { return Promise.resolve(); }
    _selectionInfo() {
      const c = this._calls?.find(x => x.id === this._state?.selection);
      if (!c) return null;
      const f = this._frameById?.get(c.frameId);
      const path=[];
      for(let q=c;q;q=q.parent)path.unshift(this._frameById.get(q.frameId).name);
      const percent=c.durationMs*100/this._fullSpan;
      if(this._tree)return {frameId:c.frameId,name:f.name,path,total:c.durationMs,self:c.selfMs,percent};
      return { path,percent,callId: c.id, frameId: c.frameId, name: f?.name || c.frameId, startMs: c.startMs, durationMs: c.durationMs, selfMs: c.selfMs };
    }
    _emit() {
      this.dispatchEvent(new CustomEvent("viz-state-change", { detail: { state: this._state, selection: this._selectionInfo() }, bubbles: true }));
    }
    _fail(message) {
      this.innerHTML = `<div class="viz-widget-surface"><div class="viz-widget-error" role="alert">${esc(message)}</div></div>`;
      this.dispatchEvent(new CustomEvent("viz-error", { detail: { message }, bubbles: true }));
    }
    // A pre-aggregated tree has weights and paths but no time ordering or invocation counts.
    _treeLayout() {
      const calls=[],frameById=new Map();
      const visit=(node,startMs,parent,depth)=>{
        if(depth>=128||calls.length>=20000)throw Error("Tree too large");
        const [name,total,children=[]]=Array.isArray(node)?node:[node?.name,node?.value??node?.total,node?.children];
        if(typeof name!=="string"||!name||!Number.isFinite(total)||total<0||!Array.isArray(children))
          throw Error("Use [name, non-negative total, children?]");
        const id="node"+calls.length;
        const c={id,frameId:id,startMs,parent,depth,durationMs:total,selfMs:total};
        calls.push(c);
        frameById.set(id,{id,name,category:node.category});
        let sum=0;
        for(const child of children)sum+=visit(child,startMs+sum,c,depth+1);
        if(sum-total>Math.max(1e-10,total*1e-12))throw Error("Children exceed parent total: "+name);
        c.selfMs=Math.max(0,total-sum);
        return total;
      };
      try{
        const total=visit(this._tree,0,null,0);
        if(!total)throw Error("Expected a positive root total");
        return {frameById,calls,total};
      }catch(e){return {error:e.message}}
    }
    _build() {
      if(this._tree)return this._treeLayout();
      const frames = this._frames || [], samples = this._samples || [];
      if (frames.length > 20000 || samples.length > 20000) return { error: "Invalid input: too many frames or samples" };
      const frameById = new Map();
      for (const f of frames) {
        if (!f || typeof f.id !== "string" || !f.id || frameById.has(f.id)) return { error: "Invalid frames: each frame needs a unique string id" };
        if (typeof f.name !== "string" || !f.name) return { error: "Invalid frames: each frame needs a name" };
        frameById.set(f.id, f);
      }
      let totalStack = 0;
      for (const s of samples.slice(0, 20000)) {
        if (!s || !Array.isArray(s.stack) || !(typeof s.durationMs === "number" && s.durationMs > 0 && Number.isFinite(s.durationMs))) {
          return { error: "Invalid samples: each sample needs a stack array and positive durationMs" };
        }
        if (s.stack.length > 128) return { error: "Invalid samples: stack depth exceeds 128" };
        totalStack += s.stack.length;
        if (totalStack > 100000) return { error: "Invalid samples: too many stack entries" };
        for (const id of s.stack) if (!frameById.has(id)) return { error: "Invalid samples: unknown frame id " + id };
      }
      const calls = [];
      let open = [];
      let t = 0;
      const closeTo = (depth, endT) => {
        while (open.length > depth) {
          const c = open.pop();
          c.durationMs = endT - c.startMs;
          calls.push(c);
        }
      };
      for (const s of samples) {
        const stack = s.stack;
        let common = 0;
        while (common < open.length && common < stack.length && open[common].frameId === stack[common]) common++;
        closeTo(common, t);
        for (let d = open.length; d < stack.length; d++) {
          open.push({ id: calls.length + "_" + d + "_" + t, frameId: stack[d], parent:open[d-1], startMs: t, durationMs: 0, selfMs: 0, depth: d });
        }
        if (open.length) open[open.length - 1].selfMs += s.durationMs;
        t += s.durationMs;
      }
      closeTo(0, t);
      calls.sort((a, b) => a.startMs - b.startMs || a.depth - b.depth);
      return { frameById, calls, total: t };
    }
    _render(opts = {}) {
      if (!this.isConnected) return;
      if (!this._state) this._state = { search: "", zoomStart: 0, zoomEnd: 0, selection: null };
      const built = this._build();
      if (built.error) { this._fail(built.error); return; }
      const { frameById, calls, total } = built;
      this._frameById = frameById;
      this._calls = calls;
      const previousFull = this._lastFullSpan;
      this._fullSpan = total>0 ? total : 1;
      const weighted=!!this._tree;
      const unit=weighted?(this.getAttribute("unit")||langText("樣本","样本","samples")):"ms";
      const fmt=v=>fmtNum(v,3)+" "+unit;
      const inc=langText("包含子層","包含子层","Inclusive"), own=langText("自身","自身","Self");
      const share=langText("佔比","占比","Share"), search=langText("搜尋函式","搜索函数","Search frames");
      if(this._state.selection&&!calls.some(c=>c.id===this._state.selection))this._state.selection=null;
      if(weighted&&!this._state.selection)this._state.selection=calls[0].id;
      if (!this._state.zoomEnd || previousFull == null || Math.abs(previousFull - this._fullSpan) > 0.001) {
        this._state.zoomStart = 0;
        this._state.zoomEnd = this._fullSpan;
      }
      this._lastFullSpan = this._fullSpan;
      const full = this._fullSpan;
      const zStart = clamp(this._state.zoomStart || 0, 0, full);
      const zEnd = clamp(this._state.zoomEnd || full, zStart + 0.0001, full);
      const zSpan = zEnd - zStart;
      const query = (this._state.search || "").toLowerCase().trim();
      const root = document.createElement("div");
      root.className = "viz-widget-surface";
      const head = document.createElement("div");
      head.className = "viz-widget-head";
      const h3 = document.createElement("h3");
      h3.textContent = this.getAttribute("title") || langText("火焰圖","火焰图","Flame chart");
      head.append(h3);
      const sub = this.getAttribute("thread-name") || this.getAttribute("description");
      if (sub) { const s = document.createElement("span"); s.className = "text-small text-muted"; s.textContent = sub; head.append(s); }
      root.append(head);
      const toolbar = document.createElement("div");
      toolbar.className = "viz-widget-toolbar";
      toolbar.innerHTML =
        `<input class="form-control" style="max-width:160px" type="search" data-fl-search placeholder="${search}" aria-label="${search}" value="${esc(this._state.search || "")}">` +
        `<button type="button" class="btn btn-sm" data-fl-action="zoom">${langText('聚焦所選','聚焦所选','Focus')}</button>` +
        `<button type="button" class="btn btn-sm" data-fl-action="reset">${langText('重設','重置','Reset')}</button>` +
        `<span class="text-small text-muted tabular-nums">${weighted?esc(fmt(total)):fmtNum(zStart,2)+"–"+fmtNum(zEnd,2)+" ms / "+fmtNum(total,2)+" ms"}</span>`;
      root.append(toolbar);
      const maxDepth = calls.reduce((m, c) => Math.max(m, c.depth), 0);
      const scroll = document.createElement("div");
      scroll.className = "fl-scroll";
      const canvas = document.createElement("div");
      canvas.className = "fl-canvas";
      canvas.style.minWidth = "100%";
      canvas.style.width = "100%";
      const rows = [];
      for (const c of calls) {
        if (c.startMs + c.durationMs <= zStart || c.startMs >= zEnd) continue;
        const f = frameById.get(c.frameId);
        const s = clamp((c.startMs - zStart) / zSpan * 100, 0, 100);
        const e = clamp((c.startMs + c.durationMs - zStart) / zSpan * 100, 0, 100);
        const w = Math.max(0, e - s);
        if(!w)continue;
        const hit = query && f.name.toLowerCase().includes(query);
        const dim = query && !hit;
        if (!rows[c.depth]) rows[c.depth] = [];
        rows[c.depth].push({ c, f, left: s, width: w, hit, dim });
      }
      for (let d = 0; d <= maxDepth; d++) {
        const row = document.createElement("div");
        row.className = "fl-row";
        for (const item of rows[d] || []) {
          const bar = document.createElement("button");
          bar.type="button";
          bar.className = "fl-bar" + (item.hit ? " is-hit" : "") + (item.dim ? " is-dim" : "");
          bar.dataset.id = String(item.c.id);
          bar.style.left = item.left + "%";
          bar.style.width = item.width + "%";
          bar.style.setProperty("--fl-color", d%2 ? series(1) : "var(--primary)");
          bar.setAttribute("aria-pressed", String(this._state.selection === item.c.id));
          bar.setAttribute("aria-selected", String(this._state.selection === item.c.id));
          bar.setAttribute("aria-label",item.f.name+" · "+fmt(item.c.durationMs));
          const label=document.createElement('span');
          label.className='fl-label';label.textContent=item.f.name;bar.append(label);
          const interval=weighted?"":fmtNum(item.c.startMs,2)+"–"+fmt(item.c.startMs+item.c.durationMs)+" · ";
          bar.setAttribute("data-tooltip",item.f.name+" · "+interval+inc+" "+fmt(item.c.durationMs)+" · "+own+" "+fmt(item.c.selfMs));
          row.append(bar);
        }
        canvas.append(row);
      }
      scroll.append(canvas);
      root.append(scroll);
      const overview = document.createElement("div");
      overview.className = "fl-overview";
      overview.setAttribute("role","slider");
      overview.tabIndex=0;
      overview.setAttribute("aria-label",langText("平移選區","平移选区","Pan the selected range"));
      overview.setAttribute("aria-valuemin","0");
      overview.setAttribute("aria-valuemax",String(Math.max(0,full-zSpan)));
      overview.setAttribute("aria-valuenow",String(zStart));
      overview.onkeydown=e=>{
        if(!['ArrowRight','ArrowLeft','Home','End'].includes(e.key))return;
        e.preventDefault();
        const off=e.key==='Home'?0:e.key==='End'?full-zSpan:zStart+(e.key==='ArrowRight'?1:-1)*zSpan*.12;
        this._state.zoomStart=clamp(off,0,full-zSpan);this._state.zoomEnd=this._state.zoomStart+zSpan;
        this._emit();this._render();this.querySelector('.fl-overview')?.focus();
      };
      overview.style.cssText = "position:relative;height:14px;border-radius:7px;background:var(--muted);cursor:pointer;overflow:hidden";
      const vx = clamp(zStart / full, 0, 1), vw = clamp(zSpan / full, 0.02, 1);
      overview.innerHTML = `<div style="position:absolute;top:0;bottom:0;left:${vx * 100}%;width:${vw * 100}%;background:color-mix(in srgb,var(--foreground) 25%,transparent)"></div>`;
      if(zSpan<full)root.append(overview);
      const table = document.createElement("table");
      table.className = "table table-sm";
      const byFrame = new Map();
      for (const c of calls) {
        const item = byFrame.get(c.frameId) || { inclusive: 0, self: 0, count: 0, sample:c.id };
        item.inclusive += c.durationMs; item.self += c.selfMs; item.count++;
        byFrame.set(c.frameId, item);
      }
      const entries = [...byFrame.entries()].sort((a, b) => b[1].inclusive - a[1].inclusive);
      const sel = this._selectionInfo();
      const detail=document.createElement('div');
      detail.className='viz-widget-detail';
      detail.setAttribute('aria-live','polite');
      if(sel){
        const strong=document.createElement("strong"),info=document.createElement("span");
        strong.textContent=sel.path.join(" → ");
        const span=weighted?"":fmtNum(sel.startMs,2)+"–"+fmt(sel.startMs+sel.durationMs)+" · ";
        info.textContent=span+inc+" "+fmt(sel.total??sel.durationMs)+" · "+own+" "+fmt(sel.self??sel.selfMs)+" · "+share+" "+fmtNum(sel.percent,2)+"%";
        detail.append(strong,info);
      }else detail.textContent=langText("合計","合计","Total")+" "+fmt(total);
      root.append(detail);
      const last=weighted?share:langText("區段","区段","Intervals");
      table.innerHTML='<thead><tr><th>'+langText("函式","函数","Function")+'</th><th class="text-end">'+inc+'</th><th class="text-end">'+own+'</th><th class="text-end">'+last+'</th></tr></thead><tbody>'+
        entries.map(([id,v])=>{
          const name=esc(frameById.get(id)?.name||id);
          const button=weighted||v.count===1?'<button type="button" class="fl-link" aria-pressed="'+(this._state.selection===v.sample)+'" data-id="'+esc(v.sample)+'">'+name+'</button>':name;
          const end=weighted?fmtNum(v.inclusive*100/full,2)+"%":v.count;
          return '<tr><td>'+button+'</td><td class="text-end tabular-nums">'+fmtNum(v.inclusive,3)+'</td><td class="text-end tabular-nums">'+fmtNum(v.self,3)+'</td><td class="text-end tabular-nums">'+end+'</td></tr>';
        }).join("")+'</tbody>';
      const list=document.createElement("div");
      list.className="table-responsive";list.append(table);
      root.append(list);
      this.replaceChildren(root);
      this._fitLabels(canvas);
      if (opts.keepSearchFocus) {
        const input = this.querySelector("[data-fl-search]");
        input?.focus();
        input?.setSelectionRange(input.value.length, input.value.length);
      }
    }
  }
  if (!customElements.get("viz-flame-chart")) customElements.define("viz-flame-chart", VizFlameChart);
  /* @viz-feature:flame:end */

  /* @viz-feature:stack:start */
  // ---------------------------------------------------------------- stack trace
  class VizStackTrace extends HTMLElement {
    connectedCallback() { if (!this._wired) { this._wired = true; this._bind(); } this._render(); }
    _bind() {
      this.addEventListener("click", e => {
        const toggle=e.target.closest?.("button[data-runtime-toggle]");
        if(toggle){
          this._state.hideRuntime=!this._state.hideRuntime;
          this._state.showRuntime=!this._state.hideRuntime;
          if(this._state.hideRuntime&&this.querySelector('.st-group [aria-selected="true"]'))this._state.selection=null;
          this._state.expandedGroups=[];
          this._emit();this._render();this.querySelector('[data-runtime-toggle]')?.focus({preventScroll:true});return;
        }
        const head = e.target.closest?.(".st-frame-head");
        if (!head) return;
        const key = head.closest(".st-frame")?.dataset.key;
        if (key == null) return;
        this._state.expandedGroups=[...this.querySelectorAll("details.st-group[open]")].map(el=>el.dataset.group);
        this._state.showRuntime=false;
        this._state.selection = this._state.selection === key ? null : key;
        this._emit();
        this._render();
        this.querySelector('.st-frame[data-key="'+CSS.escape(key)+'"] button')?.focus({preventScroll:true});
      });
      this.addEventListener("toggle",e=>{
        if(!e.target.matches?.("details.st-group")||!e.target.isConnected)return;
        const groups=[...this.querySelectorAll("details.st-group[open]")].map(el=>el.dataset.group);
        if(JSON.stringify(groups)!==JSON.stringify(this._state.expandedGroups)){
          this._state.expandedGroups=groups;this._state.showRuntime=false;this._emit();
        }
      },true);
    }
    get error() { return this._error; }
    set error(v) { this._error = v; this._render(); }
    get frames() { return this._frames || []; }
    set frames(v) { this._frames = Array.isArray(v) ? v : []; this._render(); }
    get causes() { return this._causes || []; }
    set causes(v) { this._causes = Array.isArray(v) ? v : []; this._render(); }
    get viewState() { return this._state || {}; }
    set viewState(v) { this._state = { selection: null, ...(v || {}) }; this._render(); }
    get ready() { return Promise.resolve(); }
    _selectionInfo() {
      const key = this._state?.selection;
      if (!key) return null;
      let frames = this._frames || [];
      const m = /^cause(\d+):(\d+)$/.exec(key);
      if (m) frames = this._causes?.[Number(m[1])]?.frames || [];
      const idx = Number(key.split(":").pop());
      const f = frames[idx];
      if (!f) return null;
      return { frameId: key, name: f.name, file: f.file, line: f.line, column: f.column };
    }
    _emit() {
      this.dispatchEvent(new CustomEvent("viz-state-change", { detail: { state: this._state, selection: this._selectionInfo() }, bubbles: true }));
    }
    _fail(message) {
      this.innerHTML = `<div class="viz-widget-surface"><div class="viz-widget-error" role="alert">${esc(message)}</div></div>`;
      this.dispatchEvent(new CustomEvent("viz-error", { detail: { message }, bubbles: true }));
    }
    _errorLine(err) {
      if (!err) return "";
      const name = err.name || "Error", message = err.message || "";
      return `<div class="st-error"><strong>${esc(name)}</strong>: ${esc(message)}</div>`;
    }
    _renderFrames(err, frames, keyPrefix) {
      if (!frames || !frames.length) {
        const raw = typeof err?.stack === "string" ? err.stack : "";
        if (!raw) return "";
        return `<pre class="st-raw">${esc(raw)}</pre>`;
      }
      let out = "";
      let i = 0;
      while (i < frames.length) {
        const f = frames[i];
        if (!f || typeof f.name !== "string") { i++; continue; }
        if (f.async) out += `<div class="st-async">↳ async boundary</div>`;
        if (f.kind === "runtime") {
          let j = i;
          while (j < frames.length && frames[j]?.kind === "runtime") j++;
          if(this._state.hideRuntime){i=j;continue;}
          const groupFrames = frames.slice(i, j);
          const group=keyPrefix+":"+i;
          const desc=langText("外部框架","外部框架","runtime frames");
          const open=this._state.showRuntime||this._state.expandedGroups?.includes?.(group);
          out += `<details class="st-group" data-group="${group}"${open?" open":""}><summary>${groupFrames.length} ${desc}</summary>`;
          for (let k = i; k < j; k++) out += this._renderFrame(frames[k], k, keyPrefix);
          out += `</details>`;
          i = j;
          continue;
        }
        out += this._renderFrame(f, i, keyPrefix);
        i++;
      }
      return out;
    }
    _renderFrame(f, index, keyPrefix) {
      const key = `${keyPrefix}:${index}`;
      const selected = this._state.selection === key;
      const loc = [f.file, f.line != null ? String(f.line) : null, f.column != null ? String(f.column) : null].filter(Boolean).join(":");
      let src = "";
      if (f.source && Array.isArray(f.source.lines)) {
        const start = f.source.startLine ?? 1;
        src = `<pre class="st-source">` + f.source.lines.map((line, k) => {
          const lineNo = start + k;
          return `<span class="st-line"${f.line === lineNo ? " data-current" : ""}>${String(lineNo).padStart(4, " ")} | ${esc(line)}</span>`;
        }).join("\n") + `</pre>`;
      }
      if(!src&&loc)src='<div class="st-detail">'+esc(f.name)+' · '+esc(loc)+'</div>';
      return `<div class="st-frame" data-key="${esc(key)}" aria-selected="${selected}">` +
        `<button type="button" class="st-frame-head" aria-expanded="${selected}">` +
        `<span class="st-frame-name">${esc(f.name)}</span>` +
        (loc ? `<span class="st-frame-loc">${esc(loc)}</span>` : "") +
        `</button>${selected ? src : ""}</div>`;
    }
    _render() {
      if (!this.isConnected) return;
      if (!this._state) this._state = { selection: null, expandedGroups: [] };
      let err = this._error;
      if (err instanceof Error) err = { name: err.name, message: err.message, stack: err.stack };
      const frames = this._frames || [];
      const causes = this._causes || [];
      if(causes.length>32||causes.some(c=>c?.frames&&(!Array.isArray(c.frames)||c.frames.length>2000||c.frames.some(f=>!f||typeof f.name!=='string'||(f.source?.lines?.length||0)>500)))){this._fail("Invalid cause data");return;}
      if (frames.length > 2000) { this._fail("Invalid frames: too many frames"); return; }
      for (const f of frames) {
        if (!f || typeof f.name !== "string") { this._fail("Invalid frames: each frame needs a name"); return; }
        if (f.source && Array.isArray(f.source.lines) && f.source.lines.length > 500) { this._fail("Invalid frame source: too many lines"); return; }
      }
      const root = document.createElement("div");
      root.className = "viz-widget-surface";
      const head = document.createElement("div");
      head.className = "viz-widget-head";
      const h3 = document.createElement("h3");
      h3.textContent = this.getAttribute("title") || langText("錯誤堆疊","错误堆栈","Error stack trace");
      head.append(h3);
      const desc = this.getAttribute("description");
      if (desc) { const s = document.createElement("span"); s.className = "text-small text-muted"; s.textContent = desc; head.append(s); }
      const count=frames.filter(f=>f.kind==="runtime").length+causes.reduce((v,x)=>v+(Array.isArray(x?.frames)?x.frames.filter(f=>f?.kind==="runtime").length:0),0);
      if(count){
        const button=document.createElement("button");
        button.type="button";button.className="btn btn-sm";button.dataset.runtimeToggle="";
        const text=this._state.hideRuntime?langText("顯示","显示","Show"):langText("隱藏","隐藏","Hide");
        button.textContent=text+" "+(this.getAttribute("runtime-label")||langText("外部框架","外部框架","runtime"))+" ("+count+")";
        head.append(button);
      }
      root.append(head);
      if (err) root.insertAdjacentHTML("beforeend", this._errorLine(err));
      root.insertAdjacentHTML("beforeend", this._renderFrames(err, frames, "main"));
      for (const [ci, cause] of causes.entries()) {
        const c = cause instanceof Error ? { name: cause.name, message: cause.message, stack: cause.stack } : cause || {};
        const sec = document.createElement("div");
        sec.className = "st-cause";
        sec.innerHTML = `<h4>${langText("原因","原因","Caused by")}</h4>` + this._errorLine(c) + this._renderFrames(c, c.frames || [], "cause" + ci);
        root.append(sec);
      }
      this.replaceChildren(root);
    }
  }
  if (!customElements.get("viz-stack-trace")) customElements.define("viz-stack-trace", VizStackTrace);
  /* @viz-feature:stack:end */

  /* @viz-feature:vizcharts:start */
  // ---------------------------------------------------------------- VizCharts (optional ECharts helper)
  const VizCharts = (() => {
    let probe = null;
    // render.py supplies the pinned browser build before any authored code runs.
    const load = async () => {
      if (!globalThis.echarts?.init) throw new Error("ECharts is not embedded. Render with --lib echarts.");
      return globalThis.echarts;
    };
    const resolve = token => {
      if (!probe) {
        probe = document.createElement("span");
        probe.setAttribute("aria-hidden", "true");
        probe.style.cssText = "position:absolute;width:0;height:0;overflow:hidden;visibility:hidden;pointer-events:none;transition:none!important";
        document.body.append(probe);
      }
      probe.style.color = `var(${token})`;
      const value = getComputedStyle(probe).color;
      return value && value !== `var(${token})` ? value : token;
    };
    const tokens = () => ({
      background: resolve("--background"),
      card: resolve("--card"),
      ink: resolve("--foreground"),
      red: resolve("--red"),
      muted: resolve("--muted-foreground"),
      border: resolve("--border-strong"),
      ring: resolve("--ring"),
      series: [1, 2, 3, 4, 5, 6].map(i => resolve(`--viz-series-${i}`)),
      font: getComputedStyle(document.body).fontFamily || "'Open Sans','Noto Sans CJK SC',system-ui,sans-serif",
    });
    const isObj = v => v != null && typeof v === "object" && !Array.isArray(v);
    const merge = (base, extra) => {
      if (extra === undefined) return base;
      if (!isObj(base) || !isObj(extra)) return extra;
      const out = { ...base };
      for (const key of Object.keys(extra)) out[key] = merge(base[key], extra[key]);
      return out;
    };
    const buildOption = (option, tk) => {
      const seriesList = Array.isArray(option?.series) ? option.series : [];
      const singlePie = seriesList.length === 1 && seriesList[0]?.type === "pie";
      const showLegend = option?.legend?.show ?? (seriesList.length > 1 && !singlePie);
      const axis = {
        axisLine: { show: true, lineStyle: { color: tk.border } },
        axisTick: { show: false },
        axisLabel: { color: tk.muted, fontSize: 13 },
        nameTextStyle: { color: tk.muted, fontSize: 13 },
        splitLine: { lineStyle: { color: tk.border, type: "dashed", opacity: 0.8 } },
        splitArea: { show: false },
      };
      const base = {
        color: tk.series,
        animation: !globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
        animationDuration: 280,
        animationDurationUpdate: 180,
        animationEasingUpdate: "cubicOut",
        textStyle: { fontFamily: tk.font, color: tk.ink, fontSize: 12 },
        tooltip: {
          confine: true, backgroundColor: tk.card, borderColor: tk.border, borderWidth: 1,
          textStyle: { color: tk.ink, fontSize: 12 },
          extraCssText: "box-shadow:0 4px 14px rgb(0 0 0 / 12%);border-radius:8px;padding:8px 10px;",
        },
        legend: { show: showLegend, ...(option?.legend?.bottom == null ? { top: 0 } : {}), textStyle: { color: tk.ink, fontSize: 13 }, itemWidth: 9, itemHeight: 9, icon: "circle" },
        grid: { left: 8, right: 16, top: 44, bottom: 6, containLabel: true },
      };
      if (option && (option.xAxis !== undefined || option.yAxis !== undefined)) {
        base.xAxis = axis;
        base.yAxis = axis;
      }
      return merge(base, option || {});
    };
    const controllers = new WeakMap();
    const mount = async (el, option, opts = {}) => {
      if (!el) throw new Error("VizCharts.mount: 找不到容器元素");
      const echarts = await load();
      let ctrl = controllers.get(el);
      if (!ctrl) {
        ctrl = { option, renderer: opts.renderer || "canvas", inst: null, ro: null, onTheme: null, disposed: false };
        ctrl.render = () => {
          if (ctrl.disposed || !el.isConnected) return;
          if (!ctrl.inst || ctrl.inst.isDisposed?.()) {
            ctrl.inst = echarts.getInstanceByDom(el) ?? echarts.init(el, null, { renderer: ctrl.renderer });
          }
          ctrl.inst.setOption(buildOption(ctrl.option, tokens()), { notMerge: true });
        };
        ctrl.onTheme = () => ctrl.render();
        ctrl.render();
        if (typeof ResizeObserver !== "undefined") {
          ctrl.ro = new ResizeObserver(() => { if (!ctrl.disposed) ctrl.inst?.resize(); });
          ctrl.ro.observe(el);
        }
        document.addEventListener("viz-theme-change", ctrl.onTheme);
        controllers.set(el, ctrl);
      } else {
        ctrl.option = option;
        ctrl.render();
      }
      return {
        get instance() { return ctrl.inst; },
        get element() { return el; },
        update(next) { ctrl.option = next; if (!ctrl.disposed) ctrl.render(); return this; },
        resize() { ctrl.inst?.resize(); return this; },
        dispose() {
          if (ctrl.disposed) return;
          ctrl.disposed = true;
          ctrl.ro?.disconnect();
          document.removeEventListener("viz-theme-change", ctrl.onTheme);
          ctrl.inst?.dispose();
          controllers.delete(el);
        },
      };
    };
    const fmt = {
      number: (n, digits = 0) => Number.isFinite(n)
        ? new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(n) : "—",
      compact: n => Number.isFinite(n)
        ? new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 }).format(n) : "—",
      currency: (n, digits = 0) => Number.isFinite(n)
        ? new Intl.NumberFormat("zh-CN", { style: "currency", currency: "CNY", maximumFractionDigits: digits }).format(n) : "—",
      percent: (n, digits = 1) => Number.isFinite(n) ? (n * 100).toFixed(digits) + "%" : "—",
      signedPercent: (n, digits = 1) => Number.isFinite(n) ? `${n > 0 ? "+" : ""}${(n * 100).toFixed(digits)}%` : "—",
    };
    return { load, mount, tokens, fmt, version: "6.1.0" };
  })();
  globalThis.VizCharts = VizCharts;
  /* @viz-feature:vizcharts:end */

  // ---------------------------------------------------------------- annotations
  function initAnnotations() {
    const tr = (t, s, e) => langText(t, s, e);
    const storageKey = "visualize:annotations:" + location.pathname + location.search;
    const SKIP = ".viz-theme-bar,.viz-tweaks-root,.viz-note-panel,.viz-note-layer,.viz-annot-overlay,.viz-note-composer,.viz-annot-bar,dialog";
    const make = (tag, cls, text) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text != null) node.textContent = text;
      return node;
    };
    const normalize = source => {
      const list = Array.isArray(source) ? source : Array.isArray(source?.annotations) ? source.annotations : [];
      const out = [];
      let next = 1;
      for (const raw of list) {
        if (!raw || typeof raw !== "object") continue;
        const note = typeof raw.note === "string" ? raw.note.trim() : "";
        if (!note) continue;
        const label = typeof raw.label === "string" ? raw.label.trim() : "";
        let item;
        if (raw.kind === "box") {
          const r = raw.rect;
          if (!r || !["x", "y", "w", "h"].every(k => Number.isFinite(+r[k])) || +r.w <= 0 || +r.h <= 0) continue;
          item = { kind: "box", note, label, rect: { x: +r.x, y: +r.y, w: +r.w, h: +r.h } };
        } else if (raw.kind === "element" && typeof raw.selector === "string" && raw.selector.trim()) {
          const fx = Number.isFinite(+raw.fx) ? Math.max(0, Math.min(1, +raw.fx)) : .5;
          const fy = Number.isFinite(+raw.fy) ? Math.max(0, Math.min(1, +raw.fy)) : .5;
          item = { kind: "element", note, label, selector: raw.selector, surface: raw.surface === "chart" ? "chart" : "element", fx, fy,
            x: Number.isFinite(+raw.x) ? +raw.x : 0, y: Number.isFinite(+raw.y) ? +raw.y : 0 };
        } else continue;
        item.id = Number.isInteger(raw.id) && raw.id >= 1 ? raw.id : next;
        next = Math.max(next, item.id + 1);
        out.push(item);
      }
      const seen = new Set();
      for (const item of out) {
        if (seen.has(item.id)) item.id = next++;
        seen.add(item.id);
      }
      return out;
    };
    let memory = [];
    let items = [];
    let active = false, editing = null, pending = null;
    let layer = null, overlay = null, hoverBox = null, draftBox = null, hintBar = null;
    let panel = null, listEl = null, statusEl = null, exportBtn = null, downloadBtn = null, clearBtn = null, fileInput = null, listButton = null;
    let composer = null, composerTitle = null, composerContext = null, composerArea = null, composerDelete = null;
    let button = null, countEl = null;
    let dragStart = null, dragging = false, raf = 0, observer = null;
    const load = () => {
      try {
        const raw = localStorage.getItem(storageKey);
        return raw ? normalize(JSON.parse(raw)) : [];
      } catch {
        return memory.slice();
      }
    };
    const save = () => {
      memory = items.slice();
      try {
        if (items.length) localStorage.setItem(storageKey, JSON.stringify(items));
        else localStorage.removeItem(storageKey);
      } catch {
        /* opaque origin or storage disabled: keep in memory */
      }
    };
    const nextId = () => items.reduce((max, item) => Math.max(max, item.id), 0) + 1;
    const cssEscape = value => globalThis.CSS?.escape ? CSS.escape(value) : String(value).replace(/[^a-zA-Z0-9_-]/g, c => "\\" + c);
    const selectorFor = target => {
      if (!(target instanceof Element)) return "";
      if (target.id) {
        const id = "#" + cssEscape(target.id);
        try { if (document.querySelectorAll(id).length === 1) return id; } catch { /* ignore */ }
      }
      const parts = [];
      let node = target;
      while (node && node.nodeType === 1 && node !== document.documentElement) {
        if (node.id) {
          const id = "#" + cssEscape(node.id);
          try {
            if (document.querySelectorAll(id).length === 1) { parts.unshift(id); break; }
          } catch { /* ignore */ }
        }
        let part = node.tagName.toLowerCase();
        const parent = node.parentElement;
        if (parent) {
          const siblings = [...parent.children].filter(child => child.tagName === node.tagName);
          if (siblings.length > 1) part += ":nth-of-type(" + (siblings.indexOf(node) + 1) + ")";
        }
        parts.unshift(part);
        node = parent;
      }
      return parts.join(" > ");
    };
    const findTarget = selector => {
      if (!selector) return null;
      try { return document.querySelector(selector); } catch { return null; }
    };
    const labelFor = target => {
      const tag = target.tagName.toLowerCase();
      if (target === document.body) return tr("頁面背景", "页面背景", "Page");
      if (target.matches?.("label")) {
        const control = target.control || target.querySelector("select,input,textarea");
        if (control) return labelFor(control);
      }
      if (tag === "svg" || tag === "canvas") {
        const host = target.closest(".vz-plot,.vf-plot,[role='img'],figure") || target;
        const aria = (host.getAttribute("aria-label") || target.getAttribute("aria-label") || "").trim();
        const generic = new Set(["圖表", "图表", "Chart", "圖示", "图示", "Diagram"]);
        if (aria && !generic.has(aria)) return aria.slice(0, 42);
        let heading = null;
        for (let node = target; node && !heading; node = node.parentElement) {
          heading = node.querySelector?.(":scope > header h1, :scope > header h2, :scope > header h3, :scope > h1, :scope > h2, :scope > h3") || null;
        }
        if (!heading) heading = document.querySelector("h1,h2,h3");
        const text = heading?.textContent?.replace(/\s+/g, " ").trim();
        const kind = target.closest(".vf-plot,.vz-plot") || tag === "canvas" ? tr("圖表", "图表", "Chart") : tr("圖示", "图示", "Diagram");
        return (text ? text.slice(0, 32) + " · " : "") + kind;
      }
      const clone = target.cloneNode(true);
      clone.querySelectorAll?.("select,option,textarea,input,button").forEach(node => node.remove());
      const raw = (target.getAttribute?.("aria-label") || target.getAttribute?.("title") || clone.textContent || "").replace(/\s+/g, " ").trim();
      if (/^h[1-6]$/.test(tag)) return tr("標題", "标题", "Heading") + "「" + raw.slice(0, 40) + "」";
      if (target.matches("button,[role='button']")) return tr("按鈕", "按钮", "Button") + "「" + (raw || tr("未命名", "未命名", "Unnamed")).slice(0, 32) + "」";
      if (target.matches("a")) return tr("連結", "链接", "Link") + "「" + (raw || target.getAttribute("href") || "").slice(0, 32) + "」";
      if (target.matches("input,select,textarea")) {
        const label = target.labels?.[0];
        const name = target.getAttribute("aria-label") || label?.querySelector("span")?.textContent || label?.firstChild?.textContent || target.getAttribute("placeholder") || target.name || target.type || tag;
        return tr("欄位", "字段", "Field") + "「" + String(name).replace(/\s+/g, " ").trim().slice(0, 32) + "」";
      }
      if (target.matches("th,td")) return tr("表格儲存格", "表格单元格", "Cell") + "「" + raw.slice(0, 32) + "」";
      if (target.matches(".panel,.card,.widget")) {
        const heading = target.querySelector("h1,h2,h3,h4");
        return tr("區塊", "区块", "Panel") + "「" + (heading?.textContent?.replace(/\s+/g, " ").trim() || raw).slice(0, 32) + "」";
      }
      return raw ? tag + "「" + raw.slice(0, 40) + "」" : tag;
    };
    const anchorAt = (target, x, y) => {
      const rect = target.getBoundingClientRect();
      const fx = rect.width > 0 ? Math.min(1, Math.max(0, (x - rect.left) / rect.width)) : .5;
      const fy = rect.height > 0 ? Math.min(1, Math.max(0, (y - rect.top) / rect.height)) : .5;
      const surface = target.matches("svg,canvas") || target.closest(".vf-plot,.vz-plot") ? "chart" : "element";
      return { kind: "element", label: labelFor(target), selector: selectorFor(target), surface,
        fx: +fx.toFixed(4), fy: +fy.toFixed(4), x: +(x + scrollX).toFixed(1), y: +(y + scrollY).toFixed(1) };
    };
    const upgradeItems = () => {
      let changed = false;
      for (const item of items) {
        if (item.kind !== "element") continue;
        const target = findTarget(item.selector);
        if (!target) continue;
        let actual = target;
        if (target.matches?.("label")) {
          const control = target.control || target.querySelector("select,input,textarea");
          if (control) {
            actual = control;
            const rect = control.getBoundingClientRect();
            if (rect.width > 0 && rect.height > 0) {
              item.fx = +Math.min(1, Math.max(0, (item.x - rect.left - scrollX) / rect.width)).toFixed(4);
              item.fy = +Math.min(1, Math.max(0, (item.y - rect.top - scrollY) / rect.height)).toFixed(4);
            }
            item.selector = selectorFor(control);
            changed = true;
          }
        }
        const label = labelFor(actual);
        if (label && label !== item.label) { item.label = label; changed = true; }
        const surface = actual.matches("svg,canvas") || actual.closest(".vf-plot,.vz-plot") ? "chart" : "element";
        if (surface !== item.surface) { item.surface = surface; changed = true; }
      }
      if (changed) save();
    };
    const targetPosition = item => {
      const target = findTarget(item.selector);
      if (target) {
        const rect = target.getBoundingClientRect();
        return { x: rect.left + scrollX + item.fx * rect.width, y: rect.top + scrollY + item.fy * rect.height, found: true };
      }
      return { x: item.x, y: item.y, found: false };
    };
    const describeAnnotation = item => {
      if (!item) return "";
      if (item.kind === "box") return tr("框選區域", "框选区域", "Selected area") + " · " + Math.round(item.rect.w) + "×" + Math.round(item.rect.h);
      const point = item.surface === "chart" ? " · x " + Math.round(item.fx * 100) + "% · y " + Math.round(item.fy * 100) + "%" : "";
      return (item.label || item.selector) + point;
    };
    const ensureLayer = () => {
      if (layer && layer.isConnected) return layer;
      layer = make("div", "viz-note-layer");
      layer.dataset.vizNoteLayer = "";
      document.body.append(layer);
      return layer;
    };
    const renderMarkers = () => {
      if (observer) observer.disconnect();
      ensureLayer();
      layer.replaceChildren();
      layer.setAttribute("aria-hidden", "false");
      items.forEach((item, index) => {
        const label = item.label || (item.kind === "box" ? tr("框選區域", "框选区域", "Selected area") : tr("元素", "元素", "Element"));
        const pin = make("button", "viz-note-pin", String(index + 1));
        pin.type = "button";
        pin.dataset.noteId = String(item.id);
        pin.tabIndex = 0;
        pin.setAttribute("aria-label", tr("批註", "批注", "Annotation") + " " + (index + 1) + " · " + label);
        pin.title = item.note;
        pin.addEventListener("click", event => {
          event.preventDefault();
          event.stopPropagation();
          if (composer && !composer.hidden) return;
          const rect = pin.getBoundingClientRect();
          openEditor(item, null, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
        });
        if (item.kind === "box") {
          const box = make("div", "viz-note-box");
          box.style.left = item.rect.x + "px";
          box.style.top = item.rect.y + "px";
          box.style.width = item.rect.w + "px";
          box.style.height = item.rect.h + "px";
          box.append(pin);
          layer.append(box);
        } else {
          const pos = targetPosition(item);
          pin.style.left = pos.x + "px";
          pin.style.top = pos.y + "px";
          layer.append(pin);
        }
      });
      if (observer) observer.observe(document.body, { childList: true, subtree: true });
    };
    const scheduleRender = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => { raf = 0; renderMarkers(); });
    };
    function closeOverlay() {
      if (overlay) { overlay.remove(); overlay = null; }
      if (hintBar) { hintBar.remove(); hintBar = null; listButton = null; }
      hoverBox = null;
      draftBox = null;
      dragStart = null;
      dragging = false;
    }
    const pickAt = (x, y) => {
      if (!overlay) return null;
      overlay.style.pointerEvents = "none";
      const stack = document.elementsFromPoint(x, y);
      overlay.style.pointerEvents = "";
      const raw = stack.find(node => node instanceof Element && !node.closest(SKIP));
      if (!raw) return null;
      const semantic = raw.closest("button,a,input,select,textarea,summary,th,td,h1,h2,h3,h4,h5,h6,[role='button'],[role='tab']");
      if (semantic) return semantic;
      const label = raw.closest("label");
      const control = label?.control || label?.querySelector("select,input,textarea");
      if (control) return control;
      const chart = raw.closest("svg,canvas");
      if (chart) return chart;
      return raw.closest("figure,.card,.panel,.widget,[role='img'],.viz-controls,dash-filters,dash-table") || raw;
    };
    const showHover = target => {
      if (!hoverBox) return;
      if (!target) { hoverBox.hidden = true; return; }
      const rect = target.getBoundingClientRect();
      hoverBox.hidden = false;
      hoverBox.style.left = rect.left + "px";
      hoverBox.style.top = rect.top + "px";
      hoverBox.style.width = Math.max(1, rect.width) + "px";
      hoverBox.style.height = Math.max(1, rect.height) + "px";
    };
    function createOverlay() {
      overlay = make("div", "viz-annot-overlay");
      overlay.dataset.vizAnnotOverlay = "";
      overlay.setAttribute("aria-hidden", "true");
      hoverBox = make("div", "viz-annot-hover");
      hoverBox.hidden = true;
      overlay.append(hoverBox);
      overlay.addEventListener("pointerdown", event => {
        if (event.button !== undefined && event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        if (composer && !composer.hidden) {
          if (!composerArea.value.trim()) closeComposer();
          return;
        }
        dragStart = { id: event.pointerId, x: event.clientX, y: event.clientY };
        dragging = false;
        showHover(null);
        try { overlay.setPointerCapture(event.pointerId); } catch { /* ignore */ }
      });
      overlay.addEventListener("pointermove", event => {
        if (!dragStart) {
          if (composer && !composer.hidden) { showHover(null); return; }
          if (event.pointerType === "mouse") showHover(pickAt(event.clientX, event.clientY));
          return;
        }
        const dx = event.clientX - dragStart.x, dy = event.clientY - dragStart.y;
        if (!dragging && Math.hypot(dx, dy) >= 6) {
          dragging = true;
          showHover(null);
          draftBox = make("div", "viz-annot-draft");
          overlay.append(draftBox);
        }
        if (dragging && draftBox) {
          draftBox.style.left = Math.min(event.clientX, dragStart.x) + "px";
          draftBox.style.top = Math.min(event.clientY, dragStart.y) + "px";
          draftBox.style.width = Math.abs(dx) + "px";
          draftBox.style.height = Math.abs(dy) + "px";
        }
      });
      const finish = event => {
        if (!dragStart) return;
        const start = dragStart;
        const wasDragging = dragging;
        dragStart = null;
        dragging = false;
        if (draftBox) { draftBox.remove(); draftBox = null; }
        const dx = event.clientX - start.x, dy = event.clientY - start.y;
        if (wasDragging && Math.abs(dx) >= 8 && Math.abs(dy) >= 8) {
          const rect = {
            x: +(Math.min(start.x, event.clientX) + scrollX).toFixed(1),
            y: +(Math.min(start.y, event.clientY) + scrollY).toFixed(1),
            w: +Math.abs(dx).toFixed(1), h: +Math.abs(dy).toFixed(1),
          };
          openEditor(null, { kind: "box", label: tr("框選區域", "框选区域", "Selected area"), rect },
            { x: Math.min(start.x, event.clientX), y: Math.min(start.y, event.clientY) });
        } else {
          const target = pickAt(event.clientX, event.clientY);
          if (target) openEditor(null, anchorAt(target, event.clientX, event.clientY), { x: event.clientX, y: event.clientY });
        }
      };
      overlay.addEventListener("pointerup", finish);
      overlay.addEventListener("pointercancel", () => {
        dragStart = null;
        dragging = false;
        if (draftBox) { draftBox.remove(); draftBox = null; }
      });
      overlay.addEventListener("pointerleave", () => { if (!dragStart) showHover(null); });
      document.body.append(overlay);
    }
    function ensureComposer() {
      if (composer) return composer;
      composer = make("form", "viz-note-composer");
      composer.hidden = true;
      composer.setAttribute("role", "dialog");
      composer.setAttribute("aria-label", tr("批註", "批注", "Annotation"));
      composerTitle = make("strong", "viz-note-composer-title");
      composerContext = make("div", "viz-note-context");
      composerArea = make("textarea");
      composerArea.maxLength = 4000;
      composerArea.spellcheck = false;
      composerArea.placeholder = tr("說明要怎麼修改…", "说明要怎么修改…", "Describe what to change…");
      composerArea.setAttribute("aria-label", tr("批註內容", "批注内容", "Note"));
      const actions = make("div", "viz-note-actions");
      composerDelete = make("button", "viz-note-delete", tr("刪除", "删除", "Delete"));
      composerDelete.type = "button";
      const spacer = make("span", "viz-note-spacer");
      const cancel = make("button", null, tr("取消", "取消", "Cancel"));
      cancel.type = "button";
      cancel.onclick = closeComposer;
      const saveButton = make("button", "primary", tr("儲存", "保存", "Save"));
      saveButton.type = "submit";
      actions.append(composerDelete, spacer, cancel, saveButton);
      composer.append(composerTitle, composerContext, composerArea, actions);
      composer.addEventListener("submit", event => {
        event.preventDefault();
        const note = composerArea.value.trim();
        if (!note) { composerArea.focus(); return; }
        if (editing) editing.note = note;
        else if (pending) { pending.id = nextId(); pending.note = note; items.push(pending); }
        else { closeComposer(); return; }
        editing = null;
        pending = null;
        save();
        renderMarkers();
        renderPanel();
        if (statusEl) statusEl.textContent = "";
        closeComposer();
      });
      composerDelete.addEventListener("click", () => {
        if (!editing) return;
        const id = editing.id;
        closeComposer();
        removeItem(id);
      });
      document.body.append(composer);
      return composer;
    }
    function closeComposer() {
      if (!composer) return;
      composer.hidden = true;
      editing = null;
      pending = null;
      composer.style.left = composer.style.top = "";
    }
    function placeComposer(anchor) {
      if (!composer) return;
      if (window.innerWidth <= 560) { composer.style.left = composer.style.top = ""; return; }
      const rect = composer.getBoundingClientRect();
      const width = rect.width || 300, height = rect.height || 180;
      const ax = anchor?.x ?? window.innerWidth / 2, ay = anchor?.y ?? 120;
      let left = ax + 16;
      if (left + width > window.innerWidth - 10) left = ax - width - 16;
      left = Math.max(10, Math.min(window.innerWidth - width - 10, left));
      let top = ay - 24;
      top = Math.max(10, Math.min(window.innerHeight - height - 10, top));
      composer.style.left = left + "px";
      composer.style.top = top + "px";
    }
    function openEditor(existing, draftItem, anchor) {
      ensureComposer();
      editing = existing || null;
      pending = existing ? null : draftItem;
      composerTitle.textContent = editing ? tr("編輯批註", "编辑批注", "Edit annotation") : tr("新增批註", "新增批注", "Add annotation");
      composerContext.textContent = describeAnnotation(editing || pending);
      composerArea.value = editing ? editing.note : "";
      composerDelete.hidden = !editing;
      composer.hidden = false;
      placeComposer(anchor);
      requestAnimationFrame(() => composerArea.focus());
    }
    function updateHintBar() {
      if (!listButton) return;
      listButton.textContent = tr("清單", "清单", "List") + (items.length ? " " + items.length : "");
    }
    function createHintBar() {
      hintBar = make("div", "viz-annot-bar");
      hintBar.dataset.vizAnnotBar = "";
      const text = make("span", "viz-annot-bar-text", tr("批註模式：點選元素或圖表點位，或拖曳框選區域", "批注模式：点选元素或图表点位，或拖拽框选区域", "Annotation mode: click an element or chart point, or drag to select an area"));
      listButton = make("button", "viz-annot-bar-btn", tr("清單", "清单", "List"));
      listButton.type = "button";
      listButton.dataset.vizAnnotList = "";
      listButton.onclick = () => togglePanel();
      const done = make("button", "viz-annot-bar-btn primary", tr("完成", "完成", "Done"));
      done.type = "button";
      done.onclick = () => setActive(false);
      hintBar.append(text, listButton, done);
      document.body.append(hintBar);
      updateHintBar();
    }
    function removeItem(id) {
      items = items.filter(item => item.id !== id);
      save();
      renderMarkers();
      renderPanel();
    }
    function renderPanel() {
      if (button && countEl) {
        countEl.textContent = items.length > 99 ? "99+" : String(items.length);
        countEl.hidden = !items.length;
        const name = tr("批註", "批注", "Annotations") + (items.length ? " (" + items.length + ")" : "");
        toolLabel(button, name);
      }
      updateHintBar();
      if (!panel || !listEl) return;
      listEl.replaceChildren();
      [exportBtn, downloadBtn, clearBtn].forEach(node => { if (node) node.disabled = !items.length; });
      if (!items.length) {
        listEl.append(make("li", "viz-note-empty", tr("尚無批註。點選頁面元素或拖曳框選區域開始。", "尚无批注。点选页面元素或拖拽框选区域开始。", "No annotations yet. Click an element or drag to select an area.")));
        return;
      }
      items.forEach((item, index) => {
        const li = make("li", "viz-note-item");
        const head = make("div", "viz-note-item-head");
        head.append(make("span", "viz-note-item-num", String(index + 1)),
          make("span", "viz-note-item-target", item.kind === "box" ? (item.label || tr("框選區域", "框选区域", "Selected area")) : (item.label || tr("元素", "元素", "Element"))));
        const text = make("p", "viz-note-item-text", item.note);
        const actions = make("div", "viz-note-item-actions");
        const edit = make("button", "viz-note-link", tr("編輯", "编辑", "Edit"));
        edit.type = "button";
        edit.onclick = event => openEditor(item, null, { x: event.clientX, y: event.clientY });
        const del = make("button", "viz-note-link", tr("刪除", "删除", "Delete"));
        del.type = "button";
        del.onclick = () => { removeItem(item.id); if (statusEl) statusEl.textContent = ""; };
        actions.append(edit, del);
        li.append(head, text, actions);
        listEl.append(li);
      });
    }
    function setStatus(text) {
      if (statusEl) statusEl.textContent = text || "";
    }
    function reportText() {
      const file = (location.pathname.split("/").pop() || "").replace(/%20/g, " ");
      const lines = ["# " + tr("批註", "批注", "Annotations") + " · " + (document.title || file || tr("頁面", "页面", "Page")), ""];
      if (file) lines.push("- " + tr("頁面", "页面", "Page") + ": `" + file + "`", "");
      items.forEach((item, index) => {
        const name = item.label || (item.kind === "box" ? tr("框選區域", "框选区域", "Selected area") : tr("元素", "元素", "Element"));
        const locator = item.kind === "box"
          ? tr("座標", "坐标", "Position") + " " + Math.round(item.rect.x) + ", " + Math.round(item.rect.y) + " · " + Math.round(item.rect.w) + "×" + Math.round(item.rect.h)
          : "`" + item.selector + "`" + (item.surface === "chart" ? " · x " + Math.round(item.fx * 100) + "% · y " + Math.round(item.fy * 100) + "%" : "");
        lines.push((index + 1) + ". **" + name + "** — " + locator);
        for (const line of String(item.note).split(/\r?\n/)) lines.push("   " + line);
        lines.push("");
      });
      return lines.join("\n").trimEnd() + "\n";
    }
    function exportAnnotations() {
      if (!items.length) return;
      draft(reportText(), { title: tr("匯出批註", "导出批注", "Export annotations") });
    }
    function downloadJSON() {
      if (!items.length) return;
      const payload = {
        version: 1,
        page: { title: document.title, file: (location.pathname.split("/").pop() || "").replace(/%20/g, " ") },
        exportedAt: new Date().toISOString(),
        annotations: items.map(item => ({ ...item })),
      };
      const base = (document.title || "annotations").replace(/[\\/:*?"<>|]+/g, "-").trim().slice(0, 48) || "annotations";
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = base + ".annotations.json";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatus(tr("已下載 JSON。", "已下载 JSON。", "JSON downloaded."));
    }
    const importJSON = async file => {
      try {
        const next = normalize(JSON.parse(await file.text()));
        if (!next.length) throw Error(tr("沒有可匯入的批註", "没有可导入的批注", "No annotations to import"));
        if (items.length && !confirm(tr("匯入會取代目前的批註，要繼續嗎？", "导入会取代目前的批注，要继续吗？", "Importing will replace the current annotations. Continue?"))) return;
        items = next;
        upgradeItems();
        save();
        renderMarkers();
        renderPanel();
        setStatus(tr("已匯入", "已导入", "Imported") + " " + items.length + tr(" 則批註", " 则批注", ""));
      } catch (error) {
        setStatus(tr("匯入失敗：", "导入失败：", "Import failed: ") + (error?.message || error));
      } finally {
        if (fileInput) fileInput.value = "";
      }
    };
    function ensurePanel() {
      if (panel) return panel;
      panel = make("aside", "viz-note-panel");
      panel.dataset.vizNotePanel = "";
      panel.hidden = true;
      panel.setAttribute("aria-label", tr("批註", "批注", "Annotations"));
      const head = make("div", "viz-note-head");
      const title = make("h2", null, tr("批註", "批注", "Annotations"));
      const close = make("button", "viz-note-close");
      close.type = "button";
      close.setAttribute("aria-label", tr("收起清單", "收起清单", "Hide list"));
      close.innerHTML = '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';
      close.addEventListener("click", () => togglePanel(false));
      head.append(title, close);
      const hint = make("p", "viz-note-hint", tr("點選頁面元素或拖曳框選區域可新增批註；收起清單不影響批註模式。", "点选页面元素或拖拽框选区域可新增批注；收起清单不影响批注模式。", "Click an element or drag to select an area to add a note. Hiding the list keeps annotation mode active."));
      listEl = make("ol", "viz-note-list");
      statusEl = make("div", "viz-note-status");
      statusEl.setAttribute("role", "status");
      const foot = make("div", "viz-note-foot");
      const addButton = (label, cls, handler) => {
        const node = make("button", cls, label);
        node.type = "button";
        node.addEventListener("click", handler);
        foot.append(node);
        return node;
      };
      exportBtn = addButton(tr("匯出批註", "导出批注", "Export"), "viz-note-btn primary", exportAnnotations);
      downloadBtn = addButton(tr("下載 JSON", "下载 JSON", "Download JSON"), "viz-note-btn", downloadJSON);
      const importBtn = addButton(tr("匯入 JSON", "导入 JSON", "Import JSON"), "viz-note-btn", () => fileInput?.click());
      clearBtn = addButton(tr("清除全部", "清除全部", "Clear all"), "viz-note-btn danger", () => {
        if (!items.length) return;
        if (!confirm(tr("清除全部批註？", "清除全部批注？", "Clear all annotations?"))) return;
        items = [];
        save();
        renderMarkers();
        renderPanel();
        setStatus("");
      });
      fileInput = make("input");
      fileInput.type = "file";
      fileInput.accept = "application/json,.json";
      fileInput.hidden = true;
      fileInput.dataset.vizNoteImport = "";
      fileInput.addEventListener("change", () => { const file = fileInput.files?.[0]; if (file) importJSON(file); });
      panel.append(head, hint, listEl, statusEl, foot, fileInput);
      document.body.append(panel);
      return panel;
    }
    function togglePanel(force) {
      ensurePanel();
      const open = force === undefined ? panel.hidden : !!force;
      panel.hidden = !open;
      if (open) renderPanel();
    }
    function setActive(next) {
      if (active === next) return;
      active = next;
      document.body.classList.toggle("viz-annotating", active);
      if (button) button.setAttribute("aria-pressed", String(active));
      if (active) {
        if (!overlay) createOverlay();
        if (!hintBar) createHintBar();
        renderPanel();
        renderMarkers();
        setStatus("");
      } else {
        closeComposer();
        closeOverlay();
        if (panel) panel.hidden = true;
        renderMarkers();
      }
    }
    // toolbar button
    let bar = document.querySelector(".viz-theme-bar");
    if (!bar) {
      bar = make("div", "viz-theme-bar");
      bar.dataset.vizThemeBar = "";
      document.body.prepend(bar);
    }
    if (!document.querySelector("[data-viz-annotate-toggle]")) {
      button = toolButton("viz-annot-toggle", () => setActive(!active));
      button.dataset.vizAnnotateToggle = "";
      button.setAttribute("aria-pressed", "false");
      button.innerHTML = toolIcon('<path d="M6 3.5h12a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-8L4 21v-4.3a3 3 0 0 1-1-2.2v-8a3 3 0 0 1 3-3Z"/><path d="M7.5 8.5h9m-9 4h5.5"/>');
      countEl = make("span", "viz-annot-count");
      countEl.setAttribute("aria-hidden", "true");
      button.append(countEl);
      bar.prepend(button);
    }
    observer = new MutationObserver(mutations => {
      if (!active && !items.length) return;
      if (mutations.some(m => !(m.target instanceof Element && m.target.closest(".viz-note-layer,.viz-note-panel,.viz-theme-bar,.viz-note-composer,.viz-annot-bar,dialog")))) scheduleRender();
    });
    observer.observe(document.body, { childList: true, subtree: true });
    items = load();
    upgradeItems();
    renderPanel();
    renderMarkers();
    window.addEventListener("resize", scheduleRender);
    window.addEventListener("load", scheduleRender);
    if (document.fonts?.ready) document.fonts.ready.then(() => scheduleRender());
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        if (document.querySelector("dialog[open]")) return;
        if (composer && !composer.hidden) { event.preventDefault(); closeComposer(); return; }
        if (active) setActive(false);
      } else if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && composer && !composer.hidden) {
        event.preventDefault();
        if (composer.requestSubmit) composer.requestSubmit();
        else composer.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      }
    });
  }

  // ---------------------------------------------------------------- boot
  const boot = () => {
    mountThemeToggle();
    initAnnotations();
    initTabs();
    for (const root of document.querySelectorAll(variantSelector)) initCarousel(root);
    /* @viz-feature:tweak:start */
    renderTweaks();
    /* @viz-feature:tweak:end */
    /* @viz-feature:icons:start */
    scanIcons();
    /* @viz-feature:icons:end */
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();

  const observer = new MutationObserver(mutations => {
    for (const m of mutations) {
      if (m.type === "childList") {
        for (const node of m.addedNodes) {
          if (!(node instanceof Element)) continue;
          if (node.matches(variantSelector)) initCarousel(node);
          node.querySelectorAll(variantSelector).forEach(initCarousel);
          /* @viz-feature:icons:start */
          if (node.matches?.("[data-lucide]") || node.querySelector?.("[data-lucide]")) { scanIcons(); break; }
          /* @viz-feature:icons:end */
        }
      }
    }
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
