/* Fair Code - filter, search and sort for the explainer library and the audit list. */
(function () {
  'use strict';
  var list = document.querySelector('[data-filter-list]');
  if (!list) return;
  var items = Array.prototype.slice.call(list.querySelectorAll('[data-item]'));
  var chips = Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var search = document.querySelector('[data-search]');
  var countOut = document.querySelector('[data-count-out]');
  var empty = document.querySelector('[data-empty]');
  var sorts = Array.prototype.slice.call(document.querySelectorAll('[data-sort]'));
  var state = { tag: 'all', q: '', sort: 'new' };

  var params = new URLSearchParams(window.location.search);
  if (params.get('tag')) state.tag = params.get('tag');
  if (params.get('q')) state.q = params.get('q');
  if (!chips.some(function (c) { return c.getAttribute('data-filter') === state.tag; })) state.tag = 'all';
  if (search) search.value = state.q;

  function order() {
    if (!sorts.length) return;
    var sorted = items.slice().sort(function (a, b) {
      if (state.sort === 'az') return a.getAttribute('data-title').localeCompare(b.getAttribute('data-title'));
      var d = parseInt(b.getAttribute('data-n'), 10) - parseInt(a.getAttribute('data-n'), 10);
      return state.sort === 'old' ? -d : d;
    });
    sorted.forEach(function (li) { list.appendChild(li); });
  }

  function apply() {
    var terms = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var shown = 0;
    items.forEach(function (li) {
      var tags = (li.getAttribute('data-tags') || '').split(' ');
      var text = li.getAttribute('data-text') || li.textContent.toLowerCase();
      var ok = (state.tag === 'all' || tags.indexOf(state.tag) > -1) && terms.every(function (t) { return text.indexOf(t) > -1; });
      li.hidden = !ok;
      if (ok) shown++;
    });
    chips.forEach(function (c) { c.setAttribute('aria-pressed', String(c.getAttribute('data-filter') === state.tag)); });
    sorts.forEach(function (s) { s.setAttribute('aria-pressed', String(s.getAttribute('data-sort') === state.sort)); });
    if (countOut) countOut.textContent = shown === items.length ? 'All ' + shown : shown + ' of ' + items.length;
    if (empty) empty.hidden = shown !== 0;
    var next = new URLSearchParams();
    if (state.tag !== 'all') next.set('tag', state.tag);
    if (state.q) next.set('q', state.q);
    var qs = next.toString();
    window.history.replaceState(null, '', window.location.pathname + (qs ? '?' + qs : ''));
  }

  chips.forEach(function (c) { c.addEventListener('click', function () { state.tag = c.getAttribute('data-filter'); apply(); }); });
  sorts.forEach(function (s) { s.addEventListener('click', function () { state.sort = s.getAttribute('data-sort'); order(); apply(); }); });
  if (search) {
    search.addEventListener('input', function () { state.q = search.value; apply(); });
    search.addEventListener('keydown', function (e) { if (e.key === 'Escape') { search.value = ''; state.q = ''; apply(); } });
  }
  order();
  apply();
})();
