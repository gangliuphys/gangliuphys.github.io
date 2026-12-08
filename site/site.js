"use strict";

function recoverImage(image) {
  if (image.nodeName !== "IMG") return;
  const original = image.getAttribute("data-image-fallback");
  if (!original) return;
  image.removeAttribute("data-image-fallback");
  if (image.parentElement.tagName === "PICTURE") {
    image.parentElement.querySelectorAll("source").forEach((source) => source.remove());
  }
  image.removeAttribute("srcset");
  image.src = original;
}

document.addEventListener("error", (event) => recoverImage(event.target), true);
document.querySelectorAll("img[data-image-fallback]").forEach((image) => {
  if (image.complete && !image.naturalWidth && (image.currentSrc || image.loading !== "lazy")) {
    recoverImage(image);
  }
});

const chinese = document.documentElement.lang.startsWith("zh");
const layout = document.documentElement.dataset.design;
const locale = chinese ? "zh" : "en";
const siteRoot = new URL(".", new URL(document.body.dataset.root, document.baseURI));
const normalize = (value) => value.toLowerCase().normalize("NFKC").trim();
const tokenize = (value) => normalize(value).split(/\s+/).filter(Boolean);

document.querySelectorAll(".context-switch").forEach((link) => {
  link.addEventListener("click", () => {
    const target = new URL(link.href);
    target.search = window.location.search;
    target.hash = window.location.hash;
    link.href = target.href;
  });
});

const menu = document.querySelector(".menu-toggle");
const nav = document.getElementById("main-navigation");
const mobile = window.matchMedia("(max-width: 900px)");
document.documentElement.classList.add("enhanced");
menu.hidden = false;

function toggleMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  nav.classList.toggle("is-open", open);
}

menu.addEventListener("click", () => toggleMenu(menu.getAttribute("aria-expanded") !== "true"));
nav.addEventListener("keydown", (event) => {
  if (mobile.matches && event.key === "Escape") {
    toggleMenu(false);
    menu.focus();
  }
});
mobile.addEventListener("change", () => toggleMenu(false));

document.querySelectorAll(".keyword").forEach((keyword) => {
  keyword.addEventListener("click", () => {
    document.querySelector(".keyword[aria-current]")?.removeAttribute("aria-current");
    document.querySelector(".topic.is-active")?.classList.remove("is-active");
    keyword.setAttribute("aria-current", "true");
    const topic = document.getElementById(keyword.dataset.topic);
    topic?.classList.add("is-active");
    requestAnimationFrame(() => topic?.focus({ preventScroll: true }));
  });
});

const controls = document.querySelector(".filters");
if (controls) {
  const inputs = [...controls.querySelectorAll("input[name], select[name]")];
  const records = [...document.querySelectorAll(".paper-list > .paper, .news-list > .news-record, .project-list > .timeline-row")];
  const count = document.querySelector(".result-count");

  function renderFilters() {
    const params = new URLSearchParams(window.location.search);
    for (const input of inputs) {
      const value = params.get(input.name) || "";
      input.value = !input.options || [...input.options].some((option) => option.value === value) ? value : "";
    }
    let matching = 0;
    const forcedId = window.location.hash.slice(1);
    for (const record of records) {
      record.hidden = record.id !== forcedId && !inputs.every(({ name, value }) => {
        if (!value) return true;
        if (name === "q") {
          const haystack = normalize(record.textContent + " " + (record.dataset.search || ""));
          return tokenize(value).every((token) => haystack.includes(token));
        }
        return record.dataset[name]?.split(" ").includes(value);
      });
      if (!record.hidden) matching += 1;
    }
    count.textContent = matching ? `${matching} ${count.dataset.label}` : count.dataset.empty;
  }

  function applyFilters(clear = false) {
    const url = new URL(window.location);
    const pairs = clear ? [] : inputs.map(({ name, value }) => [name, value.trim()]).filter(([, value]) => value);
    url.search = new URLSearchParams(pairs);
    url.hash = "";
    if (url.href !== window.location.href) {
      if (url.protocol === "file:") {
        window.location.href = url.href;
        return;
      }
      history.pushState(null, "", url);
    }
    renderFilters();
  }

  controls.hidden = false;
  controls.addEventListener("submit", (event) => {
    event.preventDefault();
    applyFilters();
  });
  controls.addEventListener("change", (event) => {
    if (event.target.matches("select")) applyFilters();
  });
  controls.addEventListener("reset", (event) => {
    event.preventDefault();
    applyFilters(true);
  });
  window.addEventListener("popstate", renderFilters);
  window.addEventListener("hashchange", renderFilters);
  renderFilters();
}

function enhanceDialog(dialog) {
  let opener = null;
  dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => opener?.focus({ preventScroll: true }));
  dialog.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const elements = dialog.querySelectorAll("button:not(:disabled), input:not(:disabled), a[href]");
    const first = elements[0];
    const last = elements[elements.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });
  return (trigger) => {
    opener = trigger;
    dialog.showModal();
  };
}

const search = document.getElementById("site-search");
const openSearch = enhanceDialog(search);
const searchToggle = document.querySelector(".search-toggle");
const query = document.getElementById("search-query");
const results = document.getElementById("search-results");
const searchCount = document.getElementById("search-count");

function renderSearch() {
  const tokens = tokenize(query.value);
  results.replaceChildren();
  if (!tokens.length) {
    searchCount.textContent = chinese ? "输入中英文关键词。" : "Enter a keyword in Chinese or English.";
    return;
  }
  const matches = window.academicSearch.filter((item) => {
    const haystack = normalize(item.text);
    return tokens.every((token) => haystack.includes(token));
  });
  for (const item of matches.slice(0, 30)) {
    const result = document.createElement("li");
    const link = document.createElement("a");
    const path = `${layout === "b" ? "b/" : ""}${locale}/${item.page}/index.html#${item.anchor}`;
    link.href = new URL(path, siteRoot).href;
    const group = document.createElement("span");
    group.textContent = item.label;
    link.append(group, document.createTextNode(item.title));
    result.append(link);
    results.append(result);
  }
  searchCount.textContent = matches.length
    ? (chinese ? `${matches.length} 条结果` : `${matches.length} results`)
    : (chinese ? "没有匹配结果。" : "No matches.");
}

function startSearch(trigger) {
  openSearch(trigger);
  renderSearch();
  query.focus();
}

searchToggle.hidden = false;
searchToggle.addEventListener("click", () => startSearch(searchToggle));
query.addEventListener("input", renderSearch);
results.addEventListener("click", (event) => {
  if (event.target.closest("a")) search.close();
});
search.addEventListener("keydown", (event) => {
  const links = [...results.querySelectorAll("a")];
  if (!links.length) return;
  if (event.target === query && event.key === "Enter") {
    event.preventDefault();
    links[0].click();
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    const focus = links.indexOf(document.activeElement);
    if (focus < 0 && document.activeElement !== query) return;
    event.preventDefault();
    const next = event.key === "ArrowDown" ? focus + 1 : focus - 1;
    (links[next] || query).focus();
  }
});
document.addEventListener("keydown", (event) => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k") return;
  if (!search.open && document.querySelector("dialog[open]")) return;
  event.preventDefault();
  if (search.open) search.close();
  else startSearch(searchToggle);
});

const lightbox = document.getElementById("lightbox");
const openLightbox = enhanceDialog(lightbox);
const photo = document.getElementById("photo-full");
const caption = document.getElementById("photo-caption");
const photoCount = document.getElementById("photo-count");
let album = [];
let currentPhoto = 0;

function showPhoto(delta = 0) {
  currentPhoto = (currentPhoto + delta + album.length) % album.length;
  const link = album[currentPhoto];
  photo.src = link.href;
  photo.alt = link.querySelector("img").alt;
  caption.textContent = link.parentElement.querySelector("figcaption").textContent;
  photoCount.textContent = `${currentPhoto + 1} / ${album.length}`;
  lightbox.querySelectorAll("[data-step]").forEach((button) => {
    button.disabled = album.length < 2;
  });
}

document.querySelectorAll(".photo-link[data-album]").forEach((link) => {
  link.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    album = [...link.closest(".album").querySelectorAll(".photo-link")];
    currentPhoto = album.indexOf(link);
    showPhoto();
    openLightbox(link);
  });
});
lightbox.querySelectorAll("[data-step]").forEach((button) => {
  button.addEventListener("click", () => showPhoto(Number(button.dataset.step)));
});
lightbox.addEventListener("keydown", (event) => {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  showPhoto(event.key === "ArrowLeft" ? -1 : 1);
});
