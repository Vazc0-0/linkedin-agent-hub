// Profile editor: one card per LinkedIn section, autosave, live hints, AI suggestions
// and references. Section structure and limits come from app/services/profile.py.
(() => {
  const boot = JSON.parse(document.getElementById("boot").textContent);
  const SECTIONS = boot.sections;
  const SPEC = Object.fromEntries(SECTIONS.map((s) => [s.key, s]));
  const data = boot.data;
  const KEYWORDS = boot.keywords;
  const AI = new Set(["headline", "about", "experience", "education", "skills", "projects",
    "certifications", "featured", "languages", "custom_url", "open_to_work"]);
  const WEIGHT = { headline: 3, about: 3, experience: 3, skills: 2, projects: 2 };
  const WEAK = ["apaixonado por", "responsável por", "proativo", "proatividade", "trabalho em equipe",
    "busco oportunidade", "em busca de oportunidade", "em busca de uma oportunidade", "dinâmico",
    "esforçado", "sonhador", "passionate about", "responsible for", "team player", "hard working",
    "hardworking", "guru", "ninja", "rockstar", "self-starter"];
  const VERBS = ["desenvolvi", "implementei", "automatizei", "criei", "construi", "integrei",
    "projetei", "liderei", "otimizei", "reduzi", "aumentei", "migrei", "entreguei", "configurei",
    "documentei", "apoiei", "ensinei", "mantive", "analisei", "modelei", "publiquei", "lancei",
    "refatorei", "testei", "coordenei", "resolvi", "instalei", "estruturei", "conduzi", "monitorei",
    "padronizei", "treinei", "orientei", "desenhei", "elaborei", "programei", "built", "developed",
    "implemented", "automated", "created", "designed", "led", "reduced", "improved", "migrated",
    "delivered", "shipped", "integrated", "taught", "maintained", "configured"];

  let current = SECTIONS[0].key;
  let refs = { links: [], benchmark: null, notes: [] };
  const saveTimers = {};

  // ---------- helpers ----------

  function h(tag, attrs = {}, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "value") el.value = v;
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, v);
    }
    // Icon-only buttons still need an accessible name.
    if (attrs.title && !attrs["aria-label"]) el.setAttribute("aria-label", attrs.title);
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      el.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return el;
  }

  // One line-icon set (lucide-style paths), 16px, 1.5 stroke, in the text colour.
  const ICONS = {
    up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    down: '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    external: '<path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    pin: '<path d="M12 17v5M9 10.8a2 2 0 0 1-1.1 1.8l-1.8.9A2 2 0 0 0 5 15.2V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.8a2 2 0 0 0-1.1-1.7l-1.8-.9A2 2 0 0 1 15 10.8V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
  };

  function icon(name, filled) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({
      viewBox: "0 0 24 24", width: 16, height: 16, fill: filled ? "currentColor" : "none",
      stroke: "currentColor", "stroke-width": 1.5, "stroke-linecap": "round", "stroke-linejoin": "round",
      "aria-hidden": "true", class: "ico",
    })) svg.setAttribute(k, v);
    svg.innerHTML = ICONS[name];
    return svg;
  }

  const plain = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

  async function api(method, url, body, form) {
    const opts = { method, headers: {} };
    if (form) opts.body = body;
    else if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = Array.isArray(json.detail) ? "Dados inválidos (texto longo demais?)." : json.detail;
      throw new Error(json.error || detail || `Erro ${res.status}`);
    }
    return json;
  }

  let toastTimer;
  function toast(msg, error) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.className = "toast" + (error ? " toast-error" : "");
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (t.hidden = true), error ? 7000 : 3500);
  }

  async function busy(title, fn) {
    window.hubBusy(true, title);
    try {
      return await fn();
    } finally {
      window.hubBusy(false);
    }
  }

  function blank(key) {
    const spec = SPEC[key];
    return Object.fromEntries(spec.fields.map((f) => [f.name, f.type === "bool" ? false : ""]));
  }

  function fit(ta) {
    ta.style.height = "auto";
    ta.style.height = ta.scrollHeight + 4 + "px";
  }

  // ---------- text (same format as profile.to_text on the server) ----------

  function entryText(key, e) {
    const fields = SPEC[key].fields;
    const head = fields.filter((f) => f.type !== "bool" && !f.multiline && e[f.name]).map((f) => e[f.name]).join(" · ");
    const body = fields.filter((f) => f.multiline && e[f.name]).map((f) => e[f.name]).join("\n");
    return [head, body].filter(Boolean).join("\n");
  }

  function sectionText(key) {
    const spec = SPEC[key];
    const d = data[key];
    if (spec.kind === "text") return d || "";
    if (spec.kind === "skills") return d.map((s) => s.name + (s.pinned ? " (fixada)" : "")).join(", ");
    if (spec.kind === "list") return d.map((e) => entryText(key, e)).join("\n\n");
    if (spec.kind === "form") return spec.fields.filter((f) => d[f.name]).map((f) => `${f.label}: ${d[f.name]}`).join("\n");
    return spec.items.map(([k, label]) => `[${d[k] ? "x" : " "}] ${label}`).join("\n");
  }

  // ---------- live quality hints (no LLM) ----------

  const found = (text) => KEYWORDS.filter((k) => plain(text).includes(plain(k)));
  const weakIn = (text) => WEAK.filter((w) => plain(text).includes(plain(w)));

  function bulletStats(text) {
    const lines = text.split("\n").map((l) => l.trim().replace(/^[-•*▪–]\s*/, "")).filter((l) => l.length > 15);
    const verb = lines.filter((l) => VERBS.includes(plain(l.split(/\s+/)[0]).replace(/[^a-z]/g, "")));
    return { lines: lines.length, verbs: verb.length };
  }

  function analyze(key) {
    const d = data[key];
    const hints = [];
    const add = (level, text) => hints.push({ level, text });
    let score = 0;
    const spec = SPEC[key];

    if (key === "headline" || key === "about") {
      const text = d || "";
      if (!text.trim()) return { score: 0, hints: [{ level: "bad", text: "Seção vazia." }] };
      const [lo] = spec.ideal;
      const kw = found(text);
      const weak = weakIn(text);
      const len = text.length;
      score += len >= lo ? 40 : Math.round((len / lo) * 40);
      if (len < lo) add("warn", `${len} caracteres: perfis fortes usam pelo menos ${lo}.`);
      else add("ok", `Bom tamanho (${len} de ${spec.limit}).`);
      const need = key === "headline" ? 3 : 5;
      score += Math.min(kw.length / need, 1) * 40;
      if (kw.length < need) add("warn", `Palavras-chave: ${kw.join(", ") || "nenhuma"}. Inclua mais, como ${KEYWORDS.filter((k) => !kw.includes(k)).slice(0, 3).join(", ")}.`);
      else add("ok", `Palavras-chave encontradas: ${kw.join(", ")}.`);
      if (weak.length) add("bad", `Troque frases genéricas: “${weak.join("”, “")}”.`);
      else score += 10;
      if (key === "about") {
        if (text.split("\n").filter((l) => l.trim()).length >= 3) score += 5;
        else add("warn", "Quebre o texto em parágrafos curtos.");
        if (/contato|mensagem|fale comigo|conectar|e-?mail|github|portf[oó]lio|reach out|connect/i.test(text)) score += 5;
        else add("warn", "Feche com um convite: contato, GitHub ou portfólio.");
        const hook = text.slice(0, 280);
        if (!found(hook).length) add("warn", "As 3 primeiras linhas não dizem seu cargo-alvo nem a stack.");
      } else {
        score += 10;
        if (!/[|·•]/.test(text)) add("warn", "Separe cargo, especialidade e stack com “|”.");
      }
      return { score: Math.round(Math.min(score, 100)), hints };
    }

    if (key === "custom_url") {
      if (!d) return { score: 0, hints: [{ level: "bad", text: "Ainda usa a URL padrão com números." }] };
      score = 100;
      if (!/^[a-z0-9-]{3,100}$/.test(d)) { score = 30; add("bad", "Use só letras minúsculas, números e hífens."); }
      if (/\d{3,}/.test(d)) { score -= 30; add("warn", "Evite números longos: parece a URL padrão."); }
      if (d.length > 30) { score -= 20; add("warn", "Prefira uma URL curta, fácil de digitar."); }
      if (score === 100) add("ok", "URL limpa e fácil de compartilhar.");
      return { score: Math.max(score, 0), hints };
    }

    if (key === "skills") {
      if (!d.length) return { score: 0, hints: [{ level: "bad", text: "Nenhuma competência." }] };
      const pinned = d.filter((s) => s.pinned).length;
      const kw = found(d.map((s) => s.name).join(" | "));
      score += Math.min(d.length / 15, 1) * 40;
      if (d.length < 15) add("warn", `${d.length} competências: tenha pelo menos 15 (o limite é 100).`);
      else add("ok", `${d.length} competências.`);
      score += (pinned / 3) * 20;
      if (pinned < 3) add("warn", `Fixe 3 competências (${pinned}/3): as mais pedidas nas vagas-alvo.`);
      score += Math.min(kw.length / 5, 1) * 40;
      const missing = KEYWORDS.filter((k) => !kw.includes(k)).slice(0, 4);
      if (missing.length && kw.length < 5) add("warn", `Faltam palavras-chave: ${missing.join(", ")}.`);
      return { score: Math.round(score), hints };
    }

    if (key === "experience" || key === "projects" || key === "education") {
      if (!d.length) return { score: 0, hints: [{ level: "bad", text: "Nenhum item ainda." }] };
      const scores = d.map((e, i) => {
        let s = 0;
        const name = e[spec.title_field] || `Item ${i + 1}`;
        const desc = e.description || "";
        const required = spec.fields.filter((f) => !f.multiline && f.type === "text" && f.name !== "link").map((f) => f.name);
        const filled = required.filter((n) => (e[n] || "").trim()).length;
        s += (filled / required.length) * 30;
        if (filled < required.length) add("warn", `${name}: preencha todos os campos.`);
        if (key === "education") {
          s += desc.length > 40 ? 70 : 50;
          return s;
        }
        s += Math.min(desc.length / 300, 1) * 25;
        if (desc.length < 150) add("warn", `${name}: descrição curta (${desc.length} caracteres).`);
        const b = bulletStats(desc);
        s += b.lines ? (b.verbs / b.lines) * 20 : 0;
        if (b.lines && b.verbs / b.lines < 0.5) add("warn", `${name}: comece os bullets com verbos de ação (desenvolvi, automatizei…).`);
        const weak = weakIn(desc);
        if (weak.length) add("bad", `${name}: troque “${weak.join("”, “")}”.`);
        else s += 10;
        if (key === "experience") {
          if (e.confidential) s += 15;
          else if (/\d/.test(desc)) s += 15;
          else add("warn", `${name}: sem números. Se forem confidenciais, marque a opção no item.`);
        } else {
          s += (e.link ? 8 : 0) + (e.stack ? 7 : 0);
          if (!e.link) add("warn", `${name}: adicione o link (GitHub ou demo).`);
        }
        return s;
      });
      score = scores.reduce((a, b) => a + b, 0) / scores.length;
      if (key === "projects" && d.length < 2) { score *= 0.8; add("warn", "Tenha pelo menos 2 projetos com link."); }
      if (!hints.length) add("ok", "Itens completos e bem descritos.");
      return { score: Math.round(Math.min(score, 100)), hints };
    }

    if (key === "certifications" || key === "featured" || key === "languages") {
      if (!d.length) return { score: 0, hints: [{ level: "bad", text: "Nenhum item ainda." }] };
      const target = key === "featured" ? 2 : 1;
      score = Math.min(d.length / target, 1) * 60;
      const complete = d.filter((e) => spec.fields.every((f) => f.type === "bool" || (e[f.name] || "").trim())).length;
      score += (complete / d.length) * 40;
      if (complete < d.length) add("warn", "Complete todos os campos de cada item.");
      if (key === "featured" && d.length > 4) add("warn", "Mais de 4 itens dilui a atenção: fique com os melhores.");
      if (key === "featured" && d.length < 2) add("warn", "Fixe pelo menos 2 links (repositório, projeto ou post).");
      if (key === "languages" && !d.some((l) => /ingl|english/i.test(l.language))) add("warn", "Inclua o inglês, com o nível real.");
      if (!hints.length) add("ok", "Tudo preenchido.");
      return { score: Math.round(score), hints };
    }

    if (key === "open_to_work") {
      const filled = spec.fields.filter((f) => d[f.name]).length;
      score = Math.round((filled / spec.fields.length) * 100);
      if (!d.roles) add("warn", "Liste os cargos que recrutadores devem buscar.");
      if (d.visibility && d.visibility.startsWith("Todos")) add("ok", "O selo #OpenToWork fica visível para todos.");
      if (filled === spec.fields.length) add("ok", "Preferências completas.");
      return { score, hints };
    }

    // checklist
    const done = spec.items.filter(([k]) => d[k]).length;
    score = Math.round((done / spec.items.length) * 100);
    spec.items.filter(([k]) => !d[k]).slice(0, 2).forEach(([, label]) => add("warn", label));
    if (done === spec.items.length) add("ok", "Foto e capa prontas.");
    return { score, hints };
  }

  function level(score) {
    return score >= 75 ? "good" : score >= 45 ? "mid" : score > 0 ? "low" : "none";
  }

  function refreshScores() {
    let total = 0;
    let weights = 0;
    for (const s of SECTIONS) {
      const { score } = analyze(s.key);
      const w = WEIGHT[s.key] || 1;
      total += score * w;
      weights += w;
      const dot = document.querySelector(`[data-dot="${s.key}"]`);
      if (dot) dot.className = "dot " + level(score);
      const bar = document.querySelector(`[data-bar="${s.key}"]`);
      if (bar) {
        bar.style.width = score + "%";
        bar.className = "bar-fill " + level(score);
      }
      const num = document.querySelector(`[data-score="${s.key}"]`);
      if (num) num.textContent = score;
    }
    const overall = Math.round(total / weights);
    document.getElementById("overall-score").textContent = overall;
    document.getElementById("overall-ring").className = "ring " + level(overall);
    document.getElementById("overall-ring").style.setProperty("--p", overall);
    renderTips();
  }

  // ---------- saving ----------

  function setStatus(key, text, cls) {
    const el = document.querySelector(`[data-status="${key}"]`);
    if (el) {
      el.textContent = text;
      el.className = "save-status " + (cls || "");
    }
  }

  function changed(key) {
    refreshScores();
    setStatus(key, "Editando…");
    clearTimeout(saveTimers[key]);
    saveTimers[key] = setTimeout(() => save(key), 700);
  }

  async function save(key) {
    setStatus(key, "Salvando…");
    try {
      await api("PUT", `/api/profile/${key}`, { data: data[key] });
      setStatus(key, "Salvo", "saved");
    } catch (err) {
      setStatus(key, err.message, "error");
    }
  }

  // ---------- rendering ----------

  function counter(value, limit) {
    const el = h("small", { class: "counter" });
    const update = (v) => {
      el.textContent = `${v.length} / ${limit}`;
      el.classList.toggle("over", v.length > limit);
      el.style.setProperty("--fill", Math.min(100, (v.length / limit) * 100) + "%");
    };
    update(value || "");
    return { el, update };
  }

  function textInput(value, limit, multiline, onInput, attrs = {}) {
    const c = counter(value, limit);
    const input = multiline
      ? h("textarea", { rows: 3, maxlength: limit, ...attrs })
      : h("input", { maxlength: limit, ...attrs });
    input.value = value || "";
    input.addEventListener("input", () => {
      c.update(input.value);
      if (multiline) fit(input);
      onInput(input.value);
    });
    if (multiline) requestAnimationFrame(() => fit(input));
    return h("div", { class: "field" }, input, c.el);
  }

  function renderBody(key) {
    const spec = SPEC[key];
    const body = document.querySelector(`[data-body="${key}"]`);
    body.replaceChildren();
    if (spec.kind === "text") {
      const field = textInput(data[key], spec.limit, key === "about", (v) => {
        data[key] = key === "custom_url" ? v.trim() : v;
        changed(key);
      }, { placeholder: key === "custom_url" ? "seu-nome" : "", "aria-label": spec.label });
      if (key === "headline") field.querySelector("input").classList.add("big");
      body.append(spec.prefix ? h("div", { class: "prefixed" }, h("span", {}, spec.prefix), field) : field);
    } else if (spec.kind === "skills") {
      body.append(renderSkills(key));
    } else if (spec.kind === "list") {
      data[key].forEach((entry, i) => body.append(renderEntry(key, entry, i)));
      body.append(h("button", {
        type: "button", class: "btn ghost add", onclick: () => {
          data[key].push(blank(key));
          renderBody(key);
          changed(key);
          body.querySelectorAll(".entry")[data[key].length - 1]?.querySelector("input")?.focus();
        },
      }, icon("plus"), "Adicionar"));
    } else if (spec.kind === "form") {
      body.append(h("div", { class: "grid2" }, spec.fields.map((f) => renderField(key, data[key], f))));
    } else {
      body.append(h("div", { class: "checklist" }, spec.items.map(([k, label]) => {
        const box = h("input", { type: "checkbox", checked: !!data[key][k] });
        box.addEventListener("change", () => {
          data[key][k] = box.checked;
          changed(key);
        });
        return h("label", { class: "check" }, box, label);
      })));
    }
  }

  function renderField(key, obj, f, entryIndex) {
    if (f.type === "bool") {
      const box = h("input", { type: "checkbox", checked: !!obj[f.name] });
      box.addEventListener("change", () => {
        obj[f.name] = box.checked;
        changed(key);
      });
      return h("label", { class: "check" }, box, f.label);
    }
    if (f.type === "select") {
      const sel = h("select", {}, f.options.map((o) => h("option", { value: o, selected: obj[f.name] === o }, o || "—")));
      sel.addEventListener("change", () => {
        obj[f.name] = sel.value;
        changed(key);
      });
      return h("label", {}, f.label, sel);
    }
    const field = textInput(obj[f.name], f.limit, f.multiline, (v) => {
      obj[f.name] = v;
      if (f.name === SPEC[key].title_field) {
        const t = document.querySelector(`[data-entry-title="${key}-${entryIndex}"]`);
        if (t) t.textContent = v || "Novo item";
      }
      changed(key);
    });
    const label = h("label", { class: f.multiline ? "full" : "" }, f.label, field);
    if (f.ai && entryIndex !== undefined) {
      label.append(h("span", { class: "ai-row" },
        h("button", {
          type: "button", class: "btn ghost small", onclick: () => suggest(key, entryIndex, f.name),
        }, "Sugerir com IA"),
        h("button", {
          type: "button", class: "btn ghost small", onclick: () => openWorkbench(key, entryIndex, f.name),
        }, "Avaliar / ajustar com IA")));
    }
    return label;
  }

  function renderEntry(key, entry, i) {
    const spec = SPEC[key];
    const list = data[key];
    const title = entry[spec.title_field] || "Novo item";
    const move = (delta) => {
      const j = i + delta;
      if (j < 0 || j >= list.length) return;
      [list[i], list[j]] = [list[j], list[i]];
      renderBody(key);
      changed(key);
    };
    return h("div", { class: "entry" },
      h("div", { class: "entry-head" },
        h("b", { "data-entry-title": `${key}-${i}` }, title),
        h("span", { class: "entry-tools" },
          h("button", { type: "button", class: "icon", title: "Subir", onclick: () => move(-1) }, icon("up")),
          h("button", { type: "button", class: "icon", title: "Descer", onclick: () => move(1) }, icon("down")),
          h("button", {
            type: "button", class: "icon danger", title: "Remover", onclick: () => {
              if (!confirm(`Remover “${title}”?`)) return;
              list.splice(i, 1);
              renderBody(key);
              changed(key);
            },
          }, icon("x")))),
      h("div", { class: "grid2" }, spec.fields.map((f) => renderField(key, entry, f, i))),
      h("div", { class: "suggestion-slot", "data-slot": `${key}-${i}` }));
  }

  function renderSkills(key) {
    const spec = SPEC[key];
    const list = data[key];
    const wrap = h("div", {});
    const chips = h("div", { class: "chips" });
    const info = h("p", { class: "muted" });
    const draw = () => {
      chips.replaceChildren(...list.map((s, i) => h("span", { class: "chip" + (s.pinned ? " pinned" : "") },
        h("button", {
          type: "button", class: "pin", title: s.pinned ? "Desafixar" : "Fixar no topo", onclick: () => {
            if (!s.pinned && list.filter((x) => x.pinned).length >= spec.max_pinned) {
              toast(`Fixe no máximo ${spec.max_pinned} competências.`, true);
              return;
            }
            s.pinned = !s.pinned;
            draw();
            changed(key);
          },
        }, icon("pin", s.pinned)),
        s.name,
        h("button", {
          type: "button", class: "icon", title: "Subir", onclick: () => {
            if (!i) return;
            [list[i - 1], list[i]] = [list[i], list[i - 1]];
            draw();
            changed(key);
          },
        }, icon("up")),
        h("button", {
          type: "button", class: "icon danger", title: "Remover", onclick: () => {
            list.splice(i, 1);
            draw();
            changed(key);
          },
        }, icon("x")))));
      info.textContent = `${list.length} / ${spec.max_items} competências · ${list.filter((s) => s.pinned).length} / ${spec.max_pinned} fixadas`;
    };
    const input = h("input", { placeholder: "Digite uma competência e aperte Enter (ou cole uma lista separada por vírgulas)" });
    input.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== ",") return;
      e.preventDefault();
      addSkills(input.value);
      input.value = "";
    });
    input.addEventListener("paste", (e) => {
      const text = e.clipboardData.getData("text");
      if (!/[,\n]/.test(text)) return;
      e.preventDefault();
      addSkills(text);
    });
    const addSkills = (text) => {
      const have = new Set(list.map((s) => plain(s.name)));
      for (const name of text.split(/[,\n•·|]/).map((n) => n.trim()).filter(Boolean)) {
        if (list.length >= spec.max_items) break;
        if (have.has(plain(name))) continue;
        list.push({ name: name.slice(0, 80), pinned: false });
        have.add(plain(name));
      }
      draw();
      changed(key);
    };
    wrap.addSkills = addSkills;
    draw();
    wrap.append(chips, input, info);
    return wrap;
  }

  function renderSections() {
    const root = document.getElementById("sections");
    root.replaceChildren();
    const nav = document.getElementById("section-nav");
    nav.replaceChildren();
    for (const spec of SECTIONS) {
      const key = spec.key;
      nav.append(h("a", {
        href: `#sec-${key}`, "data-nav": key, onclick: () => focusSection(key),
      }, h("span", { class: "dot none", "data-dot": key }), spec.label));
      const card = h("article", { class: "card psection", id: `sec-${key}`, "data-section": key },
        h("header", {},
          h("h2", {}, spec.label),
          h("span", { class: "sec-score" }, h("span", { "data-score": key }, "0"), "/100"),
          h("span", { class: "save-status", "data-status": key }),
          h("span", { class: "sec-tools" },
            AI.has(key) && h("button", { type: "button", class: "btn ghost small", onclick: () => suggest(key) }, "Sugerir com IA"),
            AI.has(key) && h("button", { type: "button", class: "btn ghost small", onclick: () => openWorkbench(key) }, "Avaliar / ajustar com IA"),
            h("button", {
              type: "button", class: "btn ghost small", onclick: async (e) => {
                await navigator.clipboard.writeText(sectionText(key));
                e.target.textContent = "Copiado";
                setTimeout(() => (e.target.textContent = "Copiar"), 1500);
              },
            }, "Copiar"),
            h("a", { class: "btn ghost small", href: spec.edit_url, target: "_blank", rel: "noopener" }, "Editar no LinkedIn", icon("external")))),
        h("div", { class: "bar" }, h("div", { class: "bar-fill none", "data-bar": key })),
        h("p", { class: "muted" }, spec.help),
        h("div", { "data-body": key }),
        h("div", { class: "suggestion-slot", "data-slot": key }));
      card.addEventListener("focusin", () => focusSection(key, true));
      card.addEventListener("click", () => focusSection(key, true));
      root.append(card);
      renderBody(key);
    }
    root.append(renderReferencesCard());
    nav.append(h("a", { href: "#sec-references" }, h("span", { class: "dot ref" }), "Referências"));
    refreshScores();
  }

  function focusSection(key, fromCard) {
    if (current === key && fromCard) return;
    current = key;
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === key));
    renderTips();
  }

  // ---------- tips panel ----------

  function renderTips() {
    const spec = SPEC[current];
    if (!spec) return;
    const { score, hints } = analyze(current);
    document.getElementById("tips-title").textContent = `Dicas · ${spec.label}`;
    document.getElementById("tips-sub").textContent = `Nota desta seção: ${score}/100`;
    document.getElementById("tips-hints").replaceChildren(...hints.map((x) => h("li", { class: x.level }, x.text)));

    const bench = document.getElementById("tips-bench");
    bench.replaceChildren();
    const b = refs.benchmark && refs.benchmark.sections.find((s) => s.section === current);
    if (b) {
      bench.append(h("h3", {}, "O que perfis fortes têm"),
        h("ul", { class: "plain" }, b.patterns.map((p) => h("li", {}, p))),
        b.illustrative_example && h("div", { class: "example" },
          h("span", { class: "tag" }, "Exemplo ilustrativo"), b.illustrative_example));
    } else if (!refs.benchmark) {
      bench.append(h("p", { class: "muted" }, "Gere o benchmark em Referências para ver aqui o que perfis fortes têm nesta seção."));
    }

    const box = document.getElementById("tips-refs");
    box.replaceChildren();
    const items = refs.notes.flatMap((n) => n.patterns.filter((p) => p.section === current).map((p) => ({ ...p, label: n.label })));
    if (items.length) {
      box.append(h("h3", {}, "Das suas referências"),
        h("ul", { class: "plain" }, items.map((p) => h("li", {},
          h("b", {}, p.label + ": "), p.pattern, h("br"), h("span", { class: "muted" }, "Como aplicar: " + p.how_to_apply)))));
    }
  }

  // ---------- AI suggestions ----------

  async function suggest(key, entryIndex, fieldName) {
    const isEntry = entryIndex !== undefined;
    const entry = isEntry ? data[key][entryIndex] : null;
    const text = isEntry ? entryText(key, entry) : sectionText(key);
    let result;
    try {
      result = await busy(`Sugerindo ${SPEC[key].label.toLowerCase()}…`, () =>
        api("POST", `/api/profile/${key}/suggest`, { text, entry: isEntry, confidential: !!(entry && entry.confidential) }));
    } catch (err) {
      toast(err.message, true);
      return;
    }
    const slot = document.querySelector(`[data-slot="${isEntry ? `${key}-${entryIndex}` : key}"]`);
    const proposed = h("textarea", { rows: 6 });
    proposed.value = result.proposed_text;
    const canUse = isEntry || ["text", "skills"].includes(SPEC[key].kind);
    const use = () => {
      const value = proposed.value;
      if (isEntry) {
        const f = SPEC[key].fields.find((x) => x.name === fieldName);
        entry[fieldName] = value.slice(0, f.limit);
        if (value.length > f.limit) toast(`A sugestão passou de ${f.limit} caracteres e foi cortada.`, true);
        renderBody(key);
      } else if (SPEC[key].kind === "skills") {
        const pinned = new Set(data[key].filter((s) => s.pinned).map((s) => plain(s.name)));
        const names = value.split(/[,\n•·|]/).map((n) => n.replace(/\(fixada\)/i, "").trim()).filter(Boolean);
        data[key] = [...new Set(names)].slice(0, 100).map((n) => ({ name: n.slice(0, 80), pinned: false }));
        data[key].forEach((s) => (s.pinned = pinned.has(plain(s.name))));
        renderBody(key);
      } else {
        data[key] = value.slice(0, SPEC[key].limit);
        if (key === "custom_url") data[key] = data[key].trim().toLowerCase();
        renderBody(key);
      }
      changed(key);
      slot.replaceChildren();
      toast("Sugestão aplicada ao rascunho.");
    };
    const queue = async () => {
      try {
        const r = await api("POST", `/api/profile/${key}/queue`, {
          content: proposed.value, current_text: text, changes: result.changes, keywords: result.keywords,
        });
        toast(`Enviado para a fila de aprovação (#${r.id}).`);
        slot.replaceChildren();
      } catch (err) {
        toast(err.message, true);
      }
    };
    slot.replaceChildren(h("div", { class: "suggestion" },
      h("div", { class: "compare" },
        h("div", {}, h("h3", {}, "Atual"), h("pre", {}, text || "(vazio)")),
        h("div", {}, h("h3", {}, "Sugestão da IA (editável)"), proposed)),
      result.changes.length && h("details", { open: true }, h("summary", {}, "O que mudou"),
        h("ul", { class: "plain" }, result.changes.map((c) => h("li", {}, c)))),
      result.keywords.length && h("div", { class: "chips" }, result.keywords.map((k) => h("span", { class: "chip" }, k))),
      h("div", { class: "actions" },
        h("button", { type: "button", class: "btn ghost", onclick: () => slot.replaceChildren() }, "Descartar"),
        h("button", {
          type: "button", class: "btn ghost", onclick: async () => {
            await navigator.clipboard.writeText(proposed.value);
            toast("Sugestão copiada.");
          },
        }, "Copiar"),
        h("button", { type: "button", class: "btn ghost", onclick: queue }, "Enviar para a fila"),
        canUse && h("button", { type: "button", class: "btn ok", onclick: use }, "Usar no rascunho"))));
    requestAnimationFrame(() => fit(proposed));
    slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  // ---------- evaluate / adjust any pasted text ----------

  function limitFor(key, fieldName) {
    const spec = SPEC[key];
    if (fieldName) return (spec.fields.find((f) => f.name === fieldName) || {}).limit || 0;
    return spec.limit || 0;
  }

  // Put a value into the draft. Returns false (and says why) when it cannot.
  function applyValue(key, entryIndex, fieldName, value) {
    const spec = SPEC[key];
    const limit = limitFor(key, fieldName);
    if (limit && value.length > limit) {
      toast(`Ainda tem ${value.length - limit} caracteres acima do limite de ${limit}. Use “Encurtar para o limite” primeiro.`, true);
      return false;
    }
    if (entryIndex !== undefined) data[key][entryIndex][fieldName] = value;
    else if (spec.kind === "skills") {
      const pinned = new Set(data[key].filter((s) => s.pinned).map((s) => plain(s.name)));
      const names = value.split(/[,\n•·|]/).map((n) => n.replace(/\(fixada\)/i, "").trim()).filter(Boolean);
      data[key] = [...new Set(names)].slice(0, 100).map((n) => ({ name: n.slice(0, 80), pinned: pinned.has(plain(n)) }));
    } else if (spec.kind === "text") data[key] = key === "custom_url" ? value.trim().toLowerCase() : value;
    else {
      toast("Esta seção tem vários itens: copie o texto e cole no item certo.", true);
      return false;
    }
    renderBody(key);
    changed(key);
    toast("Texto aplicado ao rascunho.");
    return true;
  }

  // Word-level diff (LCS) between two texts, for highlighting a rewrite.
  function diffWords(a, b) {
    const x = a.split(/(\s+)/);
    const y = b.split(/(\s+)/);
    if (x.length * y.length > 4e6) return [{ op: "same", text: b }];
    const n = x.length;
    const m = y.length;
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
    for (let i = n - 1; i >= 0; i--)
      for (let j = m - 1; j >= 0; j--)
        dp[i][j] = x[i] === y[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    const out = [];
    let i = 0;
    let j = 0;
    const push = (op, text) => {
      const last = out[out.length - 1];
      if (last && last.op === op) last.text += text;
      else out.push({ op, text });
    };
    while (i < n && j < m) {
      if (x[i] === y[j]) { push("same", y[j]); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) push("del", x[i++]);
      else push("add", y[j++]);
    }
    while (i < n) push("del", x[i++]);
    while (j < m) push("add", y[j++]);
    return out;
  }

  function diffView(parts, side) {
    const mark = side === "old" ? "del" : "add";
    const seq = parts.filter((p) => p.op === "same" || p.op === mark);
    // A lone space between two changed words joins them, so a changed phrase reads as one mark.
    const runs = [];
    seq.forEach((p, i) => {
      const glue = p.op === "same" && /^[ \t]+$/.test(p.text) &&
        seq[i - 1]?.op === mark && seq[i + 1]?.op === mark;
      const op = glue ? mark : p.op;
      const last = runs[runs.length - 1];
      if (last && last.op === op) last.text += p.text;
      else runs.push({ op, text: p.text });
    });
    return h("pre", { class: "diff" },
      runs.map((p) => (p.op === "same" ? p.text : h(side === "old" ? "del" : "ins", {}, p.text))));
  }

  function lengthBadge(len, limit) {
    if (!limit) return h("small", { class: "counter bare" },`${len} caracteres`);
    const over = len - limit;
    return h("small", { class: "counter" + (over > 0 ? " over" : ""), style: `--fill:${Math.min(100, (len / limit) * 100)}%` },
      over > 0 ? `${len} / ${limit} · ${over} caracteres acima do limite` : `${len} / ${limit}`);
  }

  const QUICK = [
    ["shorten", "Encurtar para o limite"],
    ["technical", "Mais técnico"],
    ["big_tech", "Foco em big tech"],
    ["banks", "Foco em bancos"],
    ["english", "Versão em inglês"],
    ["grammar", "Corrigir gramática"],
  ];

  function openWorkbench(key, entryIndex, fieldName) {
    const isEntry = entryIndex !== undefined;
    const slot = document.querySelector(`[data-slot="${isEntry ? `${key}-${entryIndex}` : key}"]`);
    const entry = isEntry ? data[key][entryIndex] : null;
    const limit = limitFor(key, fieldName);
    const canUse = isEntry || ["text", "skills"].includes(SPEC[key].kind);
    const payload = (extra) => ({
      text: input.value, entry: isEntry, field: fieldName || "", confidential: !!(entry && entry.confidential), ...extra,
    });

    // No maxlength: the owner may paste more than LinkedIn allows and ask the AI to fit it.
    const input = h("textarea", { rows: 8, class: "wb-input", placeholder: "Cole aqui qualquer texto, mesmo maior que o limite do LinkedIn…" });
    input.value = isEntry ? entry[fieldName] || "" : sectionText(key);
    const count = h("div", {});
    const updateCount = () => count.replaceChildren(lengthBadge(input.value.length, limit));
    input.addEventListener("input", () => { updateCount(); fit(input); });
    updateCount();
    const result = h("div", { class: "wb-result", "aria-live": "polite" });
    const custom = h("input", { maxlength: 500, placeholder: "Ex.: destaque mais o projeto de IA generativa e tire a parte de suporte" });

    const review = async () => {
      if (!input.value.trim()) return toast("Cole ou escreva um texto para avaliar.", true);
      try {
        const r = await busy("Avaliando o texto…", () => api("POST", `/api/profile/${key}/review`, payload()));
        result.replaceChildren(renderReview(r));
      } catch (err) {
        toast(err.message, true);
      }
    };

    const rewrite = async (mode) => {
      if (!input.value.trim()) return toast("Cole ou escreva um texto para ajustar.", true);
      if (mode === "custom" && !custom.value.trim()) return toast("Escreva a instrução personalizada.", true);
      const original = input.value;
      const label = mode === "custom" ? "Aplicando a sua instrução…" : `${QUICK.find((q) => q[0] === mode)[1]}…`;
      try {
        const r = await busy(label, () => api("POST", `/api/profile/${key}/rewrite`, payload({ mode, instruction: custom.value })));
        result.replaceChildren(renderRewrite(original, r));
      } catch (err) {
        toast(err.message, true);
      }
    };

    const renderReview = (r) => h("div", { class: "review" },
      h("div", { class: "review-head" },
        h("span", { class: "score " + (r.score >= 8 ? "good" : r.score >= 5 ? "mid" : "low") }, r.score),
        h("div", {}, h("b", {}, "Nota da IA: " + r.score + "/10"), h("p", {}, r.verdict))),
      h("p", { class: "muted" }, lengthBadge(r.length, r.limit), " ", r.length_note),
      r.strengths.length && h("div", {}, h("h3", {}, "O que funciona"),
        h("ul", { class: "plain good-list" }, r.strengths.map((s) => h("li", {}, s)))),
      r.fixes.length && h("div", {}, h("h3", {}, "O que ajustar, por prioridade"),
        h("ol", { class: "fixes" }, [...r.fixes].sort((a, b) => a.priority - b.priority).map((f) =>
          h("li", {}, h("span", { class: "prio p" + f.priority }, "P" + f.priority), h("b", {}, f.issue), h("br"), f.how)))),
      r.missing_keywords.length && h("div", {}, h("h3", {}, "Palavras-chave que faltam"),
        h("div", { class: "chips" }, r.missing_keywords.map((k) => h("span", { class: "chip" }, k)))),
      r.generic_phrases.length && h("div", {}, h("h3", {}, "Frases genéricas"),
        h("div", { class: "chips" }, r.generic_phrases.map((k) => h("span", { class: "chip weak" }, k)))));

    const renderRewrite = (original, r) => {
      const parts = diffWords(original, r.text);
      const edited = h("textarea", { rows: 6 });
      edited.value = r.text;
      const editedCount = h("div", {}, lengthBadge(r.text.length, r.limit));
      edited.addEventListener("input", () => editedCount.replaceChildren(lengthBadge(edited.value.length, r.limit)));
      requestAnimationFrame(() => fit(edited));
      return h("div", { class: "suggestion" },
        h("div", { class: "compare" },
          h("div", {}, h("h3", {}, "Antes"), diffView(parts, "old"), lengthBadge(original.length, r.limit)),
          h("div", {}, h("h3", {}, "Depois"), diffView(parts, "new"), lengthBadge(r.text.length, r.limit))),
        r.changes.length && h("details", { open: true }, h("summary", {}, "O que mudou"),
          h("ul", { class: "plain" }, r.changes.map((c) => h("li", {}, c)))),
        h("details", {}, h("summary", {}, "Editar antes de usar"), edited, editedCount),
        h("div", { class: "actions" },
          h("button", {
            type: "button", class: "btn ghost", onclick: async () => {
              await navigator.clipboard.writeText(edited.value);
              toast("Texto copiado.");
            },
          }, "Copiar"),
          h("button", {
            type: "button", class: "btn ghost", onclick: () => {
              input.value = edited.value;
              updateCount();
              fit(input);
              review();
            },
          }, "Avaliar de novo"),
          h("button", {
            type: "button", class: "btn ghost", onclick: async () => {
              try {
                const q = await api("POST", `/api/profile/${key}/queue`, { content: edited.value, current_text: original, changes: r.changes });
                toast(`Enviado para a fila de aprovação (#${q.id}).`);
              } catch (err) {
                toast(err.message, true);
              }
            },
          }, "Enviar para a fila"),
          canUse && h("button", {
            type: "button", class: "btn ok", onclick: () => {
              if (applyValue(key, entryIndex, fieldName, edited.value) && !isEntry) slot.replaceChildren();
            },
          }, "Usar no rascunho")));
    };

    slot.replaceChildren(h("div", { class: "workbench" },
      h("div", { class: "entry-head" }, h("h3", {}, "Avaliar / ajustar com IA"),
        h("button", { type: "button", class: "icon", title: "Fechar", onclick: () => slot.replaceChildren() }, icon("x"))),
      h("p", { class: "muted" }, "Cole qualquer texto, até maior que o limite. A IA avalia ou ajusta usando só fatos reais do seu perfil."),
      input, count,
      h("div", { class: "actions left" },
        h("button", {
          type: "button", class: "btn ghost small", onclick: async () => {
            input.value = "";
            try { input.value = await navigator.clipboard.readText(); } catch { /* the owner pastes by hand */ }
            updateCount();
            fit(input);
            input.focus();
          },
        }, "Colar texto novo"),
        h("button", {
          type: "button", class: "btn ghost small", onclick: () => {
            input.value = isEntry ? entry[fieldName] || "" : sectionText(key);
            updateCount();
            fit(input);
          },
        }, "Voltar ao texto atual"),
        canUse && h("button", {
          type: "button", class: "btn ghost small", onclick: () => applyValue(key, entryIndex, fieldName, input.value),
        }, "Usar este texto no rascunho"),
        h("button", { type: "button", class: "btn ok", onclick: review }, "Avaliar com IA")),
      h("div", { class: "quick" }, h("span", { class: "muted" }, "Ajustes rápidos:"),
        QUICK.map(([mode, label]) => h("button", { type: "button", class: "btn ghost small", onclick: () => rewrite(mode) }, label))),
      h("div", { class: "custom-row" }, custom,
        h("button", { type: "button", class: "btn ghost small", onclick: () => rewrite("custom") }, "Aplicar instrução")),
      result));
    requestAnimationFrame(() => fit(input));
    slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  // ---------- imports ----------

  function applyImport(result) {
    Object.assign(data, result.data);
    renderSections();
    const labels = result.updated.map((k) => SPEC[k].label);
    toast(labels.length ? `Importado: ${labels.join(", ")}.` : "Nada novo para importar.");
  }

  document.getElementById("import-audit").addEventListener("click", async () => {
    if (!confirm("Isso substitui o rascunho das seções encontradas na última auditoria. Continuar?")) return;
    try {
      applyImport(await api("POST", "/api/profile/import/audit"));
    } catch (err) {
      toast(err.message, true);
    }
  });

  document.getElementById("import-pdf").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file || !confirm("Isso substitui o rascunho das seções encontradas no PDF. Continuar?")) return;
    const form = new FormData();
    form.append("pdf", file);
    try {
      applyImport(await busy("Lendo o PDF do perfil…", () => api("POST", "/api/profile/import/pdf", form, true)));
    } catch (err) {
      toast(err.message, true);
    }
  });

  // ---------- references ----------

  function renderReferencesCard() {
    const card = h("article", { class: "card psection", id: "sec-references" },
      h("header", {}, h("h2", {}, "Referências: pessoas em áreas relacionadas")),
      h("p", { class: "muted" },
        "O LinkedIn não permite que apps busquem ou leiam perfis de outras pessoas, e raspar o site arrisca a sua conta. ",
        "Por isso as buscas abrem no seu navegador, e você traz para cá só os perfis que quiser analisar."),
      h("h3", {}, "1. Buscar pessoas no LinkedIn"),
      h("div", { class: "chips", id: "ref-links" }),
      h("h3", {}, "2. Analisar um perfil que você admira"),
      renderAnalyzeForm(),
      h("h3", {}, "3. Benchmark: o que perfis fortes costumam ter"),
      h("div", { id: "ref-bench" }),
      h("h3", {}, "Análises salvas"),
      h("div", { id: "ref-notes" }));
    return card;
  }

  function renderAnalyzeForm() {
    const label = h("input", { name: "label", maxlength: 80, placeholder: "Apelido, ex.: SWE no banco X" });
    const text = h("textarea", { name: "text", rows: 4, placeholder: "Cole aqui o texto do perfil (Sobre, experiências, competências)…" });
    const pdf = h("input", { type: "file", name: "pdf", accept: "application/pdf,.pdf" });
    const form = h("form", { class: "ref-form" },
      h("div", { class: "grid2" }, h("label", {}, "Apelido", label), h("label", {}, "Ou o PDF do perfil dela", pdf)),
      h("label", { class: "full" }, "Texto do perfil", text),
      h("p", { class: "muted" }, "Só a análise fica salva, não o texto. A IA descreve padrões com as próprias palavras e não copia frases."),
      h("div", { class: "actions" }, h("button", { class: "btn ok" }, "Analisar referência")));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = new FormData(form);
      if (!pdf.files.length) body.delete("pdf");
      try {
        const note = await busy("Analisando a referência…", () => api("POST", "/api/references/analyze", body, true));
        refs.notes.unshift(note);
        form.reset();
        renderRefs();
        toast("Análise salva. As dicas aparecem em cada seção.");
      } catch (err) {
        toast(err.message, true);
      }
    });
    return form;
  }

  async function refreshBenchmark() {
    try {
      refs.benchmark = await busy("Montando o benchmark…", () => api("POST", "/api/references/benchmark"));
      renderRefs();
      toast("Benchmark atualizado.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderRefs() {
    document.getElementById("ref-links").replaceChildren(...refs.links.map((l) =>
      h("a", { class: "chip link", href: l.url, target: "_blank", rel: "noopener" }, l.label, icon("external"))));

    const bench = document.getElementById("ref-bench");
    const b = refs.benchmark;
    bench.replaceChildren(
      h("p", { class: "muted" }, b
        ? `${b.target}. Atualizado em ${new Date(b.updated_at).toLocaleString("pt-BR")}. Os exemplos são ilustrativos, não são pessoas reais.`
        : "Gere um resumo do que perfis fortes de Software Engineer costumam ter em cada seção. Ele fica salvo e aparece nas dicas."),
      h("button", { type: "button", class: "btn ghost", onclick: refreshBenchmark }, b ? "Atualizar benchmark" : "Gerar benchmark"),
      b && h("details", {}, h("summary", {}, "Ver benchmark completo"),
        b.sections.map((s) => h("div", { class: "bench-sec" },
          h("b", {}, SPEC[s.section] ? SPEC[s.section].label : s.section),
          h("ul", { class: "plain" }, s.patterns.map((p) => h("li", {}, p))),
          s.illustrative_example && h("div", { class: "example" }, h("span", { class: "tag" }, "Exemplo ilustrativo"), s.illustrative_example)))));

    const notes = document.getElementById("ref-notes");
    notes.replaceChildren(...(refs.notes.length ? refs.notes.map((n) => h("div", { class: "note" },
      h("div", { class: "entry-head" }, h("b", {}, n.label),
        h("button", {
          type: "button", class: "icon danger", title: "Apagar análise", onclick: async () => {
            if (!confirm(`Apagar a análise “${n.label}”?`)) return;
            await api("DELETE", `/api/references/${n.id}`);
            refs.notes = refs.notes.filter((x) => x.id !== n.id);
            renderRefs();
          },
        }, icon("x"))),
      h("p", {}, n.summary),
      n.keywords.length && h("div", { class: "chips" }, n.keywords.map((k) => h("span", { class: "chip" }, k))),
      h("details", {}, h("summary", {}, `${n.patterns.length} padrões`),
        h("ul", { class: "plain" }, n.patterns.map((p) => h("li", {},
          h("b", {}, (SPEC[p.section] ? SPEC[p.section].label : p.section) + ": "), p.pattern,
          h("br"), h("span", { class: "muted" }, "Como aplicar: " + p.how_to_apply)))),
        n.avoid.length && h("p", { class: "muted" }, "Não vale copiar: " + n.avoid.join("; ")))))
      : [h("p", { class: "muted" }, "Nenhuma referência analisada ainda.")]));
    renderTips();
  }

  async function loadRefs() {
    try {
      refs = await api("GET", "/api/references");
      renderRefs();
    } catch (err) {
      toast(err.message, true);
    }
  }

  renderSections();
  // Deep links such as /profile#sec-about open on that section.
  const fromHash = location.hash.replace("#sec-", "");
  if (SPEC[fromHash]) current = fromHash;
  // /profile?avaliar=about opens the "evaluate with AI" panel of that section.
  const evaluate = new URLSearchParams(location.search).get("avaliar");
  if (SPEC[evaluate] && AI.has(evaluate)) current = evaluate;
  focusSection(current);
  loadRefs().then(() => {
    if (SPEC[evaluate] && AI.has(evaluate)) {
      openWorkbench(evaluate);
      document.getElementById(`sec-${evaluate}`).scrollIntoView();
      return;
    }
    const target = location.hash && document.querySelector(location.hash);
    if (target) target.scrollIntoView();
  });
})();
