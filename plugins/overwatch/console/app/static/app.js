// overwatch-ui: progressive enhancements. Every action also works without JavaScript.
// No inline scripts anywhere (the CSP forbids them).
(function () {
  "use strict";

  // A refused form is answered in place (POST response); give the address bar the page it shows.
  var canonical = document.body.getAttribute("data-url");
  if (canonical) history.replaceState(null, "", canonical);
  // Drop ?ok= and ?err= so a reload does not show the message again. The typed text a refused post brought back
  // (keep=, keepk=) stays in the address: the live refresh fetches this address, so its form renders the same and is
  // never swapped empty.
  var url = new URL(location.href);
  var refused = url.searchParams.has("err");  // the post that led here was refused (the manager block's pending state)
  if (url.searchParams.has("ok") || url.searchParams.has("err")) {
    url.searchParams.delete("ok");
    url.searchParams.delete("err");
    history.replaceState(null, "", url.pathname + (url.search || "") + url.hash);
  }

  function typing() {
    var a = document.activeElement;
    return !!(a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
  }

  // ------------------------------------------------------------ copy, close, escape, hotkeys

  function copy(btn) {
    var text = btn.getAttribute("data-copy");
    var label = btn.querySelector("span") || btn;
    var before = label.textContent;
    var done = function () {
      label.textContent = "Copied";
      setTimeout(function () { label.textContent = before; }, 1400);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, function () { label.textContent = text; });
    } else {
      label.textContent = text;
    }
  }

  document.addEventListener("click", function (ev) {
    var t = ev.target;
    var c = t.closest("[data-copy]");
    if (c) { copy(c); return; }
    var cancel = t.closest("[data-close]");
    if (cancel) {
      var d = cancel.closest("details");
      if (d) { d.open = false; var s = d.querySelector("summary"); if (s) s.focus(); }
      return;
    }
    var f = t.closest("[data-focus]");
    if (f) {
      var target = document.getElementById(f.getAttribute("data-focus"));
      if (target) { ev.preventDefault(); target.focus(); }
    }
    if (!t.closest("details.menu")) {
      document.querySelectorAll("details.menu[open]").forEach(function (m) { m.open = false; });
    }
  });

  document.addEventListener("toggle", function (ev) {
    var d = ev.target;
    if (!d.matches) return;
    if (d.matches("details.menu") && d.open) {
      document.querySelectorAll("details.menu[open]").forEach(function (m) { if (m !== d) m.open = false; });
      var first = d.querySelector(".menu-panel input");
      if (first) first.focus({ preventScroll: true });
    }
    if (d.matches("details.reveal") && d.open) {
      var field = d.querySelector("textarea, input:not([type=hidden])");
      if (field) field.focus({ preventScroll: true });
    }
  }, true);

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") {
      // with a dialog open, Esc is the dialog's (its own disclosures first, else the dialog closes itself)
      var open = (document.querySelector("dialog[open]") || document).querySelector("details.menu[open], details.reveal[open]");
      if (open) {
        open.open = false;
        var s = open.querySelector("summary");
        if (s) s.focus();
        ev.preventDefault();
      }
      return;
    }
    // "/" focuses the search box, like most consoles.
    if (ev.key === "/" && !typing() && !ev.metaKey && !ev.ctrlKey) {
      var box = document.querySelector("[data-search]") || document.querySelector("[data-hotkey='/']");
      if (box) { ev.preventDefault(); box.focus(); box.select(); }
    }
  });

  // Slow actions say so and cannot be posted twice.
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (form.method.toLowerCase() !== "post") return;
    var btn = ev.submitter;
    var pending = form.getAttribute("data-pending");
    setTimeout(function () {
      form.querySelectorAll("button[type=submit]").forEach(function (b) { b.disabled = true; });
      if (btn && pending && btn.textContent.trim()) btn.textContent = pending;
    }, 0);
  });

  // ------------------------------------------------------------ the prompt to the manager
  // Delegated, so a live refresh that swaps the Dashboard keeps them working.

  function grow(ta) { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, 220) + "px"; }
  document.addEventListener("input", function (ev) {
    if (ev.target.matches && ev.target.matches("textarea[data-autogrow]")) grow(ev.target);
  });
  document.addEventListener("keydown", function (ev) {
    var ta = ev.target;
    if (!ta.matches || !ta.matches("textarea[data-submit-enter]")) return;
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
      ev.preventDefault();
      if (ta.value.trim()) ta.form.requestSubmit();
    }
  });
  document.querySelectorAll("textarea[data-autogrow]").forEach(grow);
  // The manager's suggestion chips under the prompt: a click puts the text in the prompt and focuses it; Enter sends.
  document.addEventListener("click", function (ev) {
    var chip = ev.target.closest && ev.target.closest("[data-suggest]");
    var ta = chip && document.getElementById("idea");
    if (!ta) return;
    ta.value = chip.getAttribute("data-suggest");
    grow(ta);
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  });

  // Sending an idea from the Dashboard prompt (form[data-void]): the prompt itself stays still; a copy of the typed
  // text leaves the box and is pulled into the small black hole just above it (the backdrop rings' centre) along a
  // straight line, never turned: slow at first and fast at the end, narrowing and stretching toward the hole, bent and
  // softened as if seen through glass the nearer it gets (the #ow-pull SVG filter, 1 s). The hole swells and its ring
  // spins while it feeds, a star-like glint flashes once at the core, then the form posts. Images upload meanwhile;
  // the post waits for both. Once sending, every further submit is dropped, so a double Enter never posts twice.
  // Reduced motion skips the show and posts as soon as the images are up.
  var PULL_MS = 1000, STAR_AT = 0.86, STAR_MS = 460, FRAMES = 30, BEND_MAX = 26, BLUR_MAX = 2.4;
  var reduceMotion = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var voidPoint = function () {  // the black hole: style.css --hole-y, resolved by a probe
    var probe = document.createElement("div");
    probe.style.cssText = "position:fixed;left:50%;top:var(--hole-y);width:0;height:0";
    document.body.appendChild(probe);
    var r = probe.getBoundingClientRect();
    probe.remove();
    return { x: r.left, y: r.top };
  };
  // The black hole sits 50px over the prompt's top edge (style.css body.is-dash, the same rule before this runs);
  // measured from the box here, so a notice above the prompt (the bridge banner) or a resize carries it along.
  var HOLE_GAP = 50, askForm = document.querySelector("form[data-void]");
  var placeHole = function () {
    var top = askForm.getBoundingClientRect().top + window.scrollY;
    document.body.style.setProperty("--hole-y", Math.max(56, Math.round(top - HOLE_GAP)) + "px");
  };
  // The prompt's liquid glass (style.css html.has-lens): the displacement map of its rounded bezel, drawn for the
  // box's size. Each pixel within BEZEL px of the edge samples the backdrop from further in, most at the very edge,
  // so the rings behind bend along the rim as through a thick glass edge; the flat middle stays clear. Red is the x
  // shift, green the y shift, 128 none; feDisplacementMap moves by scale * (value - 0.5), so scale is twice the
  // largest shift. Only Chromium renders an SVG filter as a backdrop; other browsers keep the plain blur.
  var LENS_SHIFT = 14, BEZEL = 16;
  var lensMap = function () {
    var w = askForm.offsetWidth, h = askForm.offsetHeight;
    if (!w || !h || (w === lensMap.w && h === lensMap.h)) return;
    lensMap.w = w; lensMap.h = h;
    var cv = document.createElement("canvas");
    cv.width = w; cv.height = h;
    var g = cv.getContext("2d"), img = g.createImageData(w, h), px = img.data;
    var hx = w / 2, hy = h / 2, rad = Math.min(28, hy);
    for (var y = 0; y < h; y++) {
      for (var x = 0; x < w; x++) {
        var dx = x + 0.5 - hx, dy = y + 0.5 - hy, qx = Math.abs(dx) - (hx - rad), qy = Math.abs(dy) - (hy - rad);
        var depth, nx, ny;  // how far inside the rounded edge, and the edge's outward normal
        if (qx > 0 && qy > 0) { var l = Math.sqrt(qx * qx + qy * qy); depth = rad - l; nx = qx / l; ny = qy / l; }
        else if (qx > qy) { depth = rad - qx; nx = 1; ny = 0; }
        else { depth = rad - qy; nx = 0; ny = 1; }
        var m = depth >= BEZEL ? 0 : Math.pow(1 - Math.max(0, depth) / BEZEL, 2);
        var i = (y * w + x) * 4;
        px[i] = 128 - (dx < 0 ? -nx : nx) * m * 127;  // inward: toward the middle of the box
        px[i + 1] = 128 - (dy < 0 ? -ny : ny) * m * 127;
        px[i + 2] = 128;
        px[i + 3] = 255;
      }
    }
    g.putImageData(img, 0, 0);
    var lens = document.querySelector("[data-lens]"), map = lens.querySelector("[data-lens-map]");
    [lens, map].forEach(function (el) { el.setAttribute("width", w); el.setAttribute("height", h); });
    map.setAttribute("href", cv.toDataURL());
    lens.querySelector("[data-lens-bend]").setAttribute("scale", 2 * LENS_SHIFT);
  };
  var brands = (navigator.userAgentData && navigator.userAgentData.brands) || [];  // empty under some emulations
  var chromium = brands.length ? brands.some(function (b) { return b.brand === "Chromium"; }) : !!window.chrome;
  if (askForm) {
    placeHole();
    var lensOn = chromium && !!document.querySelector("[data-lens]") && !!window.ResizeObserver;
    if (lensOn) { lensMap(); document.documentElement.classList.add("has-lens"); }
    var placed = null;
    var replace = function () {
      cancelAnimationFrame(placed);
      placed = requestAnimationFrame(function () { placeHole(); if (lensOn) lensMap(); });
    };
    window.addEventListener("resize", replace);
    if (window.ResizeObserver) {  // the box grows with its text; the page above it can change height
      var ro = new ResizeObserver(replace);
      ro.observe(askForm);
      ro.observe(document.body);
    }
  }
  // The text's copy, laid over the box exactly where the typed text is; the textarea's own text goes transparent.
  var textGhost = function (ta) {
    var cs = getComputedStyle(ta), box = ta.getBoundingClientRect();
    var ghost = document.createElement("div");
    ghost.className = "void-ghost";
    ghost.setAttribute("aria-hidden", "true");
    ghost.textContent = ta.value.trim();
    ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing"].forEach(function (k) { ghost.style[k] = cs[k]; });
    ghost.style.left = box.left + parseFloat(cs.paddingLeft) + "px";
    ghost.style.top = box.top + parseFloat(cs.paddingTop) + "px";
    ghost.style.maxWidth = box.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) + "px";
    document.body.appendChild(ghost);
    ta.classList.add("is-sent");
    return ghost;
  };
  // The attached images go with the text: a copy of each thumbnail laid over it, the tray's own
  // thumbnails hidden (.is-pulling) until the prompt is emptied or brought back.
  var thumbGhosts = function (form) {
    return Array.prototype.map.call(form.querySelectorAll(".attach-thumb img, .attach-thumb .attach-file-chip"), function (img) {
      var r = img.getBoundingClientRect(), g = document.createElement("div");
      g.className = "void-ghost void-ghost-img";
      g.setAttribute("aria-hidden", "true");
      g.style.left = r.left + "px";
      g.style.top = r.top + "px";
      g.style.width = r.width + "px";
      g.style.height = r.height + "px";
      var copy = img.cloneNode(true);  // the picture, or a file's chip with its name
      if (copy.tagName === "IMG") copy.alt = "";
      g.appendChild(copy);
      document.body.appendChild(g);
      return g;
    });
  };
  // The pull as keyframes: the text's centre goes straight to the hole, accelerating (t squared, as anything falling
  // in); it narrows toward the hole while it stretches along the way in, then thins to nothing at the core; it leans
  // a little toward the hole when the hole is off to one side (a shear, never a turn), and fades over the last fifth.
  var pullFrames = function (el) {
    var r = el.getBoundingClientRect(), to = voidPoint();
    var ox = to.x - (r.left + r.width / 2), oy = to.y - (r.top + r.height / 2);
    var lean = Math.max(-1, Math.min(1, ox / (Math.abs(oy) + 1)));
    var frames = [];
    for (var i = 0; i <= FRAMES; i++) {
      var t = i / FRAMES, p = t * t;
      var sx = Math.max(0.01, Math.pow(1 - t, 1.4)), sy = Math.max(0.01, (1 + 1.2 * t) * (1 - t * t * t));
      frames.push({
        transform: "translate(" + (ox * p).toFixed(1) + "px, " + (oy * p).toFixed(1) + "px) skewX(" +
          (-18 * lean * t).toFixed(1) + "deg) scale(" + sx.toFixed(4) + ", " + sy.toFixed(4) + ")",
        opacity: t < 0.8 ? 1 : Math.max(0, 1 - (t - 0.8) / 0.2),
        offset: t
      });
    }
    return frames;
  };
  // The glass on the way in: #ow-pull's displacement and blur follow the pull, from none at the box to the most at
  // the hole (SVG filter attributes cannot be keyframed, so a frame loop reads the animation's clock).
  var bendAlong = function (anim) {
    var bend = document.querySelector("[data-pull-bend]"), blur = document.querySelector("[data-pull-blur]");
    if (!bend || !blur) return;
    var step = function () {
      if (anim.playState === "idle") { bend.setAttribute("scale", 0); blur.setAttribute("stdDeviation", 0); return; }
      var t = Math.min(1, (anim.currentTime || 0) / PULL_MS);
      bend.setAttribute("scale", (BEND_MAX * t * t).toFixed(1));
      blur.setAttribute("stdDeviation", (BLUR_MAX * Math.pow(t, 1.5)).toFixed(2));
      if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  // Resolves once the glint has flashed (or after a fallback timer: a hidden tab may never finish an animation).
  var pullIntoVoid = function (form) {
    var ta = form.querySelector("textarea");
    var hole = document.querySelector("[data-void-hole]"), star = document.querySelector("[data-void-star]");
    var ghost = textGhost(ta);
    form.__ghost = ghost;
    var pull = ghost.animate(pullFrames(ghost), { duration: PULL_MS, easing: "linear", fill: "forwards" });
    var anims = [pull];
    bendAlong(pull);
    // the images follow a beat after the text, one after another, and reach the hole by the glint
    form.__thumbGhosts = thumbGhosts(form);
    if (form.__thumbGhosts.length) form.classList.add("is-pulling");
    form.__thumbGhosts.forEach(function (g, i) {
      anims.push(g.animate(pullFrames(g), { duration: PULL_MS * 0.8, delay: 60 + 50 * i, easing: "linear", fill: "both" }));
    });
    if (hole) {
      hole.classList.add("is-feeding");
      anims.push(hole.animate([
        { transform: "scale(1)" }, { transform: "scale(1.9)", offset: 0.8 }, { transform: "scale(1)" }
      ], { duration: PULL_MS + STAR_MS * 0.5, easing: "cubic-bezier(0.4, 0, 0.2, 1)" }));
    }
    var done = new Promise(function (resolve) {
      var at = PULL_MS * STAR_AT;
      if (!star) { setTimeout(resolve, PULL_MS); return; }
      var flash = star.animate([
        { transform: "scale(0) rotate(-45deg)", opacity: 0, easing: "cubic-bezier(0.2, 0.8, 0.3, 1)" },
        { transform: "scale(0.8) rotate(0deg)", opacity: 1, offset: 0.3, easing: "cubic-bezier(0.5, 0, 0.8, 0.4)" },
        { transform: "scale(0) rotate(40deg)", opacity: 0 }
      ], { duration: STAR_MS, delay: at, fill: "both" });  // a fast flash to its peak, then it shrinks away
      anims.push(flash);
      flash.onfinish = resolve;
      setTimeout(resolve, at + STAR_MS + 300);
    });
    form.__voidAnims = anims;
    return done;
  };
  // Back to the prompt as it was: an upload failed, or the page came back from the browser's cache.
  var unVoid = function (form) {
    (form.__voidAnims || []).forEach(function (a) { a.cancel(); });
    form.__voidAnims = null;
    if (form.__ghost) { form.__ghost.remove(); form.__ghost = null; }
    (form.__thumbGhosts || []).forEach(function (g) { g.remove(); });
    form.__thumbGhosts = null;
    form.classList.remove("is-pulling");
    form.classList.remove("is-sending");
    form.querySelectorAll("textarea.is-sent").forEach(function (t) { t.classList.remove("is-sent"); });
    form.__sending = form.__posted = false;
    form.removeAttribute("data-uploaded");
    var hole = document.querySelector("[data-void-hole]");
    if (hole) hole.classList.remove("is-feeding");
    form.querySelectorAll("button").forEach(function (b) { b.disabled = false; b.removeAttribute("aria-busy"); });
  };
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (!form.matches("form[data-void]")) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();  // the generic pending state and the attach handler stay out of it
    if (form.__sending) return;
    form.__sending = true;
    var motion = !reduceMotion.matches && !!Element.prototype.animate;
    form.querySelectorAll("button").forEach(function (b) { b.disabled = true; });
    var sendBtn = form.querySelector("button[type=submit]");
    if (sendBtn) sendBtn.setAttribute("aria-busy", "true");
    attachError(form, "");
    var pulled = motion ? pullIntoVoid(form) : null;  // the ghost copies the text first
    // optimistic: the prompt is empty at once (no spellcheck underline or old text lingers while it posts); a refused
    // post puts the text back. While the show runs the box stays blank: the placeholder returns only after the glint
    // (form.is-sending hides it)
    var ta = form.querySelector("textarea");
    form.__text = ta.value;
    if (pulled) { form.classList.add("is-sending"); pulled.then(function () { form.classList.remove("is-sending"); }); }
    ta.value = "";
    grow(ta);
    Promise.all([sendImages(form), pulled]).then(function () {
      if (form.__posted) return;
      form.__posted = true;
      return postIdea(form);
    }).catch(function (err) {
      unVoid(form);
      if (!ta.value && form.__text) { ta.value = form.__text; grow(ta); }
      attachError(form, err.message);
    });
  }, true);
  // The idea is posted in place, never by navigating: the server answers the post with a redirect to the Dashboard,
  // fetch follows it, and the notes under the prompt are swapped from that page (the live refresh's swap), so the
  // new line shows at once with its relay state. A refused post comes back as ?err=: the text stays, the error shows
  // under the box. The prompt is emptied, its images dropped, and the caret stays in it.
  var postIdea = function (form) {
    var body = new URLSearchParams(new FormData(form));
    body.set("text", form.__text || "");
    return fetch(form.action, { method: "POST", body: body, headers: { "X-Requested-With": "idea" } })
      .then(function (r) {
        var err = new URL(r.url, location.href).searchParams.get("err");
        if (!r.ok || err) throw new Error(err || "the idea was not saved (" + r.status + ")");
        return r.text();
      })
      .then(function (html) {
        var ta = form.querySelector("textarea");
        ta.value = "";
        form.__text = "";
        picked.set(form, []);
        drawTray(form);
        form.querySelector("[data-attach-names]").value = "";
        form.querySelectorAll("input[type=checkbox]").forEach(function (c) { c.checked = false; });
        unVoid(form);
        grow(ta);
        ta.focus({ preventScroll: true });
        swap(html);
      });
  };
  window.addEventListener("pageshow", function (ev) {
    if (!ev.persisted) return;
    document.querySelectorAll("form[data-void]").forEach(unVoid);
    document.querySelectorAll("form[data-attach]").forEach(function (f) { f.__sending = false; });
  });

  // ------------------------------------------------------------ launch: fill the worker template

  function workerName(task) {
    return task.toLowerCase().replace(/[^a-z0-9]/g, "-").replace(/-+/g, "-").slice(0, 24).replace(/^-+|-+$/g, "") || "task";
  }
  var promptBox = document.querySelector("textarea[data-prompt]");
  if (promptBox) {
    var form = promptBox.form;
    var original = promptBox.value;
    var edited = false, nameEdited = false;
    var f = function (key) { return form.querySelector("[data-fill=" + key + "]"); };
    var task = f("PROJECT"), goal = f("GOAL"), repo = f("REPO"), worker = f("NAME"), source = f("SOURCE");
    var fill = function () {
      if (task && worker && !nameEdited) worker.value = task.value.trim() ? workerName(task.value) : worker.value;
      if (edited || !original) return;
      var dir = repo ? repo.value : "";
      var text = original;
      var swap = function (k, v) { if (v) text = text.split(k).join(v); };
      swap("<NAME>", worker && worker.value);
      swap("<PROJECT-SLUG>", task && task.value.trim() && workerName(task.value));
      swap("<PROJECT>", task && task.value.trim());
      swap("<GOAL, one or two lines>", goal && goal.value.trim());
      swap("<REPO-DIR>", dir);
      swap("<REPO-NAME>", dir.split("/").pop());
      swap("<tickets, PR numbers, URLs>", source && source.value.trim());
      promptBox.value = text;
    };
    promptBox.addEventListener("input", function () { edited = true; });
    if (worker) worker.addEventListener("input", function () { nameEdited = true; fill(); });
    [task, goal, source].forEach(function (el) { if (el) el.addEventListener("input", fill); });
    if (repo) repo.addEventListener("change", fill);
    if (worker && worker.value && task && workerName(task.value) !== worker.value) nameEdited = true;
    fill();
  }

  // ------------------------------------------------------------ the images of a line under the prompt
  // A thumbnail opens its image over the page (views.IMAGE_POP) instead of leaving it: Escape (the dialog's own), a
  // click outside and the close button close it; the arrows and Left / Right step through the line's images. Delegated:
  // the notes under the prompt are a live region.
  var pop = document.querySelector("[data-img-pop]");
  if (pop && pop.showModal) {
    var popImg = pop.querySelector("[data-img-pop-img]"), popPos = pop.querySelector("[data-img-pop-pos]");
    var popNav = pop.querySelector("[data-img-pop-nav]"), popList = [], popAt = 0, popFrom = null;
    var popShow = function (i) {
      popAt = (i + popList.length) % popList.length;
      popImg.src = popList[popAt];
      popPos.textContent = (popAt + 1) + " of " + popList.length;
      popNav.hidden = popList.length < 2;
    };
    document.addEventListener("click", function (ev) {
      var a = ev.target.closest && ev.target.closest("a[data-img-open]");
      if (!a || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;  // a modified click still opens a tab
      ev.preventDefault();
      var group = a.closest("[data-img-group]");
      var links = group ? Array.prototype.slice.call(group.querySelectorAll("a[data-img-open]")) : [a];
      popList = links.map(function (l) { return l.getAttribute("href"); });
      popFrom = a;
      popShow(links.indexOf(a));
      pop.showModal();
    });
    pop.addEventListener("click", function (ev) {
      if (ev.target === pop || ev.target.closest("[data-img-pop-close]")) pop.close();  // the backdrop is the dialog
      else if (ev.target.closest("[data-img-pop-prev]")) popShow(popAt - 1);
      else if (ev.target.closest("[data-img-pop-next]")) popShow(popAt + 1);
    });
    pop.addEventListener("keydown", function (ev) {
      if (popList.length < 2) return;
      if (ev.key === "ArrowLeft") { ev.preventDefault(); popShow(popAt - 1); }
      if (ev.key === "ArrowRight") { ev.preventDefault(); popShow(popAt + 1); }
    });
    pop.addEventListener("close", function () {
      popImg.removeAttribute("src");
      if (popFrom && document.contains(popFrom)) popFrom.focus({ preventScroll: true });
    });
  }

  // ------------------------------------------------------------ terminal stream

  // A sent console line's state (pure, so tests run it in node): sending -> delivered (the bridge took it) -> read
  // (the transcript shows it); sending -> failed; a line the transcript shows before the bridge answers is read at
  // once. read and failed are final; any other event leaves the state as it is.
  // echo-state-begin
  function echoState(state, event) {
    var next = { sending: { ok: "delivered", fail: "failed", seen: "read" }, delivered: { seen: "read" } }[state];
    return (next && next[event]) || state;
  }
  // echo-state-end

  var term = document.getElementById("term");
  if (term && term.getAttribute("data-stream")) {
    var follow = document.querySelector("[data-follow]");
    var search = document.querySelector("[data-search]");
    var tail = document.querySelector("[data-tail]");
    var lastEl = document.querySelector("[data-last]");
    var live = document.querySelector("[data-live-state]");
    var activityEl = document.querySelector("[data-activity]");
    var streamUrl = new URL(term.getAttribute("data-stream"), location.href);
    var lastHtml = term.innerHTML;
    var atBottom = function () { return term.scrollHeight - term.scrollTop - term.clientHeight < 24; };
    var toBottom = function () { term.scrollTop = term.scrollHeight; };
    // Back to the start: the start prompt is the first row; the button shows only while the console is scrolled down.
    var topBtn = document.querySelector("[data-term-top]");
    var showTop = function () { if (topBtn) topBtn.hidden = term.scrollTop < 24; };
    if (topBtn) {
      topBtn.addEventListener("click", function () {
        if (follow) follow.checked = false;
        term.scrollTop = 0;
        showTop();
        term.focus({ preventScroll: true });
      });
    }

    var applySearch = function () {
      var q = (search && search.value || "").trim().toLowerCase();
      term.querySelectorAll(".ln").forEach(function (ln) {
        var hit = !q || ln.textContent.toLowerCase().indexOf(q) >= 0;
        ln.classList.toggle("is-hidden", !hit);
        ln.classList.toggle("is-hit", !!q && hit);
      });
    };
    var setParam = function (k, v) {
      var u = new URL(location.href);
      if (v) u.searchParams.set(k, v); else u.searchParams.delete(k);
      history.replaceState(null, "", u.pathname + u.search + u.hash);
    };

    // Scrolling up pauses following; scrolling back to the bottom resumes it.
    term.addEventListener("scroll", function () {
      showTop();
      if (!follow) return;
      var b = atBottom();
      if (follow.checked !== b) follow.checked = b;
    });
    if (follow) follow.addEventListener("change", function () { if (follow.checked) toBottom(); });
    if (search) {
      search.addEventListener("input", function () { applySearch(); setParam("q", search.value.trim()); });
      search.form.addEventListener("submit", function (ev) { ev.preventDefault(); });
    }

    var poll = function (force) {
      if (!force && document.visibilityState !== "visible") return;
      var keep = follow ? follow.checked : atBottom();
      if (live) live.classList.add("is-polling");
      fetch(streamUrl.toString(), { headers: { "X-Requested-With": "stream" } })
        .then(function (r) {
          if (!r.ok) return Promise.reject(r.status);
          var last = r.headers.get("X-Last-Activity");
          if (last && lastEl) lastEl.textContent = last.slice(11);
          var act = r.headers.get("X-Activity");
          if (act !== null && activityEl) activityEl.textContent = decodeURIComponent(act);
          var sends = r.headers.get("X-Sends");
          if (sends) { try { followSends(JSON.parse(decodeURIComponent(sends))); } catch (e) { /* the next poll */ } }
          return r.text();
        })
        .then(function (html) {
          if (html !== lastHtml) {
            var top = term.scrollTop;
            // an opened peer-message note stays open when new lines arrive (keyed by its text's hash)
            var opened = Array.prototype.map.call(term.querySelectorAll("details[data-peer][open]"), function (d) { return d.getAttribute("data-peer"); });
            term.innerHTML = html;
            opened.forEach(function (k) { term.querySelectorAll('details[data-peer="' + k + '"]').forEach(function (d) { d.open = true; }); });
            lastHtml = html;
            applySearch();
            // follow may have been turned off (scrolled up, Back to the start) while the request was out
            if (keep && (!follow || follow.checked)) toBottom(); else term.scrollTop = top;
            showTop();
          }
          checkEchoes();
        })
        .catch(function () { /* keep what is on screen; the next tick tries again */ })
        .then(function () { if (live) setTimeout(function () { live.classList.remove("is-polling"); }, 900); });
    };
    if (tail) {
      tail.addEventListener("change", function () {
        streamUrl.searchParams.set("n", tail.value);
        setParam("n", tail.value);
        poll(true);
      });
    }
    applySearch();
    toBottom();
    showTop();
    // every 5 s, every 2 s while a sent line still waits to show up in the transcript; a finished session's transcript
    // does not grow, so its console is not polled (the tail and search still ask once)
    var streamLive = term.getAttribute("data-stream-live") !== "0";
    var pollTimer = null;
    // its own name: the page refresh below has a "schedule" in the same function scope, assigned later, which took
    // this one's place after the first tick and left the console without polls
    var scheduleStream = function (ms) {
      clearTimeout(pollTimer);
      pollTimer = setTimeout(function () { poll(); scheduleStream(echoes.some(hurry) ? 2000 : 5000); }, ms);
    };
    if (streamLive) scheduleStream(5000);
    // a finished console on a task whose worker has just gone live (the head says so): load the page once for it
    window.__owWorkerLive = function () {
      var m = document.querySelector("[data-live-worker]");
      if (streamLive || !m || new URL(location.href).searchParams.get("w")) return;
      if (m.getAttribute("data-live-worker") !== term.getAttribute("data-term-name")) location.reload();
    };

    // The message line, live. A sent line shows at once under the log with its state (echoState): sending while the
    // post is out, delivered once the bridge took it (the relay takes about 13 s), read once the transcript shows it
    // (then the echo goes and the real row wears the chip a moment), failed with the bridge's words (the text goes
    // back into the line). A session reads messages only between tool calls: the hint next to the line says so once.
    var sendForm = document.querySelector("form[data-term-send]");
    var echoBox = document.querySelector("[data-echoes]");
    var echoes = [];
    var waiting = function (x) { return x.state === "sending" || x.state === "delivered"; };
    var hurry = function (x) { return waiting(x) && Date.now() - x.at < 120000; };  // a session busy for long: back to 5 s
    var rowsWith = function (text) {  // console rows of sent lines (a message or a user turn) carrying this text
      var probe = text.replace(/\s+/g, " ").trim().slice(0, 40);
      return Array.prototype.filter.call(term.querySelectorAll(".ln-msg .tx, .ln-user .tx"), function (tx) {
        return tx.textContent.replace(/\s+/g, " ").indexOf(probe) >= 0;
      });
    };
    var paintEcho = function (x) {
      x.el.className = "ln ln-echo is-" + x.state;
      x.chip.textContent = x.state;
      x.err.textContent = x.state === "failed" ? x.error : "";
    };
    var moveEcho = function (x, event, error) {
      x.state = echoState(x.state, event);
      if (error) x.error = error;
      paintEcho(x);
    };
    var checkEchoes = function () {
      echoes.slice().forEach(function (x) {
        if (!waiting(x)) return;
        var rows = rowsWith(x.text);
        if (rows.length <= x.seen) return;
        moveEcho(x, "seen");
        var chip = document.createElement("span");
        chip.className = "echo-chip is-read";
        chip.textContent = "read";
        rows[rows.length - 1].appendChild(chip);
        x.el.remove();
        echoes.splice(echoes.indexOf(x), 1);
      });
    };
    // one echo line under the log: a line just sent, or one the server still holds after a reload (data-sends)
    var makeEcho = function (text, state, clock, error, sid) {
      var x = { text: text, state: state, error: error || "", sid: sid, at: Date.now() };
      x.el = document.createElement("div");
      var ts = document.createElement("span"), gl = document.createElement("span"), tx = document.createElement("span");
      ts.className = "ts";
      ts.textContent = clock;
      gl.className = "gl";
      gl.setAttribute("aria-hidden", "true");
      gl.textContent = "›";
      tx.className = "tx";
      tx.textContent = text + " ";
      x.chip = document.createElement("span");
      x.err = document.createElement("span");
      x.err.className = "echo-err";
      tx.appendChild(x.chip);
      tx.appendChild(x.err);
      x.el.appendChild(ts);
      x.el.appendChild(gl);
      x.el.appendChild(tx);
      x.chip.className = "echo-chip";
      paintEcho(x);
      echoBox.appendChild(x.el);
      echoes.push(x);
      return x;
    };
    // The states the server holds for this console's sends (X-Sends on each poll): a line still sending here becomes
    // delivered or failed as the server saw it, also when the page that posted it was reloaded meanwhile.
    var followSends = function (list) {
      list.forEach(function (s) {
        echoes.forEach(function (x) {
          if (x.sid !== s.id || x.state !== "sending") return;
          if (s.state === "delivered") moveEcho(x, "ok");
          else if (s.state === "failed") moveEcho(x, "fail", s.error || "the send failed");
        });
      });
    };
    if (echoBox) {
      // after a reload: the sends the server still holds come back with their state; a row of the log from before the
      // send's time does not count as read
      var held = [];
      try { held = JSON.parse(echoBox.getAttribute("data-sends") || "[]"); } catch (e) { held = []; }
      held.forEach(function (s) {
        var x = makeEcho(s.text, s.state, s.clock, s.error, s.id);
        x.seen = rowsWith(s.text).filter(function (tx) {
          var ts = tx.parentNode.querySelector(".ts");
          return !ts || ts.textContent < s.clock;
        }).length;
      });
      checkEchoes();
      if (echoes.some(waiting) && streamLive) scheduleStream(2000);
    }
    if (sendForm && echoBox) {
      sendForm.addEventListener("submit", function (ev) {
        ev.preventDefault();
        ev.stopImmediatePropagation();  // the generic pending state stays out: the line is free again at once
        var input = sendForm.querySelector("input[name=text]"), text = input.value.trim();
        if (!text) return;
        var seen = rowsWith(text).length;
        var x = makeEcho(text, "sending", new Date().toTimeString().slice(0, 8), "",
                         Date.now().toString(36) + Math.random().toString(36).slice(2, 10));
        x.seen = seen;
        input.value = "";
        scheduleStream(2000);
        var body = new URLSearchParams(new FormData(sendForm));
        body.set("text", text);
        body.set("sid", x.sid);  // the server keeps the send under this id, so a reload shows it again
        fetch("/session/send.json", { method: "POST", body: body, headers: { "X-Requested-With": "send" } })
          .then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (j) {
              if (!r.ok) return Promise.reject(new Error(j.error || "the send failed (" + r.status + ")"));
              return j;
            });
          })
          .then(function () { if (x.state === "sending") moveEcho(x, "ok"); poll(true); },
                function (err) {
                  moveEcho(x, "fail", err.message || "the send failed");
                  if (x.state === "failed" && !input.value) input.value = text;
                });
      }, true);
    }
    var hint = document.querySelector("[data-term-hint]");
    if (hint && sendForm) {
      var HINT_KEY = "ow-term-hint";
      var seenHint = false;
      try { seenHint = !!localStorage.getItem(HINT_KEY); } catch (e) { /* storage off: show it */ }
      hint.hidden = seenHint;
      hint.querySelector("[data-term-hint-x]").addEventListener("click", function () {
        hint.hidden = true;
        try { localStorage.setItem(HINT_KEY, "1"); } catch (e) { /* storage off: hidden until reload */ }
        sendForm.querySelector("input[name=text]").focus();
      });
    }
  }

  // ------------------------------------------------------------ images for the manager: paste, drop, attach
  // A form marked data-attach keeps its images in memory (data: URLs for the thumbnails), uploads each one as a raw
  // body to /attach when it is sent and posts their names in the hidden attachments field. The server checks the
  // bytes again; these checks only spare a useless upload.

  // The Dashboard prompt (data-attach-any on its file input) takes any file as well: a chip with its name in the tray,
  // uploaded with its name (X-OW-File-Name) and stored as is; the manager gets its path and reads it itself.
  var MAX_FILES = 6, MAX_BYTES = 10 * 1024 * 1024, MAX_FILE_BYTES = 25 * 1024 * 1024;
  var TYPES = ["image/png", "image/jpeg", "image/webp"];
  var picked = new WeakMap();
  var anyFile = function (form) { return !!form.querySelector("[data-attach-any]"); };

  function upload(blob, fileName) {
    var headers = { "X-OW-Upload": "1", "Content-Type": "application/octet-stream" };
    if (fileName !== undefined) headers["X-OW-File-Name"] = encodeURIComponent(fileName);
    return fetch("/attach", { method: "POST", body: blob, headers: headers })
      .then(function (r) {
        return r.json().catch(function () { return { error: "upload failed (" + r.status + ")" }; })
          .then(function (j) { if (!r.ok || j.error) throw new Error(j.error || "upload failed"); return j; });
      });
  }

  function attachError(form, msg) {
    var p = form.querySelector("[data-attach-err]");
    if (!p) return;
    p.textContent = msg || "";
    p.hidden = !msg;
  }

  function drawTray(form) {
    var tray = form.querySelector("[data-attach-tray]");
    var list = picked.get(form) || [];
    if (!tray) return;
    tray.innerHTML = "";
    list.forEach(function (item, i) {
      var fig = document.createElement("span");
      fig.className = "attach-thumb" + (item.isFile ? " is-file" : "");
      var img;
      if (item.isFile) {  // a file: its name, never its content
        img = document.createElement("span");
        img.className = "attach-file-chip";
        img.title = item.file.name;
        img.textContent = item.file.name || "file";
      } else {
        img = document.createElement("img");
        img.src = item.url;
        img.alt = item.file.name || "pasted image";
      }
      var x = document.createElement("button");
      x.type = "button";
      x.className = "attach-x";
      x.setAttribute("aria-label", "Remove " + (item.isFile ? item.file.name : "image " + (i + 1)));
      x.textContent = "×";
      x.addEventListener("click", function () {
        list.splice(i, 1);
        drawTray(form);
        attachError(form, "");
      });
      fig.appendChild(img);
      fig.appendChild(x);
      tray.appendChild(fig);
    });
    tray.hidden = !list.length;
  }

  function addFiles(form, files) {
    var list = picked.get(form) || [];
    picked.set(form, list);
    var refused = [];
    Array.prototype.forEach.call(files, function (file) {
      var isImage = TYPES.indexOf(file.type) >= 0;
      if (!isImage && !anyFile(form)) { refused.push((file.name || "that file") + ": only PNG, JPEG or WebP"); return; }
      if (isImage && file.size > MAX_BYTES) { refused.push((file.name || "that image") + ": larger than 10 MB"); return; }
      if (!isImage && file.size > MAX_FILE_BYTES) { refused.push((file.name || "that file") + ": larger than 25 MB"); return; }
      if (!file.size) { refused.push((file.name || "that file") + ": empty"); return; }
      if (list.length >= MAX_FILES) { refused.push("at most " + MAX_FILES + " attachments per message"); return; }
      var item = { file: file, url: "", isFile: !isImage };
      list.push(item);
      if (item.isFile) return;
      var rd = new FileReader();
      rd.onload = function () { item.url = rd.result; drawTray(form); };
      rd.readAsDataURL(file);
    });
    attachError(form, refused.filter(function (v, i, a) { return a.indexOf(v) === i; }).join("; "));
    drawTray(form);
  }

  function imageFiles(dt) {
    var out = [];
    if (!dt) return out;
    Array.prototype.forEach.call(dt.items || [], function (it) {
      if (it.kind === "file") { var f = it.getAsFile(); if (f) out.push(f); }
    });
    if (!out.length && dt.files) out = Array.prototype.slice.call(dt.files);
    return out;
  }

  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("[data-attach-btn]");
    if (b) { var inp = b.form.querySelector("[data-attach-input]"); if (inp) inp.click(); }
  });
  document.addEventListener("change", function (ev) {
    var inp = ev.target;
    if (inp.matches && inp.matches("[data-attach-input]")) { addFiles(inp.form, inp.files); inp.value = ""; }
  });
  document.addEventListener("paste", function (ev) {
    var form = ev.target.closest && ev.target.closest("form[data-attach]");
    if (!form) return;
    var files = imageFiles(ev.clipboardData);
    if (files.length) { ev.preventDefault(); addFiles(form, files); }
  });
  // a file dropped a little outside the box must not make the browser leave the page to open it
  var hasAttach = !!document.querySelector("form[data-attach]");
  document.addEventListener("dragover", function (ev) {
    var form = ev.target.closest && ev.target.closest("form[data-attach]");
    if (!form) { if (hasAttach) ev.preventDefault(); return; }
    ev.preventDefault();
    form.classList.add("is-drop");
  });
  document.addEventListener("dragleave", function (ev) {
    var form = ev.target.closest && ev.target.closest("form[data-attach]");
    if (form && !form.contains(ev.relatedTarget)) form.classList.remove("is-drop");
  });
  document.addEventListener("drop", function (ev) {
    var form = ev.target.closest && ev.target.closest("form[data-attach]");
    if (!form) { if (hasAttach) ev.preventDefault(); return; }
    ev.preventDefault();
    form.classList.remove("is-drop");
    addFiles(form, imageFiles(ev.dataTransfer));
  });
  // Sending: upload the images first, then post the form itself with their names (capture: before the pending state).
  // The Dashboard prompt (form[data-void]) has its own submit handler, which calls sendImages beside its animation.
  function sendImages(form) {
    var list = picked.get(form) || [];
    if (!list.length || form.getAttribute("data-uploaded") === "1") return Promise.resolve();
    var names = [];
    return list.reduce(function (p, item) {
      return p.then(function () {
        return upload(item.file, item.isFile ? (item.file.name || "file") : undefined).then(function (j) { names.push(j.name); });
      });
    }, Promise.resolve()).then(function () {
      form.querySelector("[data-attach-names]").value = names.join(",");
      form.setAttribute("data-uploaded", "1");
    });
  }
  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (!form.matches("form[data-attach]")) return;
    if (form.__sending) { ev.preventDefault(); ev.stopImmediatePropagation(); return; }
    var list = picked.get(form) || [];
    if (!list.length || form.getAttribute("data-uploaded") === "1") return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    form.__sending = true;
    var btns = form.querySelectorAll("button");
    btns.forEach(function (b) { b.disabled = true; });
    var sendBtn = form.querySelector("button[type=submit]"), sendLabel = sendBtn ? sendBtn.innerHTML : "";
    if (sendBtn) { sendBtn.setAttribute("aria-busy", "true"); sendBtn.title = "Sending…"; if (sendBtn.textContent.trim()) sendBtn.textContent = "Sending…"; }
    attachError(form, "");
    sendImages(form).then(function () {
      HTMLFormElement.prototype.submit.call(form);
    }).catch(function (err) {
      form.__sending = false;
      btns.forEach(function (b) { b.disabled = false; });
      if (sendBtn) { sendBtn.innerHTML = sendLabel; sendBtn.removeAttribute("aria-busy"); sendBtn.removeAttribute("title"); }
      attachError(form, err.message);
    });
  }, true);

  // ------------------------------------------------------------ screenshots: large view, region, comment
  // A drag draws a rectangle, a click marks a point; Send crops that region in the browser (canvas), uploads the
  // crop to /attach and posts the comment to /comment, which hands it to the live worker or the manager.

  var gal = document.querySelector("[data-gallery]");
  if (gal) {
    var dlg = gal.querySelector("[data-shot-dialog]");
    var big = dlg.querySelector("[data-shot-img]"), stage = dlg.querySelector("[data-shot-stage]");
    var box = dlg.querySelector("[data-shot-rect]"), sform = dlg.querySelector("[data-shot-form]");
    var status = dlg.querySelector("[data-shot-status]"), notesEl = dlg.querySelector("[data-shot-notes]");
    var shots = Array.prototype.slice.call(gal.querySelectorAll(".shots [data-shot]"));
    var pos = dlg.querySelector("[data-shot-pos]");
    var prevBtn = dlg.querySelector("[data-shot-prev]"), nextBtn = dlg.querySelector("[data-shot-next]");
    var current = null, sel = null, drag = null;
    var POINT = 240;  // a clicked point sends a square of this many image pixels around it

    var scale = function () { return big.naturalWidth / big.clientWidth; };
    var showSel = function () {
      if (!sel) { box.hidden = true; return; }
      var k = scale();
      box.hidden = false;
      box.classList.toggle("is-point", !sel.w && !sel.h);
      box.style.left = big.offsetLeft + sel.x / k + "px";
      box.style.top = big.offsetTop + sel.y / k + "px";
      box.style.width = sel.w / k + "px";
      box.style.height = sel.h / k + "px";
    };
    var at = function (ev) {
      var r = big.getBoundingClientRect(), k = scale();
      return { x: Math.round(Math.min(Math.max(ev.clientX - r.left, 0), r.width) * k),
               y: Math.round(Math.min(Math.max(ev.clientY - r.top, 0), r.height) * k) };
    };
    var open = function (btn) {
      current = btn;
      sel = null;
      big.src = btn.getAttribute("data-shot-url");
      dlg.querySelector("[data-shot-title]").textContent = btn.getAttribute("data-shot");
      var list = btn.parentNode.querySelector(".shot-notes");
      notesEl.innerHTML = list ? list.innerHTML : "";
      status.textContent = "";
      var i = shots.indexOf(btn);
      if (pos) pos.textContent = (i + 1) + " / " + shots.length;
      if (prevBtn) prevBtn.disabled = i <= 0;
      if (nextBtn) nextBtn.disabled = i >= shots.length - 1;
      showSel();
      if (!dlg.open) dlg.showModal();
    };
    // Left / Right walk the gallery while the dialog is open; not while a comment is being written
    var step = function (d) {
      var i = shots.indexOf(current) + d;
      if (current && i >= 0 && i < shots.length) open(shots[i]);
    };
    if (prevBtn) prevBtn.addEventListener("click", function () { step(-1); });
    if (nextBtn) nextBtn.addEventListener("click", function () { step(1); });
    dlg.addEventListener("keydown", function (ev) {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      var t = ev.target;
      if (t && /^(TEXTAREA|INPUT)$/.test(t.tagName) && t.value) return;
      ev.preventDefault();
      step(ev.key === "ArrowLeft" ? -1 : 1);
    });
    gal.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-shot]");
      if (b && !dlg.contains(b)) open(b);
      if (ev.target.closest("[data-shot-close]")) dlg.close();
    });
    dlg.addEventListener("click", function (ev) { if (ev.target === dlg) dlg.close(); });  // the backdrop
    big.addEventListener("load", showSel);
    window.addEventListener("resize", showSel);
    stage.addEventListener("pointerdown", function (ev) {
      if (ev.button !== 0 || !big.naturalWidth) return;
      ev.preventDefault();
      drag = at(ev);
      sel = { x: drag.x, y: drag.y, w: 0, h: 0 };
      stage.setPointerCapture(ev.pointerId);
      showSel();
    });
    stage.addEventListener("pointermove", function (ev) {
      if (!drag) return;
      var p = at(ev);
      sel = { x: Math.min(p.x, drag.x), y: Math.min(p.y, drag.y), w: Math.abs(p.x - drag.x), h: Math.abs(p.y - drag.y) };
      showSel();
    });
    stage.addEventListener("pointerup", function () {
      if (!drag) return;
      drag = null;
      if (sel.w < 6 && sel.h < 6) sel = { x: sel.x, y: sel.y, w: 0, h: 0 };  // a click: a point
      showSel();
      sform.querySelector("textarea").focus();
    });

    var cropBlob = function () {
      var W = big.naturalWidth, H = big.naturalHeight;
      var r = sel || { x: 0, y: 0, w: W, h: H };
      var c = r.w || r.h ? { x: r.x, y: r.y, w: Math.max(r.w, 1), h: Math.max(r.h, 1) }
        : { x: Math.max(0, Math.min(W - POINT, r.x - POINT / 2)), y: Math.max(0, Math.min(H - POINT, r.y - POINT / 2)),
            w: Math.min(POINT, W), h: Math.min(POINT, H) };
      var cv = document.createElement("canvas");
      cv.width = c.w;
      cv.height = c.h;
      cv.getContext("2d").drawImage(big, c.x, c.y, c.w, c.h, 0, 0, c.w, c.h);
      return new Promise(function (ok, bad) {
        cv.toBlob(function (b) { if (b) ok({ blob: b, rect: r }); else bad(new Error("could not crop the image")); }, "image/png");
      });
    };
    sform.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var ta = sform.querySelector("textarea"), btn = sform.querySelector("button[type=submit]");
      if (!ta.value.trim() || !current) return;
      btn.disabled = true;
      status.textContent = "Sending…";
      var shot = current;
      cropBlob().then(function (c) {
        return upload(c.blob).then(function (u) {
          var body = new URLSearchParams({ task: gal.getAttribute("data-task"), image: shot.getAttribute("data-shot"),
            rect: [c.rect.x, c.rect.y, c.rect.w, c.rect.h].join(","), size: big.naturalWidth + "," + big.naturalHeight,
            crop: u.name, text: ta.value });
          return fetch("/comment", { method: "POST", body: body }).then(function (r) {
            return r.json().then(function (j) { if (!r.ok || j.error) throw new Error(j.error || "not sent"); return { j: j, u: u, rect: c.rect }; });
          });
        });
      }).then(function (res) {
        var li = document.createElement("li");
        li.className = "shot-note";
        var img = document.createElement("img");
        img.src = res.u.url;
        img.alt = "commented region";
        var span = document.createElement("span");
        span.className = "shot-note-body";
        var r = res.rect;
        span.textContent = res.j.at + " to " + res.j.to + " " + (r.w || r.h ? r.w + "×" + r.h + " at " + r.x + "," + r.y : "point " + r.x + "," + r.y) + " ";
        var t = document.createElement("span");
        t.className = "shot-note-text";
        t.textContent = res.j.text;
        span.appendChild(t);
        li.appendChild(img);
        li.appendChild(span);
        notesEl.appendChild(li);
        var list = shot.parentNode.querySelector(".shot-notes");
        if (list) list.appendChild(li.cloneNode(true));
        var badge = shot.querySelector(".shot-count");
        if (!badge) { badge = document.createElement("span"); badge.className = "shot-count num"; badge.textContent = "0"; shot.appendChild(badge); }
        badge.textContent = String(Number(badge.textContent) + 1);
        ta.value = "";
        sel = null;
        showSel();
        status.textContent = "Sent to " + res.j.to;
      }).catch(function (err) {
        status.textContent = err.message;
      }).then(function () { btn.disabled = false; });
    });
  }

  // ------------------------------------------------------------ settings: every change saves at once
  // One field per request to /settings.json; the row shows a small tick for a moment, a screen reader hears
  // "Saved". A refused value shows its sentence in the row and the control goes back to what is stored.

  var savedTick = function (el, word) {
    var row = el.closest("[data-set-row]");
    if (!row) return;
    var err = row.querySelector("[data-set-err]");
    if (err) err.textContent = "";
    row.classList.remove("is-error");
    row.classList.remove("is-saved");
    void row.offsetWidth;  // restart the fade when two changes come close together
    row.classList.add("is-saved");
    clearTimeout(row._tick);
    row._tick = setTimeout(function () { row.classList.remove("is-saved"); }, 1600);
    var status = document.querySelector("[data-settings-status]");
    var label = row.querySelector(".set-label");
    if (status) status.textContent = word + (label ? ": " + label.textContent : "");
  };
  var settingsForm = document.querySelector("form[data-settings]");
  var needsSync = function () {
    document.querySelectorAll("[data-needs]").forEach(function (row) {
      var dep = settingsForm.querySelector('input[type="checkbox"][name="' + row.getAttribute("data-needs") + '"]');
      var off = dep && !dep.checked;
      row.toggleAttribute("data-off", !!off);
      row.querySelectorAll("input, select").forEach(function (c) { c.disabled = !!off; });
    });
  };
  if (settingsForm) {
    needsSync();
    // delegated, by form owner: a field outside the form (form="settings-form", the Manager model) saves the same way
    document.addEventListener("change", function (ev) {
      var el = ev.target;
      if (el.form !== settingsForm || !el.name || el.type === "hidden") return;
      if (el.type === "time" && !el.value) return;  // half-typed time: wait for a full HH:MM
      var value = el.type === "checkbox" ? (el.checked ? "true" : "false") : el.value;
      var body = new URLSearchParams();
      body.set(el.name, value);
      var stamp = settingsForm.querySelector("input[name=loaded]");
      if (stamp && stamp.value) body.set("loaded", stamp.value);
      fetch("/settings.json", { method: "POST", body: body, headers: { "Content-Type": "application/x-www-form-urlencoded" } })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
        .then(function (res) {
          if (!res.ok) throw new Error(res.j.error || "Not saved");
          var stored = res.j.settings[el.name];
          if (stamp && res.j.stamp) stamp.value = res.j.stamp;
          if (el.type === "checkbox") el.checked = stored === true;
          else if (el.type !== "radio") el.value = String(stored);
          needsSync();
          savedTick(el, "Saved");
          // the Manager block says at once whether a saved value needs a manager restart (it is a live region)
          if (/^manager_(model|compact_tokens)$/.test(el.name) && window.__owRefreshSoon) window.__owRefreshSoon();
        })
        .catch(function (err) {
          var row = el.closest("[data-set-row]");
          if (!row) return;
          row.classList.add("is-error");
          var box = row.querySelector("[data-set-err]");
          if (box) box.textContent = err.message === "Failed to fetch" ? "Not saved: the console is unreachable" : err.message;
          if (el.type === "checkbox") el.checked = !el.checked;
          needsSync();
        });
    });
  }

  // ------------------------------------------------------------ notifications and the tab icon
  // The page carries the state it was built from (data-snap); /notify.json answers with what changed since then, so
  // nothing that was already there when the page loaded is announced. The poll runs while the tab is hidden too (that
  // is when a notification matters); it also colours the tab icon: red needs you, green running, grey idle.

  var bell = document.querySelector("[data-bell]");
  var canNotify = "Notification" in window;
  var notifyOn = function () { return canNotify && Notification.permission === "granted" && localStorage.getItem("ow-notify") === "on"; };
  // The switch lives on the Settings page (Notifications); the poll below runs on every page once it is on.
  var drawBell = function () {
    if (!bell) return;
    var on = notifyOn();
    var word = !canNotify ? "Not supported in this browser." : Notification.permission === "denied" ? "Blocked in the browser's site settings."
      : on ? "On: a banner when something needs you." : "A banner when something needs you.";
    bell.checked = on;
    bell.disabled = !canNotify || Notification.permission === "denied";
    var note = document.querySelector("[data-bell-note]");
    if (note) note.textContent = word;
  };
  if (bell) {
    bell.addEventListener("click", function () {
      if (!canNotify) return;
      if (notifyOn()) { localStorage.setItem("ow-notify", "off"); drawBell(); savedTick(bell, "Saved"); return; }
      var enable = function (p) { if (p === "granted") { localStorage.setItem("ow-notify", "on"); savedTick(bell, "Saved"); } drawBell(); };
      if (Notification.permission === "default") {
        var r = Notification.requestPermission(enable);  // the callback form for older Safari, the promise for the rest
        if (r && r.then) r.then(enable);
      } else enable(Notification.permission);
    });
    window.addEventListener("storage", function (ev) { if (ev.key === "ow-notify") drawBell(); });
    drawBell();
  }

  // The sound alert: a short two-note tone made by the page (Web Audio, no file fetched), on until switched off
  // (ow-sound in localStorage). It needs no OS permission, so it sounds while macOS hides the browser's banners.
  // Browsers start audio only after a click or key on the page: the first one unlocks it.
  var soundOn = function () { return localStorage.getItem("ow-sound") !== "off"; };
  var audio = null;
  var audioCtx = function () {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    if (!audio) {
      try { audio = new AC(); } catch (e) { return null; }
    }
    if (audio.state === "suspended") audio.resume().catch(function () { /* no click on the page yet */ });
    return audio;
  };
  var unlock = function () {
    audioCtx();
    document.removeEventListener("pointerdown", unlock, true);
    document.removeEventListener("keydown", unlock, true);
  };
  document.addEventListener("pointerdown", unlock, true);
  document.addEventListener("keydown", unlock, true);
  // Tried at once: Chrome lets the page start audio without a new click when the site has Sound: Allow, enough media
  // engagement, or a click on a link of this site led here.
  if (soundOn()) audioCtx();
  var chime = function () {
    var c = audioCtx();
    if (!c) return;
    var t = c.currentTime + 0.02;
    [[880, 0], [1320, 0.13]].forEach(function (note) {
      var o = c.createOscillator(), g = c.createGain(), at = t + note[1];
      o.type = "sine";
      o.frequency.value = note[0];
      g.gain.setValueAtTime(0.0001, at);
      g.gain.exponentialRampToValueAtTime(0.18, at + 0.015);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.28);
      o.connect(g);
      g.connect(c.destination);
      o.start(at);
      o.stop(at + 0.3);
    });
  };
  var soundBox = document.querySelector("[data-sound]");
  if (soundBox) {
    soundBox.checked = soundOn();
    soundBox.addEventListener("change", function () {
      localStorage.setItem("ow-sound", soundBox.checked ? "on" : "off");
      if (soundBox.checked) chime();
      savedTick(soundBox, "Saved");
    });
  }
  window.addEventListener("storage", function (ev) {
    if (ev.key !== "ow-sound") return;
    if (soundBox) soundBox.checked = soundOn();
  });

  var POOL = { needs: "#e5484d", running: "#30b453", idle: "#8e8e93" };
  var poolNow = "";
  var setPool = function (pool) {
    if (!POOL[pool] || pool === poolNow) return;
    poolNow = pool;
    var cv = document.createElement("canvas");
    cv.width = cv.height = 64;
    var g = cv.getContext("2d"), k = 64 / 14;  // the favicon.svg mark: ring r6 stroke 2, dot r3, in a 14 unit box
    g.strokeStyle = g.fillStyle = POOL[pool];
    g.lineWidth = 2 * k;
    g.beginPath(); g.arc(7 * k, 7 * k, 6 * k, 0, 2 * Math.PI); g.stroke();
    g.beginPath(); g.arc(7 * k, 7 * k, 3 * k, 0, 2 * Math.PI); g.fill();
    var url = cv.toDataURL("image/png");
    document.querySelectorAll('link[rel="icon"]').forEach(function (l) { l.parentNode.removeChild(l); });
    var link = document.createElement("link");
    link.rel = "icon";
    link.type = "image/png";
    link.href = url;
    link.setAttribute("data-pool", pool);
    document.head.appendChild(link);
    var mark = document.querySelector(".brand-mark");  // the dock's logo follows the tab icon; red without JavaScript
    if (mark) mark.setAttribute("data-pool", pool);
  };

  var seen = function (key) {
    // one notification per event across tabs: the first tab to claim the key shows it
    var now = Date.now(), map = {};
    try { map = JSON.parse(localStorage.getItem("ow-notified") || "{}"); } catch (e) { map = {}; }
    Object.keys(map).forEach(function (k) { if (now - map[k] > 6 * 3600 * 1000) delete map[k]; });
    var had = Object.prototype.hasOwnProperty.call(map, key);
    map[key] = now;
    localStorage.setItem("ow-notified", JSON.stringify(map));
    return had;
  };
  // The server sends only what needs you (a Decision queue line, a merge approval): a worker's
  // report, a merge or a stopped manager never notify or chime. The per-kind choice is gone, and so is what an older page
  // kept of it in this browser (a kind switched off there would otherwise stay silent with no switch to turn it on).
  try { localStorage.removeItem("ow-notify-off"); } catch (e) { /* storage off: nothing kept */ }
  var show = function (ev) {
    if (seen(ev.key + "@" + Math.floor(Date.now() / 600000))) return false;  // not again within ten minutes
    if (!notifyOn()) return true;  // the sound alert alone
    try {
      var n = new Notification(ev.title, { body: ev.body, tag: ev.key, icon: "/static/favicon-32.png" });
      n.onclick = function () { window.focus(); if (ev.url) location.href = ev.url; n.close(); };
    } catch (e) { /* the browser could not show it */ }
    return true;
  };
  // What a poll brought: a notification per new event, one tone for all of them (only in the tab that claimed them).
  var alerting = function () { return notifyOn() || soundOn(); };
  var announce = function (events) {
    if (!alerting()) return;
    var fresh = (events || []).filter(show);
    if (fresh.length && soundOn()) chime();
  };

  // The app.js this page runs (its ?v=, a hash of the file). After a rebuild the server serves a newer one: the live
  // refresh swaps regions but never scripts, so a tab left open would keep the old code. It reloads itself once it is
  // hidden and nothing typed or opened would be lost.
  var appV = (function () {
    var el = document.querySelector('script[src*="/static/app.js"]');
    var m = el && /[?&]v=([^&]+)/.exec(el.getAttribute("src"));
    return m ? m[1] : "";
  })();
  var staleApp = function (v) {
    if (!v || !appV || v === appV || document.visibilityState !== "hidden") return;
    if (document.querySelector("dialog[open]")) return;
    var typed = Array.prototype.some.call(document.querySelectorAll("textarea, input[type=text], input:not([type])"),
      function (f) { return f.value !== f.defaultValue; });
    if (!typed) location.reload();
  };

  var snapId = document.body.getAttribute("data-snap");
  if (snapId) setPool(document.body.getAttribute("data-pool"));

  // ------------------------------------------------------------ write to the manager: the task header's dialog
  // Without JavaScript the header link reloads the page with the dialog open in place (?compose=1); with it, the
  // dialog opens as a modal over the page. Escape and a click on the backdrop close it; what was typed stays.

  var compose = document.querySelector("dialog[data-compose]");
  if (compose) {
    // An Answer button opens it for one question: ref "worker <name>" and the text starts "re: <question words>:";
    // Write to the manager opens it plain again (ref "-"). Switching between the two starts the text afresh.
    var openCompose = function (btn) {
      var ta = compose.querySelector("textarea"), ref = compose.querySelector("input[name=ref]");
      if (btn && ref) {
        var want = btn.getAttribute("data-ref") || "-", pre = btn.getAttribute("data-re") || "";
        if (ref.value !== want) {
          ref.value = want;
          if (ta) ta.value = pre ? pre + " " : "";
        } else if (ta && pre && ta.value.indexOf(pre) !== 0) {
          ta.value = pre + " " + ta.value;
        }
      }
      if (compose.open) compose.close();
      compose.showModal();
      if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
    };
    if (compose.open) openCompose();  // ?compose=1: the same dialog, as a modal
    document.addEventListener("click", function (ev) {
      var opener = ev.target.closest("[data-compose-open]");
      if (opener) { ev.preventDefault(); openCompose(opener); return; }
      if (ev.target.closest("[data-compose-close]")) { ev.preventDefault(); compose.close(); return; }
      if (ev.target === compose) {  // the backdrop, not the dialog's own padding
        var r = compose.getBoundingClientRect();
        if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) compose.close();
      }
    });
  }

  // ------------------------------------------------------------ the task's journal, over the page
  // The menu's Journal link opens the dialog and fills it from the /journal page (its article); the link itself still
  // works without JavaScript or when that fetch fails. Closing returns the focus to the menu.
  var journal = document.querySelector("dialog[data-journal]");
  if (journal) {
    var jBody = journal.querySelector("[data-journal-body]"), jOpener = null;
    var openJournal = function (link) {
      jOpener = link.closest("details.menu") ? link.closest("details.menu").querySelector("summary") : link;
      var menu = link.closest("details.menu");
      if (menu) menu.open = false;
      journal.querySelector("[data-journal-page]").href = link.href;
      fetch(link.href, { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.text();
      }).then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        var art = doc.querySelector("main article"), h1 = doc.querySelector("main h1"), at = doc.querySelector("main .page-head .num");
        if (!art) throw new Error("no journal");
        journal.querySelector("[data-journal-title]").textContent = h1 ? h1.textContent : "Journal";
        journal.querySelector("[data-journal-time]").textContent = at ? at.textContent : "";
        jBody.innerHTML = art.innerHTML;
        jBody.scrollTop = 0;
        if (!journal.open) journal.showModal();
        jBody.focus();
      }).catch(function () { location.href = link.href; });
    };
    journal.addEventListener("close", function () { if (jOpener) jOpener.focus(); });
    document.addEventListener("click", function (ev) {
      var link = ev.target.closest("[data-journal-open]");
      if (link && !ev.metaKey && !ev.ctrlKey && !ev.shiftKey) { ev.preventDefault(); openJournal(link); return; }
      if (ev.target.closest("[data-journal-close]")) { journal.close(); return; }
      if (ev.target === journal) {  // the backdrop, not the dialog's own padding
        var r = journal.getBoundingClientRect();
        if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) journal.close();
      }
    });
  }

  // ------------------------------------------------------------ the Daily digest, over the page
  // A digest line (Dashboard, Tasks, /preview) opens the dialog and fills it from /digest?d=<date>&part=1; the x,
  // Escape (the dialog's own) and a click outside close it, and the page is exactly where it was (no navigation, the
  // focus back on the line without scrolling). The link still works in a new tab, without JavaScript or when the fetch
  // fails. On /preview the sample is already inside (data-digest-static): nothing is fetched.
  var digestDlg = document.querySelector("dialog[data-digest-dialog]");
  if (digestDlg) {
    var dBody = digestDlg.querySelector("[data-digest-body]"), dOpener = null;
    var showDigest = function () {
      dBody.scrollTop = 0;
      if (!digestDlg.open) digestDlg.showModal();
      dBody.focus({ preventScroll: true });
    };
    var openDigest = function (link) {
      dOpener = link;
      if (digestDlg.hasAttribute("data-digest-static")) { showDigest(); return; }
      var u = new URL(link.href, location.href);
      u.searchParams.set("part", "1");
      fetch(u.pathname + u.search, { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.text();
      }).then(function (html) {
        dBody.innerHTML = html;
        digestDlg.setAttribute("data-digest-date", link.getAttribute("data-digest-date") || "");
        showDigest();
      }).catch(function () { location.href = link.href; });
    };
    digestDlg.addEventListener("close", function () {
      if (dOpener && document.contains(dOpener)) dOpener.focus({ preventScroll: true });
      dOpener = null;
    });
    document.addEventListener("click", function (ev) {
      var link = ev.target.closest && ev.target.closest("a[data-digest-open]");
      if (link && ev.button === 0 && !ev.metaKey && !ev.ctrlKey && !ev.shiftKey && !ev.altKey) {
        ev.preventDefault();
        openDigest(link);
        return;
      }
      if (ev.target.closest && ev.target.closest("[data-digest-close]")) { digestDlg.close(); return; }
      if (ev.target === digestDlg) {  // the backdrop, not the dialog's own padding
        var r = digestDlg.getBoundingClientRect();
        if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) digestDlg.close();
      }
    });
  }

  // ------------------------------------------------------------ rows that open to show all their text
  // Several PRs on a row fold into one "N PRs" chip (views.pr_chips): hover shows them (CSS); a click or Enter pins
  // the popover open (touch, and so it does not vanish while the pointer moves), a click elsewhere or Esc closes it.
  document.addEventListener("click", function (ev) {
    var stack = ev.target.closest("[data-pr-stack]");
    document.querySelectorAll("[data-pr-stack].is-open").forEach(function (s) { if (s !== stack) s.classList.remove("is-open"); });
    if (stack && !ev.target.closest(".chips-pop")) { stack.classList.toggle("is-open"); ev.preventDefault(); }
  });
  document.addEventListener("keydown", function (ev) {
    var stack = ev.target.closest && ev.target.closest("[data-pr-stack]");
    if (!stack) return;
    if (ev.key === "Enter" || ev.key === " ") { stack.classList.toggle("is-open"); ev.preventDefault(); }
    if (ev.key === "Escape") { stack.classList.remove("is-open"); stack.blur(); }
  });

  // A timeline row with more to say (data-expand, its full text in the aria-controls block) and a clamped text that
  // is really cut (data-expand-auto: made focusable here only then) open on click, Enter or Space; a second one
  // closes them. A click that ends a text selection or lands on a link or button does nothing. The live refresh
  // keeps the open ones open by key (keepOpen).
  var setOpen = function (el, open) {
    el.classList.toggle("is-open", open);
    el.setAttribute("aria-expanded", open ? "true" : "false");
    var id = el.getAttribute("aria-controls"), more = id && document.getElementById(id);
    if (more) more.hidden = !open;
  };
  var armAuto = function (root) {
    root.querySelectorAll("[data-expand-auto]").forEach(function (el) {
      if (el.classList.contains("is-open")) return;
      if (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1) {
        el.tabIndex = 0;
        el.setAttribute("aria-expanded", "false");
      } else {
        el.removeAttribute("tabindex");
        el.removeAttribute("aria-expanded");
      }
    });
  };
  var expander = function (t) {
    var el = t && t.closest ? t.closest("[data-expand]") : null;
    return el && el.hasAttribute("aria-expanded") ? el : null;
  };
  document.addEventListener("click", function (ev) {
    var el = expander(ev.target);
    if (!el || ev.target.closest("a, button, input, textarea, select, label")) return;
    if (window.getSelection && String(window.getSelection())) return;
    setOpen(el, !el.classList.contains("is-open"));
  });
  document.addEventListener("keydown", function (ev) {
    if ((ev.key !== "Enter" && ev.key !== " ") || !ev.target.matches || !ev.target.matches("[data-expand][aria-expanded]")) return;
    ev.preventDefault();
    setOpen(ev.target, !ev.target.classList.contains("is-open"));
  });
  var keepOpen = function (cur, fill) {
    var keys = Array.prototype.map.call(cur.querySelectorAll("[data-expand].is-open"), function (x) { return x.getAttribute("data-expand"); });
    var a = document.activeElement, focusKey = a && cur.contains(a) && a.getAttribute("data-expand");
    var navKey = a && cur.contains(a) && a.getAttribute("data-dec-nav");
    fill();
    var nav = navKey && cur.querySelector('a[data-dec-nav="' + CSS.escape(navKey) + '"]:not(.is-off)');
    if (nav) nav.focus({ preventScroll: true });
    keys.forEach(function (k) {
      var x = cur.querySelector('[data-expand="' + CSS.escape(k) + '"]');
      if (x) { x.tabIndex = 0; setOpen(x, true); }
    });
    armAuto(cur);
    var f = focusKey && cur.querySelector('[data-expand="' + CSS.escape(focusKey) + '"]');
    if (f) f.focus({ preventScroll: true });
  };
  armAuto(document);
  var resizeTimer = null;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () { armAuto(document); }, 200);
  });

  // ------------------------------------------------------------ the compact timeline's Show all
  // A Done or Parked task's timeline shows its milestones; Show all brings back every row. The choice belongs to this
  // browser (ow-tl-all): theme.js puts it on <html> before the first paint, so a live refresh or a reload keeps it.
  var TL_KEY = "ow-tl-all";
  var tlPressed = function () {
    var on = document.documentElement.hasAttribute("data-tl-all");
    document.querySelectorAll("[data-tl-all]").forEach(function (b) { b.setAttribute("aria-pressed", on ? "true" : "false"); });
  };
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("button[data-tl-all]");
    if (!b) return;
    var on = !document.documentElement.hasAttribute("data-tl-all");
    document.documentElement.toggleAttribute("data-tl-all", on);
    try { if (on) localStorage.setItem(TL_KEY, "1"); else localStorage.removeItem(TL_KEY); } catch (e) { /* storage off: this page only */ }
    tlPressed();
  });
  window.addEventListener("storage", function (e) {
    if (e.key !== TL_KEY) return;
    document.documentElement.toggleAttribute("data-tl-all", e.newValue === "1");
    tlPressed();
  });
  tlPressed();

  // ------------------------------------------------------------ the Need you block: one item per page
  // Every page is in the HTML (all but one hidden); previous / next and the Left / Right arrow keys show another one
  // without a load. The page shown goes into the address (?dec=<hash>): the live refresh fetches this address, so the
  // server renders the same page after a swap, and a line that closed meanwhile falls back to the first. The arrows
  // page while no field has the focus or the focused one is empty (the prompt has the focus on load); never past
  // either end.
  var decPages = function (root) { return Array.prototype.slice.call(root.querySelectorAll("li[data-dec]")); };
  var decShow = function (root, i) {
    var pages = decPages(root);
    if (!pages.length || i < 0 || i >= pages.length) return false;
    var id = function (k) { return pages[k].getAttribute("data-dec"); };
    pages.forEach(function (p, k) { p.hidden = k !== i; });
    var pos = root.querySelector("[data-dec-pos]");
    if (pos) pos.textContent = (i + 1) + " of " + pages.length;
    root.querySelectorAll("a[data-dec-nav]").forEach(function (a) {
      var k = i + (a.getAttribute("data-dec-nav") === "prev" ? -1 : 1), on = k >= 0 && k < pages.length;
      a.classList.toggle("is-off", !on);
      if (on) { a.removeAttribute("aria-disabled"); a.removeAttribute("tabindex"); }
      else { a.setAttribute("aria-disabled", "true"); a.setAttribute("tabindex", "-1"); }
      a.setAttribute("href", "/?dec=" + encodeURIComponent(id(on ? k : i)));
    });
    var u = new URL(location.href);
    u.searchParams.set("dec", id(i));
    history.replaceState(null, "", u.pathname + u.search + u.hash);
    return true;
  };
  var decStep = function (root, step) {
    var cur = decPages(root).findIndex(function (p) { return !p.hidden; });
    return decShow(root, Math.max(cur, 0) + step);
  };
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest("a[data-dec-nav]");
    if (!a || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
    ev.preventDefault();
    var root = a.closest("[data-live]") || document;
    decStep(root, a.getAttribute("data-dec-nav") === "prev" ? -1 : 1);
  });
  document.addEventListener("keydown", function (ev) {
    if ((ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") || ev.metaKey || ev.ctrlKey || ev.altKey || ev.shiftKey) return;
    if (document.querySelector("dialog[open]")) return;
    var f = document.activeElement;
    if (typing() && f.value) return;  // the caret moves in a field with text in it
    var list = decList();
    if (!list || decPages(list).length < 2) return;
    if (decStep(list.closest("[data-live]") || document, ev.key === "ArrowLeft" ? -1 : 1)) ev.preventDefault();
  });
  // The block the keys act on: the one holding the focus (Need you, Info), else the first on the page.
  var decList = function () {
    var a = document.activeElement;
    return (a && a.closest && a.closest("[data-decisions]")) || document.querySelector("[data-decisions]");
  };
  // Esc closes the current item: an open Other answer folds back first; else an item with a Close (info, an answered
  // question, the Daily digest, also on the digest's own page) is closed. A question that waits for an answer has no
  // Close and stays. Enter sends the current form (textarea[data-submit-enter]: the prompt, Other answer).
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape" || ev.metaKey || ev.ctrlKey || ev.altKey || ev.shiftKey || ev.isComposing) return;
    if (document.querySelector("dialog[open]") || document.querySelector("details.reveal[open], details.menu[open]")) return;
    var a = document.activeElement;
    if (a && a.id === "idea") return;  // the prompt keeps its text
    var card = a && a.closest && a.closest(".dec-digest");
    var list = card ? null : decList();
    var cur = list ? decPages(list).filter(function (p) { return !p.hidden; })[0] : null;
    var root = card || cur || document.querySelector(".digest-head, .dec-digest");
    if (!root) return;
    var other = root.querySelector("details.dec-other[open]");
    if (other) {
      other.open = false;
      var sum = other.querySelector("summary");
      if (sum) sum.focus({ preventScroll: true });
      ev.preventDefault();
      return;
    }
    var close = root.querySelector("[data-close-item]");
    if (close) { ev.preventDefault(); close.click(); }
  });

  // ------------------------------------------------------------ the manager's Start / Stop / Restart (Settings)
  // The bridge answers as soon as it has started the command, before the manager's state has changed, so the page the
  // post returns to still reads the old state. A confirmed form[data-optimistic] shows its word at once ("Stopping…"),
  // the dot waiting, the block's buttons off, and the fast refresh (data-manager-state stopping or booting); the
  // promise rides across the post's redirect in sessionStorage and holds while the refreshed state is still the one
  // it was confirmed from: the first refresh that brings another state replaces the block (the region's server copy
  // is kept, so an unchanged refresh leaves the word alone). A refused post or 90 s without a change drop it.
  var MGR_KEY = "ow-mgr-pending", MGR_TTL = 90000;
  var MGR_FAST = { starting: "booting", stopping: "stopping", restarting: "stopping" };
  var mgrState = function () { return document.querySelector('[data-live="manager"] [data-manager-state]'); };
  var mgrPending = function () {
    try { return JSON.parse(sessionStorage.getItem(MGR_KEY) || "null"); } catch (e) { return null; }
  };
  var mgrForget = function () { try { sessionStorage.removeItem(MGR_KEY); } catch (e) { /* private mode */ } };
  var mgrShow = function (p) {
    var st = mgrState(), reg = st && st.closest("[data-live]");
    if (!st || !MGR_FAST[p.kind]) return;
    if (reg.__server === undefined) reg.__server = reg.innerHTML;
    st.setAttribute("data-manager-state", MGR_FAST[p.kind]);
    st.setAttribute("data-optimistic-state", p.kind);
    st.innerHTML = '<span class="dot dot-waiting" aria-hidden="true"></span>' + p.word.replace(/[<&]/g, "");
    reg.querySelectorAll("details.confirm > summary, button[type=submit]").forEach(function (b) {
      b.classList.add("is-pending-off");
      b.setAttribute("aria-disabled", "true");
      b.setAttribute("tabindex", "-1");
    });
  };
  // on load and after every refresh of the block: keep the promise while the real state is still the old one
  var mgrCheck = function () {
    var p = mgrPending(), st = mgrState();
    if (!p) return;
    if (refused || !st || Date.now() - p.at > MGR_TTL || st.getAttribute("data-manager-state") !== p.from) { mgrForget(); return; }
    mgrShow(p);
    clearTimeout(mgrCheck.timer);
    mgrCheck.timer = setTimeout(function () {  // nothing changed in time: the real block again
      var s = mgrState(), reg = s && s.closest("[data-live]");
      mgrForget();
      if (s && s.hasAttribute("data-optimistic-state") && reg.__server !== undefined) reg.innerHTML = reg.__server;
    }, Math.max(MGR_TTL - (Date.now() - p.at), 0));
  };
  document.addEventListener("submit", function (ev) {
    var form = ev.target, kind = form.getAttribute && form.getAttribute("data-optimistic");
    var st = mgrState();
    if (!kind || ev.defaultPrevented || !st || !form.closest('[data-live="manager"]')) return;
    var p = { kind: kind, word: form.getAttribute("data-pending") || "", from: st.getAttribute("data-manager-state"), at: Date.now() };
    try { sessionStorage.setItem(MGR_KEY, JSON.stringify(p)); } catch (e) { /* private mode: this page only */ }
    setTimeout(function () { mgrShow(p); }, 0);  // after the generic handler has disabled the buttons
  });
  mgrCheck();

  // ------------------------------------------------------------ live regions
  // Every [data-live=<key>] region is re-fetched every few seconds and swapped by key, one region at a time; a
  // region with an open disclosure, the focus or a half-written field inside it waits for the next tick. The
  // Dashboard prompt sits outside every region, so typing there never stops the rest from updating.

  var busy = function (el) {
    if (el.querySelector("details[open], dialog[open]")) return true;
    var a = document.activeElement;
    // an opened row or a focused answer chip does not hold the refresh (keepOpen puts the focus back)
    if (a && a !== document.body && el.contains(a) && !a.matches("[data-expand]")
        && !a.matches("[data-dec-nav]")) return true;
    return Array.prototype.some.call(
      el.querySelectorAll("textarea, input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select"),
      function (f) { return f.tagName === "SELECT" ? Array.prototype.some.call(f.options, function (o) { return o.selected !== o.defaultSelected; }) : f.value !== f.defaultValue; });
  };
  // One request per page per tick, never more: while the tab is visible the page re-fetches itself every 10 s
  // (X-OW-Since asks the server to put the notifications since the page's state into the X-OW-Events header of the
  // same response); while it is hidden nothing is fetched, except a notification check every 30 s when
  // notifications or the sound alert are on. Errors back off (doubling, up to 2 minutes).
  var TICK = 10000, HIDDEN_TICK = 30000, MAX_TICK = 120000;
  // While the manager boots or wraps up (Settings), its block follows every few seconds instead of every ten.
  var FAST_TICK = 4000;
  var liveTick = function () {
    return document.querySelector('[data-manager-state="booting"], [data-manager-state="stopping"]') ? FAST_TICK : TICK;
  };
  var hasLive = !!document.querySelector("[data-live]");
  var delay = TICK, timer = null, inflight = false;
  // The region hashes the page holds (data-regions on <body>, "key:hash ..."): sent with each refresh as X-OW-Have,
  // so the server sends only the regions that changed, or 304 when its ETag still matches (nothing changed at all).
  var parseRegions = function (attr) {
    var out = {};
    (attr || "").split(" ").forEach(function (p) { var i = p.indexOf(":"); if (i > 0) out[p.slice(0, i)] = p.slice(i + 1); });
    return out;
  };
  var have = parseRegions(document.body.getAttribute("data-regions"));
  var etag = "";
  var swap = function (html) {
    var doc = new DOMParser().parseFromString(html, "text/html");
    var fresh_ = parseRegions(doc.body && doc.body.getAttribute("data-regions"));
    var held = false;  // a region that changed but waits (busy): the next refresh must not get a 304
    document.querySelectorAll("[data-live]").forEach(function (cur) {
      var key = cur.getAttribute("data-live");
      var fresh = doc.querySelector('[data-live="' + key + '"]');
      if (!fresh) return;  // unchanged since the hash the page sent
      if (busy(cur)) { held = true; return; }
      // compared with the server's last copy, not the page: an opened row or an armed clamp is not a change
      var last = cur.__server !== undefined ? cur.__server : cur.innerHTML;
      if (last !== fresh.innerHTML) {
        cur.__server = fresh.innerHTML;
        keepOpen(cur, function () { cur.innerHTML = fresh.innerHTML; });
        if (key === "manager") mgrCheck();  // a pending Stop / Restart holds until the state really changes
      }
      if (fresh_[key]) have[key] = fresh_[key];
    });
    swap.held = held;
    tlPressed();  // a swapped timeline's Show all button says what is on
    if (window.__owWorkerLive) window.__owWorkerLive();
    // the manager's dot on the dock's Settings item follows as well (the item carries the "Manager: <state>" title)
    var dot = document.querySelector("[data-manager-dot]"), freshDot = doc.querySelector("[data-manager-dot]");
    if (dot && freshDot) {
      dot.className = freshDot.className;
      var item = dot.closest("a"), freshItem = freshDot.closest("a");
      if (item && freshItem) item.title = freshItem.title;
    }
    // the watchdog pill: appears, changes or disappears with the bridge's checks
    // (not while its findings are open: the check times change every pass, the popover would close under the reader)
    var slot = document.querySelector("[data-wd-slot]"), freshSlot = doc.querySelector("[data-wd-slot]");
    if (slot && freshSlot && slot.innerHTML !== freshSlot.innerHTML && !slot.querySelector("details[open]")) slot.innerHTML = freshSlot.innerHTML;
    return doc.body;
  };
  var pageTick = function () {
    var headers = { "X-Requested-With": "refresh" };
    if (snapId) headers["X-OW-Since"] = snapId;
    headers["X-OW-Have"] = Object.keys(have).map(function (k) { return k + ":" + have[k]; }).join(" ");
    if (etag) headers["If-None-Match"] = etag;
    return fetch(location.href, { headers: headers, cache: "no-store" }).then(function (r) {
      if (r.status === 304) return;  // nothing changed: no body, no swap, the normal pace
      if (!r.ok) return Promise.reject(r.status);
      var events = [];
      try { events = JSON.parse(r.headers.get("X-OW-Events") || "[]"); } catch (e) { events = []; }
      var tag = r.headers.get("ETag") || "";
      return r.text().then(function (html) {
        var body = swap(html);
        etag = swap.held ? "" : tag;
        if (body && body.getAttribute("data-snap")) {
          snapId = body.getAttribute("data-snap");
          setPool(body.getAttribute("data-pool"));
        }
        announce(events);
        if (body) staleApp(body.getAttribute("data-app"));
      });
    });
  };
  var notifyTick = function () {
    return fetch("/notify.json?since=" + encodeURIComponent(snapId), { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
      .then(function (j) {
        snapId = j.id;
        setPool(j.pool);
        announce(j.events);
        staleApp(j.app);
      });
  };
  var tick = function () {
    timer = null;
    var visible = document.visibilityState === "visible";
    var job = null;
    if (!inflight) {
      if (visible && hasLive) job = pageTick;
      else if (snapId && (visible || alerting())) job = notifyTick;
    }
    if (!job) { schedule(visible ? liveTick() : HIDDEN_TICK); return; }
    inflight = true;
    job().then(function () { delay = visible ? liveTick() : HIDDEN_TICK; },
               function () { delay = Math.min(Math.max(delay, TICK) * 2, MAX_TICK); })
      .then(function () { inflight = false; schedule(delay); });
  };
  var schedule = function (ms) {
    if (timer) clearTimeout(timer);
    timer = setTimeout(tick, ms);
  };
  // a refresh now instead of at the next tick (after a change the live regions depend on)
  window.__owRefreshSoon = function () { if (hasLive && !inflight) schedule(150); };
  if (hasLive || snapId) {
    schedule(liveTick());
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible" && !inflight) schedule(300);  // catch up once on return
    });
  }
})();
