/*
 * Rose Liquid — ACTIONS (from the owner's "Liquid Glass Components" video, in Rose Folio colours)
 *
 *   AirDrop Beam   PDF / statement buttons: a glass orb with a page lifts out of the button
 *                  with pulsing rings ("Preparing…"), then the pill turns green "✓ Opened".
 *                  The link still opens normally (no preventDefault, no popup blocker issues).
 *   Vault Tumbler  "lock together" actions (SH Combine / Separate payments, P/L Move to DT):
 *                  while the form saves the pill splits into two wings around a turning dial,
 *                  then closes into a green "Combined" / "Separated" / "Moved to DT" pill.
 *                  Hooks safe-submit.js events; a failed save shakes back to the button.
 *   Magnetic Dock  rows of mutually exclusive chips / tabs ([data-lq-dock], .ih-chips):
 *                  a red lens rests on the active item and slides with a spring; a soft glass
 *                  lens follows the pointer / keyboard focus. Links keep doing what they did.
 *
 * Progressive enhancement only: without this file everything works as before.
 * (Cloud Drop — the upload pill — lives in upload-pill.js.)
 */
(function () {
    'use strict';

    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var CHECK = '<svg class="lqa-ico lq-check" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.2 4.2L19 7"/></svg>';
    var DOC = '<svg class="lqa-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 16.5h6"/></svg>';
    var LOCK = '<svg class="lqa-ico lq-lock" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path class="lq-shackle" d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>';
    var UNLOCK = '<svg class="lqa-ico lq-lock" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 6.8-1.2"/></svg>';

    function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, reduceMotion ? Math.min(ms, 60) : ms); }); }

    // =====================================================================================
    // AirDrop Beam
    // =====================================================================================
    var PDF_PATH = /\/pdf(?:\/\d+)?\/?$|\.pdf$/i;

    function isPdfUrl(raw) {
        try {
            var url = new URL(raw, window.location.href);
            return url.origin === window.location.origin && PDF_PATH.test(url.pathname);
        } catch (e) { return false; }
    }

    function looksLikeButton(el) {
        return el.matches('.btn, .ih-btn, [role="button"], [data-lq-beam]');
    }

    function beam(el) {
        if (el.classList.contains('lq-beaming') || el.classList.contains('lq-beamed')) { return; }
        var original = el.innerHTML;
        var compact = (el.textContent || '').replace(/\s+/g, ' ').trim().length <= 5;
        el.style.minWidth = el.offsetWidth + 'px';
        el.setAttribute('aria-busy', 'true');
        el.classList.add('lq-beam-host', 'lq-beaming');
        if (compact) { el.classList.add('lq-beam-compact'); }
        el.innerHTML =
            '<span class="lq-beam-orb" aria-hidden="true"><span class="lq-beam-ring"></span><span class="lq-beam-ring lq-r2"></span>' + DOC + '</span>'
            + '<span class="lq-beam-label">' + (compact ? '<span class="lq-beam-dots"><i></i><i></i><i></i></span>' : 'Preparing…') + '</span>';
        wait(1050).then(function () {
            el.classList.remove('lq-beaming');
            el.classList.add('lq-beamed');
            el.querySelector('.lq-beam-label').innerHTML = CHECK + (compact ? '' : '<span>Opened</span>');
            return wait(1250);
        }).then(function () { restore(el, original); });
        el._lqBeamOriginal = original;
    }

    function restore(el, original) {
        el.classList.remove('lq-beaming', 'lq-beamed', 'lq-beam-compact', 'lq-beam-host');
        el.removeAttribute('aria-busy');
        el.style.minWidth = '';
        el.innerHTML = original;
        el._lqBeamOriginal = null;
    }

    document.addEventListener('click', function (e) {
        if (e.defaultPrevented) { return; }
        var a = e.target.closest && e.target.closest('a[href]');
        if (!a || !looksLikeButton(a) || a.closest('.sidebar, .palette, .mobile-menu')) { return; }
        if (!isPdfUrl(a.getAttribute('href'))) { return; }
        // the browser opens the link as usual — the animation only decorates the button
        beam(a);
    });

    // GET forms that open a PDF (e.g. a date picker + "PDF" button)
    document.addEventListener('submit', function (e) {
        var form = e.target;
        if (!form || form.tagName !== 'FORM' || e.defaultPrevented) { return; }
        // attributes only: form.method / form.action are shadowed by fields named "method" / "action"
        var sub = e.submitter;
        var method = (sub && sub.getAttribute('formmethod')) || form.getAttribute('method') || 'get';
        var action = (sub && sub.getAttribute('formaction')) || form.getAttribute('action') || '';
        if (String(method).toLowerCase() !== 'get' || !isPdfUrl(action)) { return; }
        var button = sub || form.querySelector('button[type="submit"], button:not([type])');
        if (button && button.tagName === 'BUTTON') { beam(button); }
    });

    window.addEventListener('pageshow', function () {
        Array.prototype.forEach.call(document.querySelectorAll('.lq-beam-host'), function (el) {
            if (el._lqBeamOriginal != null) { restore(el, el._lqBeamOriginal); }
        });
    });

    // =====================================================================================
    // Vault Tumbler
    // =====================================================================================
    function vaultInfo(form) {
        if (form.classList.contains('cp-form')) {
            var btn = form.querySelector('button[type="submit"]');
            var separate = btn && /separate/i.test(btn.textContent || '');
            return { done: separate ? 'Separated' : 'Combined', busy: separate ? 'Separating' : 'Combining', reverse: separate };
        }
        if (form.hasAttribute('data-lq-vault')) {
            return {
                done: form.getAttribute('data-lq-vault') || 'Done',
                busy: form.getAttribute('data-lq-vault-busy') || 'Working',
                reverse: form.hasAttribute('data-lq-vault-reverse')
            };
        }
        return null;
    }

    function vaultMarkup(info) {
        return '<span class="lq-vault" aria-hidden="true">'
            + '<span class="lq-vault-wing lq-wl"></span>'
            + '<span class="lq-vault-dial"><svg viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="12.5" class="lq-dial-face"/>'
            + '<path class="lq-vault-ticks" d="M16 4.6v3M16 24.4v3M4.6 16h3M24.4 16h3M8 8l2 2M24 8l-2 2M8 24l2-2M24 24l-2-2"/>'
            + '<circle cx="16" cy="16" r="5.2" class="lq-dial-hub"/><path class="lq-dial-mark" d="M16 9.5v4"/></svg></span>'
            + '<span class="lq-vault-wing lq-wr"></span>'
            + '</span><span class="lq-sr">' + info.busy + '…</span>';
    }

    function bindVault(form) {
        if (form._lqVault) { return; }
        form._lqVault = true;
        form.addEventListener('safe-submit:start', function (event) {
            var info = vaultInfo(form);
            var button = (event.detail && event.detail.submitter) || form.querySelector('button[type="submit"]');
            if (!info || !button || button.tagName !== 'BUTTON') { return; }
            form._lqVaultBtn = button;
            button.classList.add('lq-vaulting');
            if (info.reverse) { button.classList.add('lq-vault-rev'); }
            button.innerHTML = vaultMarkup(info);
            // split: wings open after a frame
            requestAnimationFrame(function () { requestAnimationFrame(function () { button.classList.add('lq-vault-open'); }); });
        });
        form.addEventListener('safe-submit:done', function (event) {
            var button = form._lqVaultBtn;
            var info = vaultInfo(form);
            if (!button || !info || !button.classList.contains('lq-vaulting')) { return; }
            // safe-submit has just written "✓ Saved": put the vault back at once, close it, then lock
            button.innerHTML = vaultMarkup(info);
            button.classList.add('lq-vault-open', 'lq-vault-closing');
            var finish = wait(40).then(function () {
                button.classList.remove('lq-vault-open');
                return wait(240);
            }).then(function () {
                button.classList.remove('lq-vault-closing');
                button.classList.add('lq-vault-closed');
                button.innerHTML = '<span class="ss-label lq-vault-done">' + (info.reverse ? UNLOCK : LOCK) + '<span>' + info.done + '</span></span>';
                return wait(560);
            });
            if (event.detail && event.detail.waitFor) { event.detail.waitFor.push(finish); }
        });
        form.addEventListener('safe-submit:failed', function () {
            var button = form._lqVaultBtn;
            if (!button) { return; }
            // safe-submit puts the original label back; just drop our classes
            setTimeout(function () {
                button.classList.remove('lq-vaulting', 'lq-vault-open', 'lq-vault-closed', 'lq-vault-rev');
            }, 0);
        });
    }

    // =====================================================================================
    // Magnetic Dock Nav
    // =====================================================================================
    var DOCK_SELECTOR = '[data-lq-dock], .ih-chips';
    var ACTIVE = '.is-on, .active, .is-active, .is-current, [aria-current]:not([aria-current="false"]), [aria-pressed="true"]';

    function dockItems(dock) {
        var sel = dock.getAttribute('data-lq-dock-items') || '[data-lq-dock-item], :scope > a, :scope > button';
        try { return Array.prototype.slice.call(dock.querySelectorAll(sel)); }
        catch (e) { return Array.prototype.slice.call(dock.querySelectorAll('a, button')); }
    }

    function initDock(dock) {
        if (dock._lqDock) { return; }
        var items = dockItems(dock).filter(function (el) { return !el.hidden; });
        if (items.length < 2) { return; }
        dock._lqDock = true;
        if (getComputedStyle(dock).position === 'static') { dock.style.position = 'relative'; }
        var lens = document.createElement('span');
        lens.className = 'lq-dock-lens';
        lens.setAttribute('aria-hidden', 'true');
        var hover = document.createElement('span');
        hover.className = 'lq-dock-hover';
        hover.setAttribute('aria-hidden', 'true');
        dock.insertBefore(hover, dock.firstChild);
        dock.insertBefore(lens, dock.firstChild);
        items.forEach(function (el) { el.classList.add('lq-dock-item'); });
        dock.classList.add('lq-dock-ready');

        var current = null;

        function box(el) {
            return { x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight };
        }
        function put(target, el, instant, pull) {
            if (!el) { target.style.opacity = '0'; return; }
            var b = box(el);
            var dx = pull ? pull : 0;
            if (instant) { target.style.transition = 'none'; }
            target.style.width = b.w + 'px';
            target.style.height = b.h + 'px';
            target.style.transform = 'translate(' + (b.x + dx) + 'px,' + b.y + 'px)';
            target.style.opacity = '1';
            if (instant) { void target.offsetWidth; target.style.transition = ''; }
        }
        function findActive() {
            var found = null;
            items.forEach(function (el) { if (!found && el.matches(ACTIVE)) { found = el; } });
            return found;
        }
        function setCurrent(el, instant) {
            if (current && current !== el) { current.classList.remove('is-lq-cur'); }
            current = el;
            if (el) { el.classList.add('is-lq-cur'); }
            put(lens, el, instant);
        }

        setCurrent(findActive(), true);

        items.forEach(function (el) {
            el.addEventListener('pointerenter', function () { put(hover, el, hover.style.opacity !== '1'); });
            el.addEventListener('pointermove', function (e) {
                if (reduceMotion || e.pointerType === 'touch') { return; }
                var b = el.getBoundingClientRect();
                var pull = ((e.clientX - (b.left + b.width / 2)) / b.width) * 6;   // a little magnetic tug
                put(hover, el, false, pull);
            });
            el.addEventListener('focus', function () { if (el.matches(':focus-visible')) { put(hover, el, false); } });
            el.addEventListener('blur', function () { hover.style.opacity = '0'; });
            el.addEventListener('click', function (e) {
                if (e.defaultPrevented) { return; }
                // the lens leaps to the clicked item at once (a link then loads as usual)
                if (el.tagName === 'A' && el.getAttribute('href')) { setCurrent(el, false); }
            });
        });
        dock.addEventListener('pointerleave', function () { hover.style.opacity = '0'; });

        // in-page toggles (aria-pressed / class changes): follow them
        if (window.MutationObserver) {
            new MutationObserver(function () {
                var now = findActive();
                if (now !== current) { setCurrent(now, false); }
            }).observe(dock, { subtree: true, attributes: true, attributeFilter: ['class', 'aria-pressed', 'aria-current'] });
        }
        // a row that wraps onto two lines (phones) gets softer corners than a one-line pill
        function markWrap() {
            var wrapped = items.length > 1 && items[items.length - 1].offsetTop > items[0].offsetTop + 4;
            if (dock.classList.contains('lq-dock-wrapped') !== wrapped) { dock.classList.toggle('lq-dock-wrapped', wrapped); }
        }
        markWrap();
        var relayout = function () { markWrap(); setCurrent(current, true); };
        if (window.ResizeObserver) { new ResizeObserver(relayout).observe(dock); }
        window.addEventListener('resize', relayout);
        window.addEventListener('pageshow', function () { setCurrent(findActive(), true); });
        if (document.fonts && document.fonts.ready) { document.fonts.ready.then(relayout); }
    }

    // =====================================================================================
    function init() {
        Array.prototype.forEach.call(document.querySelectorAll('form.cp-form, form[data-lq-vault]'), bindVault);
        Array.prototype.forEach.call(document.querySelectorAll(DOCK_SELECTOR), initDock);
    }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})();
