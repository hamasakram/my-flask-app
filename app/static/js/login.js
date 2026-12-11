/*
 * Login page motion (from the owner's "password field breaks" reference video), in the
 * app's own Rose Folio look:
 *   - the password shows as our own dots (last letter visible for a moment), with an eye;
 *   - wrong username / password: the field's bottom edge cracks and tilts, the dots slide
 *     off it and fall out of the card, the field clears and says why;
 *   - right: the button says "Signing in…" then "Signed in", the dots gather into a green
 *     tick, the card lifts away and the blurred app behind it comes into focus;
 *   - after Log out the app behind blurs again and the card comes back.
 * Without JavaScript the form still posts normally. Sign-in is sent with fetch (like
 * safe-submit.js: X-Safe-Submit header, dropped connections retried 4 times).
 */
(function () {
    'use strict';

    var root = document.documentElement;
    var stage = document.querySelector('[data-login]');
    if (!stage) { return; }
    var form = stage.querySelector('form');
    var input = stage.querySelector('[data-pw] input');
    var wrap = stage.querySelector('[data-pw]');
    var dotsBox = stage.querySelector('[data-dots]');
    var eye = stage.querySelector('[data-eye]');
    var hint = stage.querySelector('[data-hint]');
    var button = form.querySelector('button[type="submit"]');
    var user = form.querySelector('#username');
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var MAX_ATTEMPTS = 4;
    var revealTimer = null;
    var lastLen = 0;
    var busy = false;

    // ---------------------------------------------------------------- arriving
    // Coming back from Log out: start with the app in focus, then blur it and bring the card in.
    var fromApp = root.classList.contains('lg-from-app');
    try { sessionStorage.removeItem('rnLoggedOut'); } catch (e) { /* private mode */ }
    if (fromApp) {
        requestAnimationFrame(function () {
            requestAnimationFrame(function () { root.classList.remove('lg-from-app'); });
        });
    }

    // ---------------------------------------------------------------- dots
    function setHint(text, tone) {
        if (!hint) { return; }
        hint.textContent = text || '';
        hint.className = 'lg-hint' + (tone ? ' is-' + tone : '');
    }

    function render(showLast) {
        var len = input.value.length;
        var showing = input.type === 'text';
        wrap.classList.toggle('has-dots', len > 0 && !showing);
        if (showing) { dotsBox.innerHTML = ''; lastLen = len; return; }
        var html = '';
        for (var i = 0; i < len; i++) {
            if (showLast && i === len - 1) {
                var ch = input.value.charAt(i).replace(/&/g, '&amp;').replace(/</g, '&lt;');
                html += '<span class="lg-dot is-char">' + ch + '</span>';
            } else {
                html += '<span class="lg-dot"></span>';
            }
        }
        html += '<span class="lg-caret"></span>';
        dotsBox.innerHTML = html;
        // keep the newest dots in view when the password is longer than the box
        dotsBox.classList.toggle('is-overflow', dotsBox.scrollWidth > dotsBox.clientWidth + 1);
        lastLen = len;
    }

    input.addEventListener('input', function () {
        var grew = input.value.length > lastLen;
        wrap.classList.remove('is-error', 'is-ok');
        if (hint && hint.classList.contains('is-error')) { setHint(''); }
        render(grew && !reduceMotion);
        clearTimeout(revealTimer);
        if (grew) { revealTimer = setTimeout(function () { render(false); }, 650); }
    });
    input.addEventListener('focus', function () { wrap.classList.add('is-focus'); });
    input.addEventListener('blur', function () { wrap.classList.remove('is-focus'); render(false); });

    if (eye) {
        eye.addEventListener('click', function () {
            var show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            eye.setAttribute('aria-pressed', show ? 'true' : 'false');
            eye.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
            wrap.classList.toggle('is-shown', show);
            render(false);
            input.focus({ preventScroll: true });
            try { input.setSelectionRange(input.value.length, input.value.length); } catch (e) { /* ignore */ }
        });
    }

    // Caps Lock warning (the field's hint line)
    function capsCheck(e) {
        if (!e.getModifierState) { return; }
        var on = e.getModifierState('CapsLock');
        if (on && (!hint.classList.contains('is-error'))) { setHint('Caps Lock is on', 'warn'); }
        else if (!on && hint.classList.contains('is-warn')) { setHint(''); }
    }
    [input, user].forEach(function (el) { el && el.addEventListener('keyup', capsCheck); el && el.addEventListener('keydown', capsCheck); });

    // Password managers sometimes fill the box without an input event.
    ['change', 'animationstart'].forEach(function (name) { input.addEventListener(name, function () { render(false); }); });
    setTimeout(function () { render(false); }, 400);

    // ---------------------------------------------------------------- wrong password
    function breakField(message) {
        var dots = Array.prototype.slice.call(dotsBox.querySelectorAll('.lg-dot'));
        var field = wrap.getBoundingClientRect();
        wrap.classList.add('is-error');
        setHint(message, 'error');
        if (reduceMotion || !dots.length || !document.body.animate) {
            input.value = ''; render(false); input.focus();
            return;
        }
        var layer = document.createElement('div');
        layer.className = 'lg-spill';
        layer.setAttribute('aria-hidden', 'true');
        document.body.appendChild(layer);
        var tilt = 10 * Math.PI / 180;
        var bottom = window.innerHeight + 60;
        var longest = 0;
        dots.forEach(function (dot, i) {
            var r = dot.getBoundingClientRect();
            var clone = document.createElement('span');
            clone.className = 'lg-dot lg-dot-fall';
            clone.style.left = r.left + 'px';
            clone.style.top = r.top + 'px';
            layer.appendChild(clone);
            var drop = Math.max(6, field.bottom - r.bottom - 2);         // onto the tilted edge
            var run = field.right - r.left + 6 + Math.random() * 10;     // roll past the right end
            var slope = run * Math.tan(tilt);
            var fall = bottom - r.top;
            var drift = 10 + Math.random() * 40;
            var spin = (Math.random() * 300 + 120) * (Math.random() < 0.5 ? -1 : 1);
            var duration = 950 + Math.random() * 350;
            var delay = (dots.length - 1 - i) * 28 + 120;                // rightmost first
            longest = Math.max(longest, duration + delay);
            clone.animate([
                { transform: 'translate(0, 0)', easing: 'cubic-bezier(.5,0,.9,.6)' },
                { transform: 'translate(0, ' + drop + 'px)', offset: 0.1, easing: 'cubic-bezier(.35,0,.85,.55)' },
                { transform: 'translate(' + run + 'px, ' + (drop + slope) + 'px) rotate(' + (spin * 0.35) + 'deg)', offset: 0.46, easing: 'cubic-bezier(.45,0,1,.5)' },
                { transform: 'translate(' + (run + drift) + 'px, ' + fall + 'px) rotate(' + spin + 'deg)', opacity: 0.9 }
            ], { duration: duration, delay: delay, fill: 'forwards' });
        });
        input.value = '';
        render(false);
        wrap.classList.add('is-cracked');
        setTimeout(function () { wrap.classList.remove('is-cracked'); }, 900);
        setTimeout(function () { layer.remove(); }, longest + 80);
        setTimeout(function () { input.focus({ preventScroll: true }); }, 380);
    }

    // ---------------------------------------------------------------- signed in
    function signedIn(target) {
        button.classList.remove('is-busy');
        button.classList.add('is-done');
        setButton('Signed in');
        wrap.classList.add('is-ok');
        setHint('', '');
        var go = function () { window.location.assign(target); };
        if (reduceMotion) { go(); return; }
        var dots = Array.prototype.slice.call(dotsBox.querySelectorAll('.lg-dot'));
        var box = dotsBox.getBoundingClientRect();
        var middle = box.left + Math.min(box.width, dots.length * 14) / 2;
        dots.forEach(function (dot) {
            var r = dot.getBoundingClientRect();
            if (dot.animate) {
                dot.animate([{ transform: 'translateX(0)' }, { transform: 'translateX(' + (middle - r.left - r.width / 2) + 'px) scale(.6)', opacity: 0.4 }],
                    { duration: 300, easing: 'cubic-bezier(.5,0,.2,1)', fill: 'forwards' });
            }
        });
        setTimeout(function () { wrap.classList.add('is-ticked'); }, 260);
        setTimeout(function () { root.classList.add('lg-leaving'); }, 640);
        setTimeout(go, 1080);
    }

    // ---------------------------------------------------------------- sending
    function setButton(text) {
        var label = button.querySelector('[data-label]');
        if (label) { label.textContent = text; }
    }
    function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

    function send(body, url) {
        return fetch(url, {
            method: 'POST',
            body: body,
            credentials: 'same-origin',
            headers: { 'X-Safe-Submit': '1', 'Accept': 'application/json, text/html;q=0.9, */*;q=0.8' }
        });
    }

    function sendWithRetry(body, url) {
        var attempt = 0;
        function run() {
            attempt += 1;
            return send(body, url).catch(function (err) {
                if (attempt < MAX_ATTEMPTS) {
                    setHint('Connection dropped — trying again (' + (attempt + 1) + ' of ' + MAX_ATTEMPTS + ')…', 'warn');
                    return wait(800 * attempt).then(run);
                }
                throw err;
            });
        }
        return run();
    }

    function messageFrom(html) {
        try {
            var doc = new DOMParser().parseFromString(html, 'text/html');
            var flash = doc.querySelector('.flash-danger, .flash.danger, .flash-container .flash, .alert-danger');
            var text = flash ? flash.textContent.replace(/[×✕]/g, '').replace(/\s+/g, ' ').trim() : '';
            return text || 'Wrong username or password.';
        } catch (e) { return 'Wrong username or password.'; }
    }

    form.addEventListener('submit', function (e) {
        if (!window.fetch || !window.Promise) { return; }   // very old browser: normal post
        e.preventDefault();
        if (busy) { return; }
        busy = true;
        var url = form.getAttribute('action') || window.location.href;
        var body = new FormData(form);
        button.classList.add('is-busy');
        button.disabled = true;
        setButton('Signing in…');
        if (hint && !hint.classList.contains('is-warn')) { setHint(''); }
        sendWithRetry(body, url).then(function (response) {
            var type = response.headers.get('Content-Type') || '';
            if (type.indexOf('application/json') !== -1) {
                return response.json().then(function (data) {
                    if (data && data.safe_redirect) { signedIn(data.safe_redirect); return; }
                    throw new Error('unexpected');
                });
            }
            return response.text().then(function (html) {
                busy = false;
                button.disabled = false;
                button.classList.remove('is-busy');
                setButton('Sign In');
                if (response.status >= 500) { setHint('Something went wrong on the server — please try again.', 'error'); return; }
                breakField(messageFrom(html));
            });
        }).catch(function () {
            busy = false;
            button.disabled = false;
            button.classList.remove('is-busy');
            setButton('Sign In');
            setHint('Could not reach the server — check the connection and try again.', 'error');
        });
    });

    render(false);
})();
