/*
 * lq-forms — Rose Liquid form controls (owner's "Liquid Glass Components" video, in the
 * app's Rose Folio colours). Everything here is progressive: the native controls stay in
 * the page, keep their names and values, and stay the source of truth.
 *
 *   1. Liquid Select   — with a mouse/pen, a <select> opens a floating rose-glass menu
 *                        (spring, sliding highlight, ✓ on the chosen one) instead of the
 *                        browser list. Picking sets select.value and fires input + change.
 *                        Touch phones keep their own picker (iOS / Android wheels).
 *   2. Live Switch     — pure CSS (lq-forms.css): form checkboxes are spring toggles.
 *   3. Rolling Stepper — "− 04 +" around count inputs; digits roll on − / + and whenever
 *                        another script sets the number (e.g. the ink Cans steppers).
 *   4. Range Scrubber  — input[data-lq-scrub] + data-lq-max: a slider under the box with a
 *                        floating "61% left · 1,250 kg" bubble, synced both ways.
 */
(function () {
    'use strict';

    var doc = document;
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var MAX_OPTIONS = 40;
    var TICK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

    function el(tag, cls, html) {
        var node = doc.createElement(tag);
        if (cls) { node.className = cls; }
        if (html !== undefined) { node.innerHTML = html; }
        return node;
    }
    function fire(target, name) {
        var ev;
        try { ev = new Event(name, { bubbles: true }); } catch (e) { ev = doc.createEvent('Event'); ev.initEvent(name, true, false); }
        target.dispatchEvent(ev);
    }

    // =================================================================== 1. Liquid Select
    var lastPointer = 'mouse';
    doc.addEventListener('pointerdown', function (e) { lastPointer = e.pointerType || 'mouse'; }, true);
    var finePointer = window.matchMedia ? window.matchMedia('(pointer: fine)') : { matches: true };

    function eligible(select) {
        if (!select || select.tagName !== 'SELECT') { return false; }
        if (select.multiple || select.size > 1 || select.disabled) { return false; }
        if (select.hasAttribute('data-native-select') || select.closest('[data-native-select]') || select.classList.contains('lq-native')) { return false; }
        if (select.options.length > MAX_OPTIONS || select.options.length === 0) { return false; }
        return true;
    }

    var open = null;   // { select, menu, list, lens, items, active, up }

    function optionLabel(option) { return (option.label || option.textContent || '').replace(/\s+/g, ' ').trim(); }

    function buildMenu(select) {
        var menu = el('div', 'lq-menu');
        menu.setAttribute('role', 'listbox');
        menu.setAttribute('tabindex', '-1');
        var label = select.getAttribute('aria-label') || (select.labels && select.labels[0] ? select.labels[0].textContent.trim() : '');
        if (label) { menu.setAttribute('aria-label', label); }
        var list = el('div', 'lq-menu-list');
        var lens = el('div', 'lq-lens');
        list.appendChild(lens);
        var items = [];
        function addOption(option, parent) {
            var item = el('div', 'lq-opt', '<span class="lq-opt-text"></span><span class="lq-opt-tick">' + TICK + '</span>');
            item.firstChild.textContent = optionLabel(option) || ' ';
            item.setAttribute('role', 'option');
            item.id = 'lq-opt-' + Math.random().toString(36).slice(2, 9);
            var selected = option.selected && option.index === select.selectedIndex;
            item.setAttribute('aria-selected', selected ? 'true' : 'false');
            if (option.disabled || (option.parentNode && option.parentNode.disabled)) { item.setAttribute('aria-disabled', 'true'); }
            if (option.value === '' && !selected) { item.classList.add('is-placeholder'); }
            item._lqIndex = option.index;
            parent.appendChild(item);
            items.push(item);
        }
        Array.prototype.forEach.call(select.children, function (child) {
            if (child.tagName === 'OPTGROUP') {
                var head = el('div', 'lq-group');
                head.textContent = child.label || '';
                list.appendChild(head);
                var box = el('div', 'lq-group-opts');
                box.setAttribute('role', 'group');
                list.appendChild(box);
                Array.prototype.forEach.call(child.children, function (o) { if (o.tagName === 'OPTION' && !o.hidden) { addOption(o, box); } });
            } else if (child.tagName === 'OPTION' && !child.hidden) {
                addOption(child, list);
            }
        });
        menu.appendChild(list);
        return { menu: menu, list: list, lens: lens, items: items };
    }

    function place(state) {
        var r = state.select.getBoundingClientRect();
        var vw = window.innerWidth, vh = window.innerHeight;
        var menu = state.menu;
        // At least as wide as the box; wider (up to 460px) when the option names are long,
        // so e.g. "Bank — account no. — title" stays on one line.
        menu.style.width = 'max-content';
        var natural = menu.offsetWidth + 2;
        var width = Math.max(r.width, 180, natural);
        width = Math.min(width, vw - 16, 460);
        menu.style.width = width + 'px';
        var left = Math.min(Math.max(8, r.left), vw - width - 8);
        menu.style.left = left + 'px';
        var below = vh - r.bottom - 12, above = r.top - 12;
        var tall = Math.min(state.list.scrollHeight + 12, 360);
        var up = below < Math.min(tall, 220) && above > below;
        var room = Math.max(120, (up ? above : below) - 6);
        menu.style.maxHeight = Math.min(tall, room) + 'px';
        state.list.style.maxHeight = (Math.min(tall, room) - 12) + 'px';
        menu.classList.toggle('is-up', up);
        if (up) { menu.style.top = ''; menu.style.bottom = (vh - r.top + 6) + 'px'; }
        else { menu.style.bottom = ''; menu.style.top = (r.bottom + 6) + 'px'; }
        state.up = up;
    }

    function moveLens(state, item, instant) {
        if (!item) { state.menu.classList.remove('has-active'); return; }
        state.menu.classList.add('has-active');
        var lens = state.lens;
        if (instant || reduceMotion) { lens.style.transition = 'none'; }
        lens.style.transform = 'translateY(' + item.offsetTop + 'px)';
        lens.style.height = item.offsetHeight + 'px';
        lens.style.left = item.offsetLeft + 'px';
        lens.style.width = item.offsetWidth + 'px';
        if (instant || reduceMotion) { void lens.offsetWidth; lens.style.transition = ''; }
    }

    function setActive(state, index, scroll, instant) {
        var item = state.items[index];
        state.active = item ? index : -1;
        state.items.forEach(function (it, i) { it.classList.toggle('is-active', i === index); });
        moveLens(state, item, instant);
        if (item) {
            state.select.setAttribute('aria-activedescendant', item.id);
            if (scroll) {
                var list = state.list, top = item.offsetTop, bottom = top + item.offsetHeight;
                if (top < list.scrollTop) { list.scrollTop = top - 4; }
                else if (bottom > list.scrollTop + list.clientHeight) { list.scrollTop = bottom - list.clientHeight + 4; }
            }
        }
    }

    function usable(state, index) {
        var item = state.items[index];
        return item && item.getAttribute('aria-disabled') !== 'true';
    }
    function step(state, from, dir) {
        var n = state.items.length, i = from;
        for (var k = 0; k < n; k++) {
            i += dir;
            if (i < 0 || i >= n) { return from; }
            if (usable(state, i)) { return i; }
        }
        return from;
    }

    function openMenu(select) {
        if (open && open.select === select) { return; }
        closeMenu(true);
        var built = buildMenu(select);
        var state = { select: select, menu: built.menu, list: built.list, lens: built.lens, items: built.items, active: -1, typed: '', typedAt: 0 };
        doc.body.appendChild(state.menu);
        place(state);
        open = state;
        select.classList.add('lq-open');
        select.setAttribute('aria-expanded', 'true');
        var current = -1;
        state.items.forEach(function (it, i) { if (it._lqIndex === select.selectedIndex) { current = i; } });
        if (current < 0 || !usable(state, current)) { current = step(state, -1, 1); }
        setActive(state, current, true, true);
        if (!reduceMotion) { state.menu.classList.add('lq-menu-in'); }

        state.menu.addEventListener('mousemove', function (e) {
            var item = e.target.closest && e.target.closest('.lq-opt');
            if (!item) { return; }
            var i = state.items.indexOf(item);
            if (i !== state.active && usable(state, i)) { setActive(state, i, false); }
        });
        state.menu.addEventListener('mousedown', function (e) { e.preventDefault(); });   // keep focus on the select
        state.menu.addEventListener('click', function (e) {
            var item = e.target.closest && e.target.closest('.lq-opt');
            if (!item) { return; }
            var i = state.items.indexOf(item);
            if (usable(state, i)) { pick(state, i); }
        });
    }

    function closeMenu(instant) {
        if (!open) { return; }
        var state = open;
        open = null;
        state.select.classList.remove('lq-open');
        state.select.removeAttribute('aria-expanded');
        state.select.removeAttribute('aria-activedescendant');
        var menu = state.menu;
        if (instant || reduceMotion) { menu.remove(); return; }
        menu.classList.remove('lq-menu-in');
        menu.classList.add('lq-menu-out');
        setTimeout(function () { menu.remove(); }, 150);
    }

    function pick(state, i) {
        var select = state.select;
        var index = state.items[i]._lqIndex;
        closeMenu(false);
        select.focus({ preventScroll: true });
        if (select.selectedIndex !== index) {
            select.selectedIndex = index;
            fire(select, 'input');
            fire(select, 'change');
        }
    }

    function typeAhead(state, key) {
        var now = Date.now();
        state.typed = (now - state.typedAt > 700 ? '' : state.typed) + key.toLowerCase();
        state.typedAt = now;
        var n = state.items.length;
        for (var k = 1; k <= n; k++) {
            var i = (Math.max(state.active, 0) + (state.typed.length > 1 ? k - 1 : k)) % n;
            var text = state.items[i].textContent.trim().toLowerCase();
            if (usable(state, i) && text.indexOf(state.typed) === 0) { setActive(state, i, true); return; }
        }
    }

    // Mouse / pen: open our menu instead of the browser's list.
    doc.addEventListener('mousedown', function (e) {
        var select = e.target && e.target.closest ? e.target.closest('select') : null;
        if (e.button !== 0 || !select) { return; }
        if (lastPointer === 'touch' || !finePointer.matches) { return; }
        if (!eligible(select)) { return; }
        e.preventDefault();
        if (open && open.select === select) { closeMenu(false); return; }
        select.focus({ preventScroll: true });
        openMenu(select);
    }, true);

    doc.addEventListener('mousedown', function (e) {
        if (!open) { return; }
        if (open.menu.contains(e.target) || e.target === open.select) { return; }
        closeMenu(false);
    });

    doc.addEventListener('keydown', function (e) {
        var target = e.target;
        if (open && target === open.select) {
            var state = open, k = e.key;
            if (k === 'ArrowDown') { e.preventDefault(); setActive(state, step(state, state.active, 1), true); }
            else if (k === 'ArrowUp') { e.preventDefault(); setActive(state, step(state, state.active, -1), true); }
            else if (k === 'Home') { e.preventDefault(); setActive(state, step(state, -1, 1), true); }
            else if (k === 'End') { e.preventDefault(); setActive(state, step(state, state.items.length, -1), true); }
            else if (k === 'PageDown') { e.preventDefault(); var d = state.active; for (var a = 0; a < 6; a++) { d = step(state, d, 1); } setActive(state, d, true); }
            else if (k === 'PageUp') { e.preventDefault(); var u = state.active; for (var b = 0; b < 6; b++) { u = step(state, u, -1); } setActive(state, u, true); }
            else if (k === 'Enter' || k === ' ') { e.preventDefault(); if (state.active >= 0) { pick(state, state.active); } else { closeMenu(false); } }
            else if (k === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(false); }
            else if (k === 'Tab') { closeMenu(true); }
            else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); typeAhead(state, k); }
            return;
        }
        if (target && target.tagName === 'SELECT' && finePointer.matches && eligible(target)) {
            var key = e.key;
            if (key === 'Enter' || key === ' ' || key === 'ArrowDown' || key === 'ArrowUp' || key === 'F4' || (e.altKey && key === 'ArrowDown')) {
                e.preventDefault();
                openMenu(target);
            }
        }
    }, true);

    window.addEventListener('resize', function () { closeMenu(true); });
    doc.addEventListener('scroll', function (e) {
        if (!open) { return; }
        if (e.target && e.target.nodeType === 1 && open.menu.contains(e.target)) { return; }
        closeMenu(true);
    }, true);
    doc.addEventListener('focusout', function (e) {
        if (open && e.target === open.select) { setTimeout(function () { if (open && doc.activeElement !== open.select) { closeMenu(false); } }, 0); }
    });
    window.addEventListener('pagehide', function () { closeMenu(true); });

    // =================================================================== 3. Rolling Stepper
    var valueDesc = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');

    function numberOf(text) { var v = parseFloat(String(text).replace(/,/g, '')); return isFinite(v) ? v : NaN; }

    function roll(input, oldText, newText) {
        if (reduceMotion || !doc.body.animate) { return; }
        oldText = String(oldText == null ? '' : oldText);
        newText = String(newText == null ? '' : newText);
        if (oldText === newText || oldText === '' || newText === '') { return; }
        var a = numberOf(oldText), b = numberOf(newText);
        if (isNaN(a) || isNaN(b)) { return; }
        var rect = input.getBoundingClientRect();
        if (!rect.width || !rect.height) { return; }
        var cs = getComputedStyle(input);
        var dir = b > a ? 1 : -1;
        var overlay = el('div', 'lq-roll');
        ['fontFamily', 'fontSize', 'fontWeight', 'letterSpacing', 'color'].forEach(function (p) { overlay.style[p] = cs[p]; });
        var lineH = parseFloat(cs.fontSize) * 1.25;
        var align = cs.textAlign;
        var padL = parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth);
        var padR = parseFloat(cs.paddingRight) + parseFloat(cs.borderRightWidth);
        overlay.style.top = (rect.top + (rect.height - lineH) / 2) + 'px';
        overlay.style.height = lineH + 'px';
        if (align === 'right' || align === 'end') { overlay.style.right = (window.innerWidth - rect.right + padR) + 'px'; }
        else if (align === 'center') { overlay.style.left = rect.left + 'px'; overlay.style.width = rect.width + 'px'; overlay.style.justifyContent = 'center'; }
        else { overlay.style.left = (rect.left + padL) + 'px'; }
        // Line the digits up from the right, so units roll under units.
        var len = Math.max(oldText.length, newText.length);
        var o = oldText.padStart(len, ' '), n = newText.padStart(len, ' ');
        var cols = [];
        for (var i = 0; i < len; i++) {
            var col = el('span', 'lq-roll-col');
            if (o[i] === n[i]) {
                col.appendChild(el('span', '', ''));
                col.firstChild.textContent = n[i];
                if (n[i] === ' ') { col.style.width = '0'; }
            } else {
                var out = el('span'), inn = el('span');
                out.textContent = o[i] === ' ' ? '' : o[i];
                inn.textContent = n[i] === ' ' ? '' : n[i];
                col.appendChild(out); col.appendChild(inn);
                cols.push({ col: col, out: out, inn: inn, k: i });
            }
            overlay.appendChild(col);
        }
        doc.body.appendChild(overlay);
        // width of a changing column = the wider of its two characters
        cols.forEach(function (c) {
            c.col.style.width = Math.max(c.out.getBoundingClientRect().width, c.inn.getBoundingClientRect().width) + 'px';
            c.out.style.position = c.inn.style.position = 'absolute';
            c.out.style.left = c.inn.style.left = '0';
            c.out.style.right = c.inn.style.right = '0';
            c.out.style.top = c.inn.style.top = '0';
        });
        input.classList.add('lq-rolling');
        var longest = 0;
        cols.forEach(function (c, j) {
            var delay = (cols.length - 1 - j) * 35;
            var dur = 300 + j * 15;
            longest = Math.max(longest, delay + dur);
            var opts = { duration: dur, delay: delay, easing: 'cubic-bezier(.3,1.4,.5,1)', fill: 'both' };
            c.out.animate([{ transform: 'translateY(0)', opacity: 1 }, { transform: 'translateY(' + (-100 * dir) + '%)', opacity: 0 }], opts);
            c.inn.animate([{ transform: 'translateY(' + (100 * dir) + '%)', opacity: 0 }, { transform: 'translateY(0)', opacity: 1 }], opts);
        });
        clearTimeout(input._lqRollT);
        if (input._lqOverlay) { input._lqOverlay.remove(); }
        input._lqOverlay = overlay;
        input._lqRollT = setTimeout(function () {
            overlay.remove();
            if (input._lqOverlay === overlay) { input._lqOverlay = null; input.classList.remove('lq-rolling'); }
        }, longest + 40);
    }

    // Roll whenever a script sets the number (typing itself does not roll).
    function watchValue(input) {
        if (input._lqWatched || !valueDesc) { return; }
        input._lqWatched = true;
        try {
            Object.defineProperty(input, 'value', {
                configurable: true,
                get: function () { return valueDesc.get.call(this); },
                set: function (v) {
                    var before = valueDesc.get.call(this);
                    valueDesc.set.call(this, v);
                    var after = valueDesc.get.call(this);
                    if (before !== after && doc.activeElement !== this) { roll(this, before, after); }
                    else if (before !== after && this._lqStepping) { roll(this, before, after); }
                }
            });
        } catch (e) { /* very old browser: no roll */ }
    }

    var MINUS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/></svg>';
    var PLUS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';

    function decimalsOf(stepText) {
        var s = String(stepText || '');
        if (!s || s === 'any') { return 2; }
        var dot = s.indexOf('.');
        return dot === -1 ? 0 : s.length - dot - 1;
    }

    function makeStepper(input) {
        if (input._lqStepper || input.closest('.lq-step, [data-cans-step], .cans-step')) { return; }
        input._lqStepper = true;
        var compact = input.hasAttribute('data-roll-count') || input.offsetWidth && input.offsetWidth < 110;
        var wrap = el('span', 'lq-step' + (compact ? ' is-compact' : ''));
        var dec = el('button', 'lq-step-btn', MINUS);
        var inc = el('button', 'lq-step-btn', PLUS);
        dec.type = inc.type = 'button';
        var name = (input.getAttribute('aria-label') || (input.labels && input.labels[0] ? input.labels[0].textContent : '') || 'value').replace(/\s+/g, ' ').trim();
        dec.setAttribute('aria-label', 'One less — ' + name);
        inc.setAttribute('aria-label', 'One more — ' + name);
        dec.tabIndex = inc.tabIndex = -1;   // the number box keeps the keyboard (arrow keys step it)
        input.parentNode.insertBefore(wrap, input);
        wrap.appendChild(dec);
        wrap.appendChild(input);
        wrap.appendChild(inc);
        watchValue(input);

        var stepAttr = input.getAttribute('step');
        var stepSize = parseFloat(stepAttr);
        if (!isFinite(stepSize) || stepSize < 1) { stepSize = 1; }
        var places = decimalsOf(stepAttr);

        function limits() {
            var min = parseFloat(input.min), max = parseFloat(input.max);
            return { min: isFinite(min) ? min : -Infinity, max: isFinite(max) ? max : Infinity };
        }
        function sync() {
            var lim = limits(), v = numberOf(input.value);
            var locked = input.disabled || input.readOnly;
            dec.disabled = locked || (!isNaN(v) && v - stepSize < lim.min - 1e-9) || isNaN(v);
            inc.disabled = locked || (!isNaN(v) && v + stepSize > lim.max + 1e-9);
        }
        function bump(dir) {
            if (input.disabled || input.readOnly) { return; }
            var lim = limits(), v = numberOf(input.value);
            var next;
            if (isNaN(v)) { next = dir > 0 ? Math.max(lim.min > 0 ? lim.min : 1, stepSize) : NaN; }
            else { next = v + dir * stepSize; }
            if (isNaN(next)) { return; }
            next = Math.min(Math.max(next, lim.min), lim.max);
            var text = String(Number(next.toFixed(Math.max(places, 0))));
            input._lqStepping = true;
            input.value = text;
            input._lqStepping = false;
            fire(input, 'input');
            fire(input, 'change');
            sync();
        }
        dec.addEventListener('click', function () { bump(-1); });
        inc.addEventListener('click', function () { bump(1); });
        input.addEventListener('input', sync);
        input.addEventListener('change', sync);
        if (window.MutationObserver) {
            new MutationObserver(sync).observe(input, { attributes: true, attributeFilter: ['readonly', 'disabled', 'min', 'max'] });
        }
        sync();
    }

    var STEPPER_INPUTS = [
        'input[type="number"][data-lq-stepper]',
        'input[type="number"][data-roll-count]',
        'input[type="number"][name="rolls_left"]',
        'input[type="number"][name="rolls"]',
        'input[type="number"][name="total_cans"]',
        'input[type="number"][name="cans_out"]'
    ].join(',');

    function initSteppers(root) {
        Array.prototype.forEach.call((root || doc).querySelectorAll(STEPPER_INPUTS), function (input) {
            if (input.type === 'hidden' || input.closest('[data-native-stepper]')) { return; }
            makeStepper(input);
        });
        // Steppers the page already has (ink Cans In / Out): just roll their numbers.
        Array.prototype.forEach.call((root || doc).querySelectorAll('[data-cans-qty]'), watchValue);
    }

    // =================================================================== 4. Range Scrubber
    function fmtNumber(v, places) {
        return Number(v).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: places });
    }

    function makeScrubber(input) {
        if (input._lqScrub) { return; }
        input._lqScrub = true;
        var unit = input.getAttribute('data-lq-unit') || '';
        var places = Math.max(decimalsOf(input.getAttribute('step')), 0);
        var box = el('div', 'lq-scrub', '<div class="lq-scrub-track"><input type="range" min="0" step="any"><span class="lq-scrub-tip" aria-hidden="true"></span></div><div class="lq-scrub-scale"><span>0' + (unit ? ' ' + unit : '') + '</span><span data-max></span></div>');
        var range = box.querySelector('input');
        var tip = box.querySelector('.lq-scrub-tip');
        var maxLabel = box.querySelector('[data-max]');
        range.setAttribute('aria-label', (input.labels && input.labels[0] ? input.labels[0].textContent.trim() : 'Quantity left') + ' (slider)');
        range.tabIndex = 0;
        var anchor = input.parentNode.classList && input.parentNode.classList.contains('lq-step') ? input.parentNode : input;
        anchor.parentNode.insertBefore(box, anchor.nextSibling);

        function max() { var m = parseFloat(input.getAttribute('data-lq-max')); return isFinite(m) && m > 0 ? m : NaN; }
        function render() {
            var m = max();
            box.hidden = isNaN(m);
            if (isNaN(m)) { return; }
            range.max = String(m);
            range.disabled = input.disabled || input.readOnly;
            maxLabel.textContent = fmtNumber(m, places) + (unit ? ' ' + unit : '') + ' now';
            var v = numberOf(input.value);
            var empty = isNaN(v);
            var shown = empty ? m : Math.min(Math.max(v, 0), m);
            if (doc.activeElement !== range) { range.value = String(shown); }
            var pct = Math.round(shown / m * 100);
            range.style.setProperty('--p', (shown / m * 100) + '%');
            box.classList.toggle('is-empty', empty);
            box.classList.toggle('is-over', !empty && v > m + 1e-9);
            if (empty) { tip.textContent = 'Drag to set what is left'; }
            else if (v > m + 1e-9) { tip.textContent = 'More than in stock'; }
            else { tip.textContent = pct + '% left · ' + fmtNumber(v, places) + (unit ? ' ' + unit : ''); }
            // the bubble follows the thumb centre (the thumb is 1.55rem wide)
            var thumb = 24.8;
            var w = range.getBoundingClientRect().width || box.getBoundingClientRect().width;
            var x = thumb / 2 + (w - thumb) * (shown / m);
            var tipW = tip.getBoundingClientRect().width || 120;
            x = Math.min(Math.max(x, tipW / 2), Math.max(w - tipW / 2, tipW / 2));
            tip.style.left = x + 'px';
        }
        range.addEventListener('input', function () {
            var m = max();
            if (isNaN(m)) { return; }
            var v = Math.min(Math.max(parseFloat(range.value) || 0, 0), m);
            var text = String(Number(v.toFixed(places)));
            if (valueDesc) { valueDesc.set.call(input, text); } else { input.value = text; }
            box.classList.add('is-drag');
            fire(input, 'input');
            render();
        });
        range.addEventListener('change', function () { box.classList.remove('is-drag'); fire(input, 'change'); render(); });
        range.addEventListener('pointerup', function () { box.classList.remove('is-drag'); });
        range.addEventListener('blur', function () { box.classList.remove('is-drag'); render(); });
        input.addEventListener('input', render);
        input.addEventListener('change', render);
        window.addEventListener('resize', render);
        if (window.MutationObserver) {
            new MutationObserver(render).observe(input, { attributes: true, attributeFilter: ['data-lq-max', 'disabled', 'readonly'] });
        }
        // scripts that set the value (e.g. reset after choosing another item)
        if (valueDesc && !input._lqWatched) {
            try {
                Object.defineProperty(input, 'value', {
                    configurable: true,
                    get: function () { return valueDesc.get.call(this); },
                    set: function (v) { valueDesc.set.call(this, v); render(); }
                });
            } catch (e) { /* ignore */ }
        }
        render();
    }

    function initScrubbers(root) {
        Array.prototype.forEach.call((root || doc).querySelectorAll('input[data-lq-scrub]'), makeScrubber);
    }

    // =================================================================== start
    function init() {
        initSteppers(doc);
        initScrubbers(doc);
    }
    if (doc.readyState === 'loading') { doc.addEventListener('DOMContentLoaded', init); } else { init(); }

    window.LQForms = { roll: roll, stepper: makeStepper, scrubber: makeScrubber, refresh: init, closeSelect: function () { closeMenu(true); } };
})();
