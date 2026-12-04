/*
 * Upload pill — every <input type="file"> on the site becomes an animated drop pill:
 *
 *   idle      "Drop file to upload" (on phones: "Tap to choose a file")
 *   over      a file is dragged over it: pale green, dashed edge, "Release to upload"
 *   ready     the file drops into the pill (file name shown, image thumbnail or type tag)
 *   uploading when the form is saved: the real upload percentage rises above the pill
 *   done      green sweeps across, the cloud arrow lifts, a check is drawn, and the pill
 *             shrinks to "✓ Uploaded" — then the page moves on
 *
 * The real <input> stays inside the pill (invisible, covering it), so clicking, dropping,
 * "required" and the form data all work exactly as before. Progress and the finish come from
 * safe-submit.js events (safe-submit:start / :progress / :done / :failed).
 * Opt out with data-upload-pill="off" on the input.
 */
(function () {
    'use strict';

    var touch = window.matchMedia && window.matchMedia('(hover: none)').matches;
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    var ICON_CLOUD = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        + '<path d="M7 18a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 8.6 3.9 3.9 0 0 1 17.5 18"/>'
        + '<path class="up-arrow" d="M12 21v-8m0 0-3 3m3-3 3 3"/></svg>';
    var ICON_CHECK = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        + '<path class="up-check-path" d="M5 12.5l4.2 4.2L19 7"/></svg>';

    function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, reduceMotion ? Math.min(ms, 60) : ms); }); }

    function shortName(name, max) {
        if (name.length <= max) { return name; }
        var dot = name.lastIndexOf('.');
        var ext = dot > 0 ? name.slice(dot) : '';
        var keep = Math.max(4, max - ext.length - 1);
        return name.slice(0, keep) + '…' + ext;
    }

    function idleText(input) {
        var many = input.multiple;
        if (touch) { return many ? 'Tap to choose files' : 'Tap to choose a file'; }
        return many ? 'Drop files to upload' : 'Drop file to upload';
    }

    function setState(pill, state) {
        pill.setAttribute('data-state', state);
    }

    function enhance(input) {
        if (input.getAttribute('data-upload-pill') === 'off' || input.closest('.up-pill')) { return; }

        var pill = document.createElement('div');
        pill.className = 'up-pill';
        pill.innerHTML =
            '<span class="up-pct" aria-hidden="true"></span>'
            + '<span class="up-fill" aria-hidden="true"></span>'
            + '<span class="up-bar" aria-hidden="true"><span></span></span>'
            + '<span class="up-ico" aria-hidden="true">' + ICON_CLOUD + '</span>'
            + '<span class="up-doc" aria-hidden="true"><img class="up-thumb" alt=""><span class="up-tag"></span></span>'
            + '<span class="up-text"></span>'
            + '<button type="button" class="up-clear" aria-label="Remove file">'
            + '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>';
        input.parentNode.insertBefore(pill, input);
        pill.appendChild(input);
        input.classList.add('up-input');

        var text = pill.querySelector('.up-text');
        var tag = pill.querySelector('.up-tag');
        var thumb = pill.querySelector('.up-thumb');
        var pct = pill.querySelector('.up-pct');
        var bar = pill.querySelector('.up-bar span');
        var ico = pill.querySelector('.up-ico');
        var clear = pill.querySelector('.up-clear');
        var thumbUrl = null;
        var depth = 0;

        function showFiles() {
            var files = input.files;
            if (thumbUrl) { URL.revokeObjectURL(thumbUrl); thumbUrl = null; }
            if (!files || !files.length) {
                text.textContent = idleText(input);
                pill.classList.remove('has-thumb');
                setState(pill, 'idle');
                return;
            }
            var first = files[0];
            var ext = (first.name.split('.').pop() || '').slice(0, 4).toUpperCase();
            tag.textContent = files.length > 1 ? files.length : (ext || 'FILE');
            if (/^image\//.test(first.type) && window.URL && URL.createObjectURL) {
                thumbUrl = URL.createObjectURL(first);
                thumb.src = thumbUrl;
                pill.classList.add('has-thumb');
            } else {
                pill.classList.remove('has-thumb');
            }
            text.textContent = files.length > 1 ? files.length + ' files' : shortName(first.name, touch ? 22 : 30);
            pill.title = Array.prototype.map.call(files, function (f) { return f.name; }).join(', ');
            setState(pill, 'ready');
            // replay the drop-in each time a file is picked
            pill.classList.remove('up-dropped');
            void pill.offsetWidth;
            pill.classList.add('up-dropped');
        }

        input.addEventListener('change', showFiles);
        input.addEventListener('dragenter', function () {
            depth += 1;
            pill.classList.add('is-over');
            text.setAttribute('data-was', text.textContent);
            text.textContent = 'Release to upload';
        });
        input.addEventListener('dragleave', function () {
            depth = Math.max(0, depth - 1);
            if (!depth) {
                pill.classList.remove('is-over');
                if (text.hasAttribute('data-was')) { text.textContent = text.getAttribute('data-was'); }
            }
        });
        input.addEventListener('drop', function () {
            depth = 0;
            pill.classList.remove('is-over');
            text.removeAttribute('data-was');
            // the browser puts the dropped file into the input and fires "change"
        });
        clear.addEventListener('click', function () {
            input.value = '';
            showFiles();
            input.dispatchEvent(new Event('change', { bubbles: true }));
        });

        // ---- uploading (events from safe-submit.js) ----
        var form = input.form;
        if (form) {
            form.addEventListener('safe-submit:start', function () {
                if (!input.files || !input.files.length) { return; }
                pct.textContent = '0%';
                pct.removeAttribute('data-band');
                bar.style.transform = 'scaleX(0)';
                setState(pill, 'uploading');
            });
            form.addEventListener('safe-submit:progress', function (event) {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                var detail = event.detail || {};
                if (!detail.total) { return; }
                var value = Math.max(0, Math.min(100, Math.round(detail.loaded / detail.total * 100)));
                pct.textContent = value + '%';
                pct.setAttribute('data-band', value >= 100 ? 'done' : value >= 60 ? 'high' : 'low');
                bar.style.transform = 'scaleX(' + (value / 100) + ')';
            });
            form.addEventListener('safe-submit:done', function (event) {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                var finish = finishUpload();
                if (event.detail && event.detail.waitFor) { event.detail.waitFor.push(finish); }
            });
            form.addEventListener('safe-submit:failed', function () {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                pct.textContent = '';
                setState(pill, 'ready');
                pill.classList.remove('up-shake');
                void pill.offsetWidth;
                pill.classList.add('up-shake');
            });
        }

        function finishUpload() {
            pct.textContent = '100%';
            pct.setAttribute('data-band', 'done');
            bar.style.transform = 'scaleX(1)';
            // 1) green sweeps across  2) cloud arrow lifts  3) check is drawn  4) shrink to "Uploaded"
            return wait(160)
                .then(function () { setState(pill, 'filling'); return wait(320); })
                .then(function () { setState(pill, 'lifted'); return wait(260); })
                .then(function () {
                    ico.innerHTML = ICON_CHECK;
                    setState(pill, 'checked');
                    return wait(240);
                })
                .then(function () {
                    // measure the small "✓ Uploaded" pill, then animate the width down to it
                    var from = pill.offsetWidth;
                    text.textContent = 'Uploaded';
                    setState(pill, 'done');
                    pill.classList.add('up-shrunk');
                    pill.style.width = '';
                    var to = pill.offsetWidth;
                    pill.style.width = from + 'px';
                    void pill.offsetWidth;
                    pill.style.width = to + 'px';
                    return wait(420);
                });
        }

        // Back button: show the chosen file again, ready to save.
        window.addEventListener('pageshow', function () {
            if (['uploading', 'filling', 'lifted', 'checked', 'done'].indexOf(pill.getAttribute('data-state')) !== -1) {
                ico.innerHTML = ICON_CLOUD;
                pill.classList.remove('up-shrunk');
                pill.style.width = '';
                pct.textContent = '';
                showFiles();
            }
        });

        showFiles();
    }

    function init() {
        Array.prototype.forEach.call(document.querySelectorAll('input[type="file"]'), enhance);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
