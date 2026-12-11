/*
 * Rose Folio — page behaviour for the skeuomorphic design (see static/css/folio.css).
 *
 *  - Icons next to every sidebar link (chosen from the link's words).
 *  - Pages arrive card by card (title first, then the paper cards, sticky notes drop in);
 *    cards further down appear as they scroll into view.
 *  - Leaving a page: the cards fade back to blank paper while the next page loads
 *    (plus a native cross-page fade where the browser supports view transitions).
 *  - ⌘K / Ctrl+K / "/" or the search well in the top bar: jump to any page of this module,
 *    another module, or Change Module.
 *  - Live date in the top bar; [data-greeting] gets "Good morning/afternoon/evening".
 *  - "Collapse sidebar" keeps the leather binder narrow (remembered on this device).
 * Reduced motion: no entrance/leave animation. Nothing here changes data.
 */
(function () {
    'use strict';
    var root = document.documentElement;
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ---------- icons ----------
    var P = {
        dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
        stock: '<path d="M21 8 12 3 3 8l9 5 9-5Z"/><path d="M3 8v8l9 5 9-5V8"/><path d="M12 13v8"/>',
        inbox: '<path d="M4 13h4l2 3h4l2-3h4"/><path d="M5 5h14l2 8v6H3v-6l2-8Z"/>',
        outbox: '<path d="M12 15V3m0 0-4 4m4-4 4 4"/><path d="M4 14v5h16v-5"/>',
        ink: '<path d="M12 3s6 6.5 6 11a6 6 0 0 1-12 0c0-4.5 6-11 6-11Z"/>',
        list: '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
        report: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
        pdf: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9l-6-6Z"/><path d="M14 3v6h6"/>',
        settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
        users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c1.8.8 3 2.5 3.5 5.2"/>',
        bank: '<path d="M3 10 12 4l9 6"/><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18"/>',
        ledger: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4Z"/><path d="M5 17a3 3 0 0 1 3-3h11"/><path d="M9 8h6"/>',
        wallet: '<path d="M3 7a2 2 0 0 1 2-2h13v4"/><path d="M3 7v11a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2Z"/><circle cx="16" cy="14.5" r="1.2"/>',
        invoice: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 8h6M9 12h6"/>',
        cart: '<circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2 3h3l2.7 12.4a1.5 1.5 0 0 0 1.5 1.1h8.6a1.5 1.5 0 0 0 1.5-1.1L21 7H6"/>',
        job: '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h3"/>',
        plus: '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
        clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        swap: '<path d="M7 4 3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7"/>',
        company: '<path d="M4 21V6l7-3v18M11 9h7a2 2 0 0 1 2 2v10M4 21h17"/><path d="M7 8v.01M7 12v.01M7 16v.01M15 13v.01M15 17v.01"/>',
        image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
        chart: '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
        calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
        loan: '<path d="M4 7h11l-3-3M20 17H9l3 3"/>',
        handshake: '<path d="m11 17 2 2a1.4 1.4 0 0 0 2-2"/><path d="m14 14 2.5 2.5a1.4 1.4 0 0 0 2-2l-3.9-3.9a3 3 0 0 0-4.2 0l-.9.9a1.4 1.4 0 0 1-2-2l2.8-2.8a5 5 0 0 1 5.6-1L21 7"/><path d="M3 7l3.5-2 3 1M3 14l4 4"/>',
        search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
        gauge: '<path d="M4 18a8 8 0 1 1 16 0"/><path d="m12 18 4-6"/><path d="M12 7v1.5M6.6 9.2l1 1M17.4 9.2l-1 1"/>'
    };
    var RULES = [
        [/dashboard/i, 'dashboard'], [/pdf/i, 'pdf'], [/setting/i, 'settings'], [/user/i, 'users'], [/limit/i, 'gauge'],
        [/purchase|to purchase/i, 'cart'], [/invoice|bill|receipt|confirmation/i, 'invoice'],
        [/loan/i, 'loan'], [/partner|investor/i, 'handshake'], [/transfer/i, 'swap'],
        [/bank/i, 'bank'], [/rokar|roznamcha/i, 'calendar'], [/ledger|aging|account/i, 'ledger'],
        [/payment|profit|loss/i, 'wallet'], [/screenshot|gate pass/i, 'image'], [/compan|supplier|client|part(y|ies)/i, 'company'],
        [/add new|new job|record/i, 'plus'], [/pending/i, 'clock'], [/job/i, 'job'], [/report/i, 'report'],
        [/cans in|stock in|receiv|in hall/i, 'inbox'], [/cans out|stock left|used|machine/i, 'outbox'],
        [/ink/i, 'ink'], [/stock|inventory|opening|material/i, 'stock'], [/item|list|setup|name/i, 'list']
    ];
    function iconFor(text) {
        for (var i = 0; i < RULES.length; i++) { if (RULES[i][0].test(text)) { return RULES[i][1]; } }
        return 'list';
    }
    function svg(name) {
        return '<span class="nav-ico" aria-hidden="true"><svg viewBox="0 0 24 24">' + (P[name] || P.list) + '</svg></span>';
    }

    function decorateNav() {
        var links = document.querySelectorAll('.sidebar .nav-links li a');
        Array.prototype.forEach.call(links, function (a) {
            if (a.querySelector('.nav-ico')) { return; }
            var text = (a.textContent || '').trim();
            a.innerHTML = svg(iconFor(text)) + '<span class="nav-label">' + a.innerHTML + '</span>';
            a.setAttribute('title', text);
        });
    }

    // ---------- live date + greeting ----------
    var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    function tick() {
        var d = new Date();
        var h = d.getHours(), m = d.getMinutes();
        var time = ((h % 12) || 12) + ':' + (m < 10 ? '0' : '') + m + ' ' + (h < 12 ? 'AM' : 'PM');
        Array.prototype.forEach.call(document.querySelectorAll('[data-folio-day]'), function (el) { el.textContent = DAYS[d.getDay()]; });
        Array.prototype.forEach.call(document.querySelectorAll('[data-folio-time]'), function (el) {
            el.textContent = MONTHS[d.getMonth()] + ' ' + d.getDate() + ' · ' + time;
        });
        var greet = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
        Array.prototype.forEach.call(document.querySelectorAll('[data-greeting]'), function (el) { el.textContent = greet; });
    }

    // ---------- page entrance ----------
    var FX = [
        'main > .page-header', 'main .page-header + p', 'main .sticky-note', 'main .stat-card', 'main .stat-tile',
        'main .card', 'main .table-wrap', 'main .toolbar', 'main .legal-pad', 'main .corkboard', 'main .pin-card',
        'main .folder-card', 'main [data-fx]', 'main .module-card'
    ].join(',');
    function entrance() {
        if (reduceMotion || !('IntersectionObserver' in window)) { return; }
        var all = Array.prototype.slice.call(document.querySelectorAll(FX));
        // animate the outermost pieces only (a card inside a card moves with its parent)
        var items = all.filter(function (el) {
            for (var p = el.parentElement; p && p.tagName !== 'MAIN'; p = p.parentElement) {
                if (all.indexOf(p) !== -1) { return false; }
            }
            return !el.closest('.module-switcher');
        });
        if (!items.length) { return; }
        var shown = 0;
        var io = new IntersectionObserver(function (entries) {
            var batch = entries.filter(function (e) { return e.isIntersecting; })
                .sort(function (a, b) { return a.boundingClientRect.top - b.boundingClientRect.top || a.boundingClientRect.left - b.boundingClientRect.left; });
            batch.forEach(function (e, k) {
                var el = e.target;
                io.unobserve(el);
                el.style.setProperty('--fx-d', Math.min(shown === 0 ? k * 55 : k * 45, 600) + 'ms');
                el.classList.remove('fx-pending');
                el.classList.add('fx-in');
            });
            shown += batch.length;
        }, { rootMargin: '0px 0px -4% 0px', threshold: 0.01 });
        items.forEach(function (el) { el.classList.add('fx-pending'); io.observe(el); });
        // safety: never leave anything hidden
        setTimeout(function () {
            items.forEach(function (el) { if (el.classList.contains('fx-pending')) { el.classList.remove('fx-pending'); } });
        }, 2600);
        document.addEventListener('animationend', function (e) {
            if (e.target.classList && e.target.classList.contains('fx-in')) { e.target.classList.remove('fx-in'); e.target.style.removeProperty('--fx-d'); }
        });
    }

    // ---------- soft leave ----------
    function leave() {
        document.addEventListener('click', function (e) {
            if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) { return; }
            var a = e.target.closest && e.target.closest('a[href]');
            if (!a || a.target && a.target !== '_self' || a.hasAttribute('download')) { return; }
            var url;
            try { url = new URL(a.href, location.href); } catch (err) { return; }
            if (url.origin !== location.origin || /\/(pdf|export|download|file)\b|\.pdf$/i.test(url.pathname)) { return; }
            if (url.pathname === location.pathname && url.search === location.search) { return; }
            if (!reduceMotion) { root.classList.add('is-leaving'); }
            // Log out: the login page then plays "app blurs, card comes back" (login.js).
            if (/\/logout\/?$/.test(url.pathname)) { try { sessionStorage.setItem('rnLoggedOut', '1'); } catch (err) { /* private mode */ } }
        });
        window.addEventListener('pageshow', function () { root.classList.remove('is-leaving'); });
    }

    // ---------- ⌘K page search ----------
    function palette() {
        var open = document.querySelectorAll('[data-palette-open]');
        if (!open.length) { return; }
        var entries = [];
        var section = '';
        Array.prototype.forEach.call(document.querySelectorAll('.sidebar .nav-links li'), function (li) {
            if (li.classList.contains('nav-section')) { section = li.textContent.trim(); return; }
            var a = li.querySelector('a[href]');
            if (!a) { return; }
            var label = (a.querySelector('.nav-label') || a).textContent.trim();
            entries.push({ label: label, hint: section || 'Page', href: a.href, icon: iconFor(label), blank: a.target === '_blank' });
        });
        var select = document.querySelector('.module-switch-select');
        if (select) {
            Array.prototype.forEach.call(select.options, function (o) {
                if (!o.value || o.selected) { return; }
                entries.push({ label: o.textContent.trim(), hint: 'Module', href: o.value, icon: 'dashboard' });
            });
        }
        var change = document.querySelector('.sidebar-actions a[href*="choose"]');
        if (change) { entries.push({ label: 'Change module', hint: 'Module', href: change.href, icon: 'swap' }); }

        // Glass Spotlight (Rose Liquid): the top-bar search pill grows into this panel, typed
        // letters are marked in the results, and one glass highlight slides between rows.
        var scrim = document.createElement('div');
        scrim.className = 'palette-scrim';
        scrim.innerHTML = '<div class="palette" role="dialog" aria-modal="true" aria-label="Find a page">'
            + '<div class="palette-input-row"><svg viewBox="0 0 24 24" aria-hidden="true">' + P.search + '</svg>'
            + '<input class="palette-input" type="search" placeholder="Jump to a page, report or module…" aria-label="Find a page" autocomplete="off" role="combobox" aria-expanded="true" aria-controls="palette-list">'
            + '<kbd>esc</kbd></div><div class="palette-list-wrap"><span class="palette-hl" aria-hidden="true"></span><ul class="palette-list" id="palette-list" role="listbox"></ul></div>'
            + '<div class="palette-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span><kbd>esc</kbd> close</span></div></div>';
        document.body.appendChild(scrim);
        var panel = scrim.querySelector('.palette');
        var input = scrim.querySelector('.palette-input');
        var list = scrim.querySelector('.palette-list');
        var wrap = scrim.querySelector('.palette-list-wrap');
        var hl = scrim.querySelector('.palette-hl');
        var shownItems = [];
        var active = 0;
        var closing = null;

        function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
        function mark(text, words) {
            // wrap every typed word in <mark>; the text itself is escaped
            if (!words.length) { return esc(text); }
            var lower = text.toLowerCase();
            var hits = [];
            words.forEach(function (w) {
                var from = 0, at;
                while (w && (at = lower.indexOf(w, from)) !== -1) { hits.push([at, at + w.length]); from = at + w.length; }
            });
            if (!hits.length) { return esc(text); }
            hits.sort(function (x, y) { return x[0] - y[0]; });
            var out = '', pos = 0;
            hits.forEach(function (h) {
                if (h[0] < pos) { if (h[1] > pos) { out += '<mark>' + esc(text.slice(pos, h[1])) + '</mark>'; pos = h[1]; } return; }
                out += esc(text.slice(pos, h[0])) + '<mark>' + esc(text.slice(h[0], h[1])) + '</mark>';
                pos = h[1];
            });
            return out + esc(text.slice(pos));
        }
        function moveHighlight(instant) {
            var li = list.querySelector('li[data-i="' + active + '"]');
            if (!li) { hl.style.opacity = '0'; return; }
            if (instant) { hl.classList.add('is-instant'); }
            hl.style.opacity = '1';
            hl.style.transform = 'translateY(' + (li.offsetTop - list.scrollTop) + 'px)';
            hl.style.height = li.offsetHeight + 'px';
            if (instant) { void hl.offsetWidth; hl.classList.remove('is-instant'); }
        }
        function setActive(i, scroll) {
            active = Math.max(0, Math.min(i, shownItems.length - 1));
            Array.prototype.forEach.call(list.children, function (li) {
                var on = +li.getAttribute('data-i') === active;
                li.classList.toggle('is-active', on);
                li.setAttribute('aria-selected', on ? 'true' : 'false');
            });
            var li = list.querySelector('li[data-i="' + active + '"]');
            if (li) {
                input.setAttribute('aria-activedescendant', li.id);
                if (scroll) {
                    var top = li.offsetTop, bottom = top + li.offsetHeight;
                    if (top < list.scrollTop) { list.scrollTop = top - 6; }
                    else if (bottom > list.scrollTop + list.clientHeight) { list.scrollTop = bottom - list.clientHeight + 6; }
                }
            }
            moveHighlight(false);
        }
        function render() {
            var q = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
            shownItems = entries.filter(function (it) {
                var hay = (it.label + ' ' + it.hint).toLowerCase();
                return q.every(function (w) { return hay.indexOf(w) !== -1; });
            }).slice(0, 40);
            if (!shownItems.length) {
                list.innerHTML = '<li class="palette-empty">No page matches “' + esc(input.value) + '”.</li>';
                hl.style.opacity = '0';
                return;
            }
            list.innerHTML = shownItems.map(function (it, i) {
                return '<li role="option" id="palette-opt-' + i + '" data-i="' + i + '" aria-selected="false">'
                    + svg(it.icon) + '<span class="palette-label">' + mark(it.label, q) + '</span><small>' + esc(it.hint) + '</small>'
                    + '<span class="palette-enter" aria-hidden="true">↵</span></li>';
            }).join('');
            list.scrollTop = 0;
            setActive(0, false);
            moveHighlight(true);
        }
        function go(i) {
            var it = shownItems[i];
            if (!it) { return; }
            close();
            if (it.blank) { window.open(it.href, '_blank'); } else { root.classList.add('is-leaving'); location.assign(it.href); }
        }
        function pill() {
            var btn = document.activeElement && document.activeElement.closest && document.activeElement.closest('[data-palette-open]');
            btn = btn || Array.prototype.filter.call(open, function (b) { return b.offsetParent !== null; })[0];
            return btn && btn.offsetParent !== null ? btn.getBoundingClientRect() : null;
        }
        function morph(from, opening) {
            // FLIP between the search pill and the panel
            if (reduceMotion || !panel.animate || !from) { return null; }
            var to = panel.getBoundingClientRect();
            var dx = (from.left + from.width / 2) - (to.left + to.width / 2);
            var dy = (from.top + from.height / 2) - (to.top + to.height / 2);
            var sx = Math.max(from.width / to.width, 0.2), sy = Math.max(from.height / to.height, 0.06);
            var small = { transform: 'translate(' + dx + 'px,' + dy + 'px) scale(' + sx + ',' + sy + ')', opacity: 0.35, borderRadius: '999px' };
            var big = { transform: 'none', opacity: 1, borderRadius: '22px' };
            return panel.animate(opening ? [small, big] : [big, small],
                { duration: opening ? 420 : 220, easing: opening ? 'cubic-bezier(.3,1.25,.45,1)' : 'cubic-bezier(.5,0,.75,0)', fill: 'both' });
        }
        function show() {
            if (closing) { closing.cancel(); closing = null; }
            var from = pill();
            scrim.classList.add('is-open');
            input.value = '';
            active = 0;
            render();
            var anim = morph(from, true);
            if (anim) { anim.onfinish = function () { anim.cancel(); }; }
            setTimeout(function () { input.focus(); moveHighlight(true); }, 20);
        }
        function close() {
            if (!scrim.classList.contains('is-open')) { return; }
            var anim = morph(pill(), false);
            if (!anim) { scrim.classList.remove('is-open'); return; }
            scrim.classList.add('is-closing');
            closing = anim;
            anim.onfinish = function () { scrim.classList.remove('is-open', 'is-closing'); anim.cancel(); closing = null; };
        }
        Array.prototype.forEach.call(open, function (btn) { btn.addEventListener('click', show); });
        scrim.addEventListener('click', function (e) { if (e.target === scrim) { close(); } });
        list.addEventListener('click', function (e) { var li = e.target.closest('li[data-i]'); if (li) { go(+li.getAttribute('data-i')); } });
        list.addEventListener('mousemove', function (e) {
            var li = e.target.closest('li[data-i]');
            if (li && +li.getAttribute('data-i') !== active) { setActive(+li.getAttribute('data-i'), false); }
        });
        list.addEventListener('scroll', function () { moveHighlight(true); });
        input.addEventListener('input', function () { render(); });
        input.addEventListener('keydown', function (e) {
            if (e.key === 'ArrowDown') { e.preventDefault(); setActive(active + 1, true); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(active - 1, true); }
            else if (e.key === 'Enter') { e.preventDefault(); go(active); }
            else if (e.key === 'Escape') { close(); }
        });
        document.addEventListener('keydown', function (e) {
            var typing = /^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || '') || (document.activeElement && document.activeElement.isContentEditable);
            if ((e.key === 'k' || e.key === 'K') && (e.metaKey || e.ctrlKey)) { e.preventDefault(); show(); }
            else if (e.key === '/' && !typing && !scrim.classList.contains('is-open')) { e.preventDefault(); show(); }
            else if (e.key === 'Escape' && scrim.classList.contains('is-open')) { close(); }
        });
        var isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
        Array.prototype.forEach.call(document.querySelectorAll('.folio-search kbd'), function (k) { k.textContent = isMac ? '⌘K' : 'Ctrl K'; });
    }

    // ---------- collapsible binder ----------
    function collapse() {
        try { if (localStorage.getItem('rnSidebarCollapsed') === '1') { root.classList.add('sidebar-collapsed'); } } catch (e) { /* storage off */ }
        Array.prototype.forEach.call(document.querySelectorAll('[data-sidebar-collapse]'), function (btn) {
            btn.addEventListener('click', function () {
                var on = !root.classList.contains('sidebar-collapsed');
                root.classList.add('sidebar-anim');
                root.classList.toggle('sidebar-collapsed', on);
                clearTimeout(collapse.t);
                collapse.t = setTimeout(function () { root.classList.remove('sidebar-anim'); }, 360);
                var label = btn.querySelector('span');
                if (label) { label.textContent = on ? 'Expand sidebar' : 'Collapse sidebar'; }
                try { localStorage.setItem('rnSidebarCollapsed', on ? '1' : '0'); } catch (e) { /* storage off */ }
            });
            if (root.classList.contains('sidebar-collapsed')) { var l = btn.querySelector('span'); if (l) { l.textContent = 'Expand sidebar'; } }
        });
    }

    function init() {
        decorateNav();
        collapse();
        tick();
        setInterval(tick, 30000);
        palette();
        leave();
        entrance();
        root.classList.remove('fx-boot');   // pieces still waiting carry .fx-pending now
    }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})();
