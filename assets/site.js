/* Fair Code - shared behaviour: theme, nav, scroll reveals, count-ups, code copy. */
(function () {
  'use strict';
  var doc = document;
  var root = doc.documentElement;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* Theme ------------------------------------------------------------ */
  function setTheme(next) {
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('fc-theme', next); } catch (e) {}
    doc.querySelectorAll('[data-theme-toggle]').forEach(function (btn) {
      btn.setAttribute('aria-label', next === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
    });
  }
  doc.querySelectorAll('[data-theme-toggle]').forEach(function (btn) {
    btn.setAttribute('aria-label', root.getAttribute('data-theme') === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
    btn.addEventListener('click', function () {
      setTheme(root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    });
  });

  /* Nav -------------------------------------------------------------- */
  var nav = doc.querySelector('[data-nav]');
  if (nav) {
    var burger = nav.querySelector('[data-nav-toggle]');
    var onScroll = function () { nav.classList.toggle('is-stuck', window.scrollY > 8); };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    var closeMenu = function () {
      nav.classList.remove('is-open');
      if (burger) { burger.setAttribute('aria-expanded', 'false'); burger.setAttribute('aria-label', 'Open menu'); }
    };
    if (burger) {
      burger.addEventListener('click', function () {
        var open = !nav.classList.contains('is-open');
        nav.classList.toggle('is-open', open);
        burger.setAttribute('aria-expanded', String(open));
        burger.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
      });
      nav.querySelectorAll('.nav-links a').forEach(function (a) { a.addEventListener('click', closeMenu); });
      doc.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeMenu(); });
      window.matchMedia('(min-width: 981px)').addEventListener('change', closeMenu);
    }
  }

  /* Reveal on scroll -------------------------------------------------- */
  var revealTargets = doc.querySelectorAll('[data-reveal], .hl, [data-observe]');
  if (reduce || !('IntersectionObserver' in window)) {
    revealTargets.forEach(function (el) { el.classList.add('is-in', 'is-on'); el.dispatchEvent(new CustomEvent('reveal')); });
  } else {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-in', 'is-on');
        entry.target.dispatchEvent(new CustomEvent('reveal'));
        io.unobserve(entry.target);
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });
    revealTargets.forEach(function (el) { io.observe(el); });
  }

  /* Count-up: <span data-count="86.77" data-decimals="2"> ---------------- */
  function countTo(el, to, decimals, ms) {
    var from = 0;
    var start = null;
    function frame(t) {
      if (start === null) start = t;
      var p = Math.min(1, (t - start) / ms);
      var eased = 1 - Math.pow(1 - p, 4);
      el.textContent = (from + (to - from) * eased).toFixed(decimals);
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  window.FairCode = window.FairCode || {};
  window.FairCode.countTo = countTo;
  window.FairCode.reduceMotion = reduce;
  doc.querySelectorAll('[data-count]').forEach(function (el) {
    var to = parseFloat(el.getAttribute('data-count'));
    var decimals = parseInt(el.getAttribute('data-decimals') || '0', 10);
    var final = to.toFixed(decimals);
    if (reduce) { el.textContent = final; return; }
    el.textContent = (0).toFixed(decimals);
    el.addEventListener('reveal', function () { countTo(el, to, decimals, 1400); });
  });

  /* Code copy buttons ------------------------------------------------- */
  doc.querySelectorAll('pre').forEach(function (pre) {
    if (pre.hasAttribute('data-no-copy') || pre.parentElement.classList.contains('code-wrap')) return;
    var wrap = doc.createElement('div');
    wrap.className = 'code-wrap';
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(pre);
    var btn = doc.createElement('button');
    btn.type = 'button';
    btn.className = 'copy-btn';
    btn.innerHTML = '<svg class="ico ico-sm" aria-hidden="true"><use href="#i-copy"/></svg><span>Copy</span>';
    btn.setAttribute('aria-label', 'Copy code to clipboard');
    btn.addEventListener('click', function () {
      var text = pre.innerText;
      var done = function () {
        btn.setAttribute('data-done', '');
        btn.querySelector('span').textContent = 'Copied';
        setTimeout(function () { btn.removeAttribute('data-done'); btn.querySelector('span').textContent = 'Copy'; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, function () {});
    });
    wrap.appendChild(btn);
  });

  /* "/" focuses the page search --------------------------------------- */
  var search = doc.querySelector('[data-search]');
  if (search) {
    doc.addEventListener('keydown', function (e) {
      var tag = (e.target.tagName || '').toLowerCase();
      if (e.key === '/' && tag !== 'input' && tag !== 'textarea' && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        search.focus();
      }
    });
  }
})();
