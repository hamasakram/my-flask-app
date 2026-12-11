/*
 * Upload pill — "Cloud Drop" (owner's Liquid Glass Components video, Rose Folio colours).
 * Every <input type="file"> on the site becomes an animated pill:
 *
 *   idle      cloud icon + "Upload" (· "or drop a file" / "tap to choose a file")
 *   over      a file is dragged over it: pale rose, dashed edge, "Release to upload"
 *   ready     the file icon rises into the pill: "Ready · photo.jpg · 1.2 MB"
 *   uploading when the form is saved the pill widens and fills with a rose liquid wave to the
 *             real upload percentage: "Uploading… 63%"
 *   done      the liquid turns green: "✓ Uploaded · 1.2 MB" — then the page moves on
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
    var ICON_CHECK = '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        + '<path class="up-check-path" d="M5 12.5l4.2 4.2L19 7"/></svg>';
    // a gentle wave across the top of the liquid (two periods, slid sideways forever)
    var WAVE = '<svg class="up-wave" viewBox="0 0 200 12" preserveAspectRatio="none" aria-hidden="true">'
        + '<path d="M0 6 Q 25 0 50 6 T 100 6 T 150 6 T 200 6 V 12 H 0 Z"/></svg>';

    function wait(ms) { return new Promise(function (resolve) { setTimeout(resolve, reduceMotion ? Math.min(ms, 60) : ms); }); }

    function shortName(name, max) {
        if (name.length <= max) { return name; }
        var dot = name.lastIndexOf('.');
        var ext = dot > 0 ? name.slice(dot) : '';
        var keep = Math.max(4, max - ext.length - 1);
        return name.slice(0, keep) + '…' + ext;
    }

    function fileSize(bytes) {
        if (!bytes && bytes !== 0) { return ''; }
        if (bytes < 1024) { return bytes + ' B'; }
        if (bytes < 1024 * 1024) { return Math.max(1, Math.round(bytes / 1024)) + ' KB'; }
        return (bytes / (1024 * 1024)).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0) + ' MB';
    }

    function totalSize(files) {
        var sum = 0;
        Array.prototype.forEach.call(files || [], function (f) { sum += f.size || 0; });
        return sum;
    }

    function setState(pill, state) { pill.setAttribute('data-state', state); }

    function enhance(input) {
        if (input.getAttribute('data-upload-pill') === 'off' || input.closest('.up-pill')) { return; }

        var pill = document.createElement('div');
        pill.className = 'up-pill';
        pill.innerHTML =
            '<span class="up-pct" aria-hidden="true"></span>'
            + '<span class="up-ico" aria-hidden="true">' + ICON_CLOUD + '</span>'
            + '<span class="up-doc" aria-hidden="true"><img class="up-thumb" alt=""><span class="up-tag"></span></span>'
            + '<span class="up-text"><b class="up-main"></b><span class="up-sub"></span></span>'
            + '<span class="up-center" aria-hidden="true"></span>'
            + '<span class="up-liquid" aria-hidden="true"><span class="up-liquid-body">' + WAVE + '<span class="up-liquid-clip"><span class="up-center up-center-on"></span></span></span></span>'
            + '<span class="up-live" role="status" aria-live="polite"></span>'
            + '<button type="button" class="up-clear" aria-label="Remove file">'
            + '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>';
        input.parentNode.insertBefore(pill, input);
        pill.appendChild(input);
        input.classList.add('up-input');

        var main = pill.querySelector('.up-main');
        var sub = pill.querySelector('.up-sub');
        var tag = pill.querySelector('.up-tag');
        var thumb = pill.querySelector('.up-thumb');
        var center = pill.querySelector('.up-center');
        var centerOn = pill.querySelector('.up-center-on');
        var body = pill.querySelector('.up-liquid-body');
        var live = pill.querySelector('.up-live');
        var clear = pill.querySelector('.up-clear');
        var thumbUrl = null;
        var depth = 0;
        var sizeText = '';
        var level = 0;
        var creep = null;

        function label(html) {
            center.innerHTML = html;
            centerOn.innerHTML = html;
            // the white copy must sit exactly over the ink one, whatever the pill's height
            centerOn.style.height = pill.clientHeight + 'px';
        }
        function setLevel(value) {
            level = Math.max(level, Math.min(100, value));
            body.style.height = level + '%';
        }

        function showFiles() {
            var files = input.files;
            if (thumbUrl) { URL.revokeObjectURL(thumbUrl); thumbUrl = null; }
            if (!files || !files.length) {
                main.textContent = 'Upload';
                sub.textContent = input.multiple
                    ? (touch ? ' · tap to choose files' : ' · or drop files')
                    : (touch ? ' · tap to choose a file' : ' · or drop a file');
                pill.classList.remove('has-thumb');
                pill.removeAttribute('title');
                sizeText = '';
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
            sizeText = fileSize(totalSize(files));
            main.textContent = 'Ready';
            sub.textContent = ' · ' + (files.length > 1 ? files.length + ' files' : shortName(first.name, touch ? 18 : 26))
                + (sizeText ? ' · ' + sizeText : '');
            pill.title = Array.prototype.map.call(files, function (f) { return f.name; }).join(', ');
            live.textContent = 'Ready to upload ' + pill.title + (sizeText ? ', ' + sizeText : '');
            setState(pill, 'ready');
            // replay the rise each time a file is picked
            pill.classList.remove('up-dropped');
            void pill.offsetWidth;
            pill.classList.add('up-dropped');
        }

        input.addEventListener('change', showFiles);
        input.addEventListener('dragenter', function () {
            depth += 1;
            pill.classList.add('is-over');
            main.setAttribute('data-was', main.textContent);
            sub.setAttribute('data-was', sub.textContent);
            main.textContent = 'Release to upload';
            sub.textContent = '';
        });
        input.addEventListener('dragleave', function () {
            depth = Math.max(0, depth - 1);
            if (!depth) {
                pill.classList.remove('is-over');
                if (main.hasAttribute('data-was')) { main.textContent = main.getAttribute('data-was'); sub.textContent = sub.getAttribute('data-was'); }
            }
        });
        input.addEventListener('drop', function () {
            depth = 0;
            pill.classList.remove('is-over');
            main.removeAttribute('data-was');
            sub.removeAttribute('data-was');
            // the browser puts the dropped file into the input and fires "change"
        });
        clear.addEventListener('click', function () {
            input.value = '';
            showFiles();
            input.dispatchEvent(new Event('change', { bubbles: true }));
        });

        function stopCreep() { if (creep) { clearInterval(creep); creep = null; } }

        // ---- uploading (events from safe-submit.js) ----
        var form = input.form;
        if (form) {
            form.addEventListener('safe-submit:start', function () {
                if (!input.files || !input.files.length) { return; }
                level = 0;
                body.style.height = '0%';
                label('Uploading… 0%');
                setState(pill, 'uploading');
                // until real progress arrives, the liquid creeps up slowly (never past 80%)
                var gotReal = false;
                pill._gotReal = function () { gotReal = true; };
                stopCreep();
                creep = setInterval(function () {
                    if (gotReal) { stopCreep(); return; }
                    var next = level + Math.max(0.6, (80 - level) * 0.06);
                    if (next < 80) { setLevel(next); label('Uploading…'); }
                }, 120);
            });
            form.addEventListener('safe-submit:progress', function (event) {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                var detail = event.detail || {};
                if (!detail.total) { return; }
                if (pill._gotReal) { pill._gotReal(); }
                stopCreep();
                var value = Math.max(0, Math.min(100, Math.round(detail.loaded / detail.total * 100)));
                setLevel(value);
                label('Uploading… ' + value + '%');
            });
            form.addEventListener('safe-submit:done', function (event) {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                stopCreep();
                var finish = finishUpload();
                if (event.detail && event.detail.waitFor) { event.detail.waitFor.push(finish); }
            });
            form.addEventListener('safe-submit:failed', function () {
                if (pill.getAttribute('data-state') !== 'uploading') { return; }
                stopCreep();
                level = 0;
                body.style.height = '0%';
                setState(pill, 'ready');
                pill.classList.remove('up-shake');
                void pill.offsetWidth;
                pill.classList.add('up-shake');
            });
        }

        function finishUpload() {
            // 1) the liquid fills to the top  2) it turns green with a drawn check and the size
            setLevel(100);
            label('Uploading… 100%');
            return wait(260).then(function () {
                label('<span class="up-done-ico">' + ICON_CHECK + '</span>Uploaded' + (sizeText ? ' · ' + sizeText : ''));
                setState(pill, 'done');
                live.textContent = 'Uploaded';
                return wait(520);
            });
        }

        // Back button: show the chosen file again, ready to save.
        window.addEventListener('pageshow', function () {
            if (['uploading', 'done'].indexOf(pill.getAttribute('data-state')) !== -1) {
                stopCreep();
                level = 0;
                body.style.height = '0%';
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
