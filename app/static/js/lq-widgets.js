/*
 * lq-widgets — Rose Liquid widgets (from the owner's "Liquid Glass Components" video),
 * in the app's own Rose Folio colours:
 *   Card Stack       [data-lq-stack]      fans out on hover / focus (CSS), tap on touch screens
 *   Liquid Compass   [data-lq-compass]    needle swings to the data; follows the pointer on hover
 *   Radial Orbit     [data-lq-orbit]      floating "+" that springs open into quick-add pages
 *   Pure Refraction  img[data-lq-loupe]   glass loupe that magnifies screenshots (hold on phones)
 *                    .fd-head h1          small decorative lens over the greeting (desktop)
 * (Glass Spotlight is the Ctrl/⌘K palette in folio.js.)
 */
(function () {
    'use strict';

    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var finePointer = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;
    function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

    // ------------------------------------------------------------------ Card Stack
    function stacks() {
        $all('[data-lq-stack]').forEach(function (stack) {
            // Touch screens have no hover: the first tap fans the cards out, the next tap opens one.
            stack.addEventListener('click', function (e) {
                if (finePointer || stack.classList.contains('is-open')) { return; }
                e.preventDefault();
                stack.classList.add('is-open');
            });
            stack.addEventListener('keydown', function (e) {
                if (e.key === 'Escape') { stack.classList.remove('is-open'); stack.blur(); }
            });
            document.addEventListener('click', function (e) {
                if (!stack.contains(e.target)) { stack.classList.remove('is-open'); }
            });
        });
    }

    // ------------------------------------------------------------------ Liquid Compass
    var POINTS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
    function heading(deg) {
        var d = ((Math.round(deg) % 360) + 360) % 360;
        return POINTS[Math.round(d / 45) % 8] + ' · ' + ('00' + d).slice(-3) + '°';
    }
    function compasses() {
        $all('[data-lq-compass]').forEach(function (box) {
            var needle = box.querySelector('.lq-needle');
            var bead = box.querySelector('.lq-bead');
            var card = box.closest('.lq-compass-card') || box;
            var readout = card.querySelector('[data-lq-readout]');
            var dataText = readout ? readout.textContent : '';
            var target = parseFloat(box.getAttribute('data-angle')) || 0;
            var current = 0;
            function setAngle(a) { current = a; needle.style.setProperty('--a', a + 'deg'); }
            // swing from north to the data angle once the dial is on screen
            if (reduceMotion) { setAngle(target); } else {
                setAngle(0);
                var swung = false;
                var swing = function () { if (!swung) { swung = true; requestAnimationFrame(function () { setAngle(target); }); } };
                if ('IntersectionObserver' in window) {
                    var io = new IntersectionObserver(function (es) { if (es.some(function (x) { return x.isIntersecting; })) { swing(); io.disconnect(); } });
                    io.observe(box);
                } else { swing(); }
                setTimeout(swing, 2500);
            }
            if (!finePointer && !window.PointerEvent) { return; }
            function track(e) {
                var r = box.getBoundingClientRect();
                var dx = e.clientX - (r.left + r.width / 2);
                var dy = e.clientY - (r.top + r.height / 2);
                var deg = Math.atan2(dx, -dy) * 180 / Math.PI;           // 0 = north, clockwise
                // take the short way round so the needle never spins the long way
                var delta = ((deg - current) % 360 + 540) % 360 - 180;
                box.classList.add('is-tracking');
                setAngle(current + delta);
                if (bead) { bead.style.setProperty('--b', (current) + 'deg'); }
                if (readout) { readout.textContent = heading(deg); }
            }
            function release() {
                box.classList.remove('is-tracking');
                var delta = ((target - current) % 360 + 540) % 360 - 180;
                setAngle(current + delta);
                if (readout) { readout.textContent = dataText; }
            }
            card.addEventListener('pointermove', function (e) { if (e.pointerType === 'mouse' || e.buttons) { track(e); } });
            card.addEventListener('pointerdown', function (e) { if (e.pointerType !== 'mouse' && box.contains(e.target)) { track(e); } });
            card.addEventListener('pointerleave', release);
            card.addEventListener('pointerup', function (e) { if (e.pointerType !== 'mouse') { release(); } });
            card.addEventListener('pointercancel', release);
        });
    }

    // ------------------------------------------------------------------ Radial Orbit
    function orbit() {
        var nav = document.querySelector('[data-lq-orbit]');
        if (!nav) { return; }
        document.body.classList.add('has-lq-orbit');
        var fab = nav.querySelector('[data-lq-orbit-toggle]');
        var items = $all('.lq-orbit-item', nav);
        var scrim = document.createElement('div');
        scrim.className = 'lq-orbit-scrim';
        scrim.setAttribute('aria-hidden', 'true');
        nav.parentNode.insertBefore(scrim, nav);
        function set(open, focusFirst) {
            nav.classList.toggle('is-open', open);
            scrim.classList.toggle('is-on', open);
            fab.setAttribute('aria-expanded', open ? 'true' : 'false');
            fab.setAttribute('aria-label', open ? 'Close quick add' : 'Quick add');
            items.forEach(function (a) { a.tabIndex = open ? 0 : -1; });
            if (open && focusFirst && items[0]) { setTimeout(function () { items[0].focus(); }, 60); }
        }
        fab.addEventListener('click', function (e) { set(!nav.classList.contains('is-open'), e.detail === 0); });
        scrim.addEventListener('click', function () { set(false); });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && nav.classList.contains('is-open')) { set(false); fab.focus(); }
        });
        nav.addEventListener('keydown', function (e) {
            if (!nav.classList.contains('is-open')) { return; }
            var i = items.indexOf(document.activeElement);
            var n = items.length;
            if (!n) { return; }
            if (e.key === 'ArrowUp' || e.key === 'ArrowRight') { e.preventDefault(); items[i < 0 ? 0 : (i + 1) % n].focus(); }
            else if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') { e.preventDefault(); items[i < 0 ? n - 1 : (i - 1 + n) % n].focus(); }
            else if (e.key === 'Home') { e.preventDefault(); items[0].focus(); }
            else if (e.key === 'End') { e.preventDefault(); items[n - 1].focus(); }
        });
        // closing when focus leaves the orbit (Tab past the last action)
        nav.addEventListener('focusout', function (e) {
            if (nav.classList.contains('is-open') && e.relatedTarget && !nav.contains(e.relatedTarget)) { set(false); }
        });
        window.addEventListener('pageshow', function () { set(false); });
        // tuck the button away while scrolling down; bring it back on scroll up, near the end, or when focused
        var lastY = window.pageYOffset, ticking = false;
        window.addEventListener('scroll', function () {
            if (ticking) { return; }
            ticking = true;
            requestAnimationFrame(function () {
                ticking = false;
                var y = window.pageYOffset, dy = y - lastY;
                var nearEnd = window.innerHeight + y >= document.documentElement.scrollHeight - 80;
                if (nearEnd || y < 40 || dy < -6) { nav.classList.remove('is-tucked'); }
                else if (dy > 6 && !nav.classList.contains('is-open')) { nav.classList.add('is-tucked'); }
                if (Math.abs(dy) > 6) { lastY = y; }
            });
        }, { passive: true });
        fab.addEventListener('focus', function () { nav.classList.remove('is-tucked'); });
        set(false);
    }

    // ------------------------------------------------------------------ Pure Refraction loupe
    function loupes() {
        var imgs = $all('img[data-lq-loupe]');
        if (!imgs.length) { return; }
        var lens = document.createElement('div');
        lens.className = 'lq-loupe';
        lens.setAttribute('aria-hidden', 'true');
        document.body.appendChild(lens);
        var active = null;
        var touchTimer = null;

        function zoomFor(img, rect) {
            var natural = img.naturalWidth || rect.width;
            return Math.max(2.2, Math.min(natural / Math.max(rect.width, 1), rect.width < 160 ? 8 : 5));
        }
        function place(img, x, y) {
            var r = img.getBoundingClientRect();
            if (x < r.left || x > r.right || y < r.top || y > r.bottom) { hide(); return; }
            var z = zoomFor(img, r);
            var d = lens.offsetWidth || 170;
            lens.style.backgroundImage = 'url("' + (img.currentSrc || img.src).replace(/"/g, '%22') + '")';
            lens.style.backgroundSize = (r.width * z) + 'px ' + (r.height * z) + 'px';
            lens.style.backgroundPosition = (d / 2 - (x - r.left) * z) + 'px ' + (d / 2 - (y - r.top) * z) + 'px';
            lens.style.left = x + 'px';
            lens.style.top = y + 'px';
            lens.classList.add('is-on');
            img.classList.add('is-looking');
            active = img;
        }
        function hide() {
            lens.classList.remove('is-on');
            if (active) { active.classList.remove('is-looking'); }
            active = null;
        }
        imgs.forEach(function (img) {
            img.classList.add('lq-loupe-src');
            img.addEventListener('mousemove', function (e) { place(img, e.clientX, e.clientY); });
            img.addEventListener('mouseleave', hide);
            // phones: press and hold to look, drag to move the loupe, lift to stop
            img.addEventListener('touchstart', function (e) {
                var t = e.touches[0];
                clearTimeout(touchTimer);
                touchTimer = setTimeout(function () { place(img, t.clientX, t.clientY); }, 280);
            }, { passive: true });
            img.addEventListener('touchmove', function (e) {
                if (active !== img) { clearTimeout(touchTimer); return; }
                e.preventDefault();
                var t = e.touches[0];
                place(img, t.clientX, t.clientY);
            }, { passive: false });
            ['touchend', 'touchcancel'].forEach(function (n) {
                img.addEventListener(n, function (e) {
                    clearTimeout(touchTimer);
                    if (active === img) { e.preventDefault(); hide(); }
                });
            });
            img.addEventListener('contextmenu', function (e) { if (active === img) { e.preventDefault(); } });
        });
        window.addEventListener('scroll', hide, { passive: true });
    }

    // decorative lens over the dashboard greeting
    function headingLens() {
        if (!finePointer || reduceMotion) { return; }
        $all('.fd-head h1').forEach(function (h) {
            var lens = null, copy = null;
            var SCALE = 1.45;
            function build() {
                if (!lens) {
                    lens = document.createElement('span');
                    lens.className = 'lq-glens';
                    lens.setAttribute('aria-hidden', 'true');
                    copy = document.createElement('span');
                    copy.className = 'lq-glens-copy';
                    lens.appendChild(copy);
                    h.appendChild(lens);
                }
                // fresh copy each time (the greeting changes with the time of day)
                var clone = h.cloneNode(true);
                var inner = clone.querySelector('.lq-glens');
                if (inner) { inner.remove(); }
                copy.innerHTML = clone.innerHTML;
                copy.style.width = h.clientWidth + 'px';
                copy.style.whiteSpace = 'normal';
            }
            h.addEventListener('mouseenter', build);
            h.addEventListener('mousemove', function (e) {
                if (!lens) { build(); }
                var r = h.getBoundingClientRect();
                var x = e.clientX - r.left, y = e.clientY - r.top;
                var R = 46;
                lens.style.left = x + 'px';
                lens.style.top = y + 'px';
                copy.style.transform = 'translate(' + (R - x * SCALE) + 'px, ' + (R - y * SCALE) + 'px) scale(' + SCALE + ')';
                lens.classList.add('is-on');
            });
            h.addEventListener('mouseleave', function () { if (lens) { lens.classList.remove('is-on'); } });
        });
    }

    function init() {
        stacks();
        compasses();
        orbit();
        loupes();
        headingLens();
    }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})();
