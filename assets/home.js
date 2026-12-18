/* Fair Code - home page interactions: the hero audit document and the strategy ladder. */
(function () {
  'use strict';
  var FC = window.FairCode || {};
  var reduce = FC.reduceMotion;

  function tween(el, from, to, decimals, ms) {
    if (reduce) { el.textContent = to.toFixed(decimals) + '%'; return; }
    var start = null;
    function frame(t) {
      if (start === null) start = t;
      var p = Math.min(1, (t - start) / ms);
      var e = 1 - Math.pow(1 - p, 4);
      el.textContent = (from + (to - from) * e).toFixed(decimals) + '%';
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  /* Hero: the audit document ------------------------------------------ */
  var doc = document.querySelector('[data-doc]');
  if (doc) {
    var num = function (n) { return parseFloat(doc.getAttribute(n)); };
    var S = {
      before: { a: num('data-a-before'), b: num('data-b-before'), gap: num('data-gap-before') },
      after: { a: num('data-a-after'), b: num('data-b-after'), gap: num('data-gap-after') }
    };
    var fills = { a: doc.querySelector('[data-fill="a"]'), b: doc.querySelector('[data-fill="b"]'), gap: doc.querySelector('[data-fill="gap"]') };
    var outs = { a: doc.querySelector('[data-out="a"]'), b: doc.querySelector('[data-out="b"]'), gap: doc.querySelector('[data-out="gap"]') };
    var note = doc.querySelector('[data-note]');
    var buttons = doc.querySelectorAll('[data-set]');
    var current = null;
    var touched = false;

    function set(state, first) {
      if (state === current) return;
      var prev = current ? S[current] : { a: 0, b: 0, gap: 0 };
      var next = S[state];
      current = state;
      doc.setAttribute('data-state', state);
      ['a', 'b', 'gap'].forEach(function (k) {
        fills[k].style.setProperty('--w', next[k]);
        tween(outs[k], prev[k], next[k], 2, first ? 1400 : 1100);
      });
      note.textContent = doc.getAttribute('data-note-' + state);
      buttons.forEach(function (b) { b.setAttribute('aria-checked', String(b.getAttribute('data-set') === state)); });
    }

    buttons.forEach(function (b) {
      b.addEventListener('click', function () { touched = true; set(b.getAttribute('data-set')); });
      b.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          touched = true;
          var to = current === 'before' ? 'after' : 'before';
          set(to);
          doc.querySelector('[data-set="' + to + '"]').focus();
        }
      });
    });

    // Initial render shows the "as trained" state, then runs the fix once on its own.
    outs.a.textContent = outs.b.textContent = outs.gap.textContent = '0.00%';
    window.setTimeout(function () { set('before', true); }, reduce ? 0 : 500);
    if (!reduce) {
      window.setTimeout(function () { if (!touched) set('after'); }, 4300);
    }
  }

  /* Ladder: pick a strategy, watch the gap move ------------------------ */
  var ladder = document.querySelector('[data-ladder]');
  if (ladder) {
    var opts = Array.prototype.slice.call(ladder.querySelectorAll('[data-gap]'));
    var viz = document.querySelector('[data-ladder-viz]');
    var fill = viz.querySelector('[data-ladder-fill]');
    var label = viz.querySelector('[data-ladder-label]');
    var readout = viz.querySelector('[data-ladder-readout]');
    var chips = viz.querySelectorAll('[data-cut-key]');
    var shown = 0;

    function pick(opt, focus) {
      opts.forEach(function (o) { o.setAttribute('aria-checked', String(o === opt)); o.tabIndex = o === opt ? 0 : -1; });
      var gap = parseFloat(opt.getAttribute('data-gap'));
      var cuts = (opt.getAttribute('data-cols') || '').split(' ').filter(Boolean);
      viz.style.setProperty('--w', gap);
      label.classList.toggle('is-inside', gap > 60);
      chips.forEach(function (c) { c.classList.toggle('is-cut', cuts.indexOf(c.getAttribute('data-cut-key')) > -1); });
      var from = shown;
      shown = gap;
      if (reduce) { label.textContent = gap.toFixed(1) + ' pts'; }
      else {
        var start = null;
        (function frame(t) {
          if (start === null) start = t;
          var p = Math.min(1, (t - start) / 900);
          label.textContent = (from + (gap - from) * (1 - Math.pow(1 - p, 4))).toFixed(1) + ' pts';
          if (p < 1) requestAnimationFrame(frame);
        })(performance.now());
      }
      readout.innerHTML = opt.getAttribute('data-readout');
      if (focus) opt.focus();
    }
    opts.forEach(function (o, i) {
      o.addEventListener('click', function () { pick(o); });
      o.addEventListener('keydown', function (e) {
        var d = e.key === 'ArrowDown' || e.key === 'ArrowRight' ? 1 : e.key === 'ArrowUp' || e.key === 'ArrowLeft' ? -1 : 0;
        if (!d) return;
        e.preventDefault();
        pick(opts[(i + d + opts.length) % opts.length], true);
      });
    });
    var started = false;
    ladder.addEventListener('reveal', function () { if (!started) { started = true; pick(opts[0]); } });
    if (reduce) { started = true; pick(opts[0]); }
  }
})();
