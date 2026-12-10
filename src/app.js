(() => {
  "use strict";

  const data = JSON.parse(document.getElementById("news-data").textContent);
  const LS_BOOKMARKS = "commute-news.bookmarks";
  const LS_TAB = "commute-news.tab";
  const $ = (id) => document.getElementById(id);

  // ---------- storage ----------
  const load = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  };
  const save = (key, value) => {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode etc. */ }
  };
  let bookmarks = load(LS_BOOKMARKS, []); // [{url,title,source,published,savedAt}]
  const isBookmarked = (url) => bookmarks.some((b) => b.url === url);

  // ---------- dates (always shown in JST) ----------
  const fmt = new Intl.DateTimeFormat("ja-JP", {
    timeZone: "Asia/Tokyo", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
  const relative = (date) => {
    const min = Math.floor((Date.now() - date.getTime()) / 60000);
    if (min < 1) return "たった今";
    if (min < 60) return `${min}分前`;
    if (min < 60 * 24) return `${Math.floor(min / 60)}時間前`;
    if (min < 60 * 24 * 7) return `${Math.floor(min / 1440)}日前`;
    return "";
  };
  const when = (iso) => {
    if (!iso) return "";
    const d = new Date(iso);
    const rel = relative(d);
    return rel ? `${rel} · ${fmt.format(d)}` : fmt.format(d);
  };

  // ---------- helpers ----------
  const el = (tag, props = {}, ...children) => {
    const node = document.createElement(tag);
    Object.assign(node, props);
    for (const c of children) if (c != null) node.append(c);
    return node;
  };
  const link = (href, text, className) =>
    el("a", { href, textContent: text, className, target: "_blank", rel: "noopener noreferrer" });

  let toastTimer;
  const toast = (msg) => {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 1800);
  };

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      const ta = el("textarea", { value: text });
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.append(ta);
      ta.select();
      const ok = document.execCommand("copy");
      ta.remove();
      return ok;
    }
  };

  // ---------- header ----------
  const renderUpdated = () => {
    const d = new Date(data.generated_at);
    const p = $("updated");
    p.textContent = `最終更新 ${when(data.generated_at)}`;
    const stale = Date.now() - d.getTime() > 36 * 3600 * 1000;
    p.classList.toggle("stale", stale);
    if (stale) p.textContent += "（更新が止まっている可能性あり）";
  };

  // ---------- bookmarks ----------
  const toggleBookmark = (item) => {
    if (isBookmarked(item.url)) {
      bookmarks = bookmarks.filter((b) => b.url !== item.url);
    } else {
      bookmarks.push({
        url: item.url, title: item.title, source: item.source,
        published: item.published, savedAt: new Date().toISOString(),
      });
    }
    save(LS_BOOKMARKS, bookmarks);
    renderBookmarks();
    syncStars();
  };

  const renderBookmarks = () => {
    $("bm-count").textContent = bookmarks.length;
    const list = $("bm-list");
    list.replaceChildren(...bookmarks.map((b) => {
      const a = link(b.url, b.title);
      a.append(el("small", { textContent: [b.source, b.published && fmt.format(new Date(b.published))].filter(Boolean).join(" · ") }));
      const rm = el("button", { type: "button", textContent: "✕", ariaLabel: "深掘りリストから外す" });
      rm.addEventListener("click", () => toggleBookmark(b));
      return el("li", {}, a, rm);
    }));
    $("bm-empty").hidden = bookmarks.length > 0;
    for (const id of ["copy-urls", "copy-md", "clear-bm"]) $(id).disabled = bookmarks.length === 0;
  };

  const syncStars = () => {
    for (const btn of document.querySelectorAll(".star")) {
      const on = isBookmarked(btn.dataset.url);
      btn.setAttribute("aria-pressed", String(on));
      btn.textContent = on ? "★" : "☆";
    }
  };

  $("bm-toggle").addEventListener("click", () => {
    const panel = $("bm-panel");
    panel.hidden = !panel.hidden;
    $("bm-toggle").setAttribute("aria-expanded", String(!panel.hidden));
  });
  $("copy-urls").addEventListener("click", async () => {
    const ok = await copyText(bookmarks.map((b) => b.url).join("\n"));
    toast(ok ? `${bookmarks.length}件のURLをコピーしました` : "コピーできませんでした");
  });
  $("copy-md").addEventListener("click", async () => {
    const ok = await copyText(bookmarks.map((b) => `- ${b.title}\n  ${b.url}`).join("\n"));
    toast(ok ? `${bookmarks.length}件をタイトル付きでコピーしました` : "コピーできませんでした");
  });
  $("clear-bm").addEventListener("click", () => {
    if (!confirm(`深掘りリストの${bookmarks.length}件を全部外しますか？`)) return;
    bookmarks = [];
    save(LS_BOOKMARKS, bookmarks);
    renderBookmarks();
    syncStars();
  });

  // ---------- tabs & cards ----------
  const categories = data.categories;
  let current = load(LS_TAB, categories[0]?.id);
  if (!categories.some((c) => c.id === current)) current = categories[0]?.id;

  const newCutoff = new Date(data.generated_at).getTime() - (data.new_badge_hours || 24) * 3600 * 1000;

  const itemsOf = (cat) => {
    const items = data.items.filter((i) => i.category === cat.id);
    if (cat.sort === "rank") return items; // keep source order (e.g. HN ranking)
    return items.sort((a, b) => (b.published || "").localeCompare(a.published || ""));
  };

  const card = (item) => {
    const meta = el("div", { className: "meta" },
      el("span", { className: "src", textContent: item.source }));
    if (item.published && new Date(item.published).getTime() >= newCutoff) {
      meta.append(el("span", { className: "new", textContent: "NEW" }));
    }
    if (item.published) meta.append(el("time", { dateTime: item.published, textContent: when(item.published) }));
    if (item.discussion) {
      meta.append(link(item.discussion, `▲${item.points ?? 0} · 💬${item.comments ?? 0}`));
    }
    const star = el("button", { type: "button", className: "star", ariaLabel: "あとで深掘りに追加" });
    star.dataset.url = item.url;
    star.addEventListener("click", () => {
      const adding = !isBookmarked(item.url);
      toggleBookmark(item);
      toast(adding ? "深掘りリストに追加しました" : "深掘りリストから外しました");
    });
    return el("li", { className: "card" },
      el("div", { className: "card-body" }, link(item.url, item.title, "title"), meta),
      star);
  };

  const renderTabs = () => {
    $("tabs").replaceChildren(...categories.map((cat) => {
      const btn = el("button", { type: "button", role: "tab" },
        cat.label, el("small", { textContent: `${itemsOf(cat).length}件` }));
      btn.setAttribute("aria-selected", String(cat.id === current));
      btn.addEventListener("click", () => {
        if (current === cat.id) { window.scrollTo({ top: 0, behavior: "smooth" }); return; }
        current = cat.id;
        save(LS_TAB, current);
        renderTabs();
        renderCards();
        window.scrollTo({ top: 0 });
      });
      return btn;
    }));
    $("tabs").setAttribute("role", "tablist");
  };

  const renderCards = () => {
    const cat = categories.find((c) => c.id === current);
    const items = cat ? itemsOf(cat) : [];
    $("cards").replaceChildren(...items.map(card));
    $("cards-empty").hidden = items.length > 0;
    const errs = data.errors.filter((e) => e.category === current);
    $("errors").hidden = errs.length === 0;
    $("errors").textContent = errs.length
      ? `取得できなかったソース: ${errs.map((e) => e.source).join("、")}（前回の更新時）`
      : "";
    syncStars();
  };

  renderUpdated();
  renderBookmarks();
  renderTabs();
  renderCards();
  setInterval(renderUpdated, 60 * 1000);
})();
