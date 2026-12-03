/*
 * Rose Silk background — a slow, flowing satin drawn with WebGL behind every page.
 *
 * Light on purpose (this app is used all day on phones):
 *  - drawn small (about a third of the screen's CSS pixels) and stretched — silk is soft,
 *    so the low resolution doesn't show — and at most ~24 frames a second;
 *  - stops when the tab is hidden; draws one still frame when the device asks for
 *    reduced motion; never drawn when printing (CSS hides it);
 *  - if WebGL is missing the canvas stays empty and the CSS silk gradient behind it shows.
 */
(function () {
    "use strict";
    var canvas = document.getElementById("silk-bg");
    if (!canvas || !canvas.getContext) { return; }

    var gl = null;
    try {
        gl = canvas.getContext("webgl", { alpha: false, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: false, powerPreference: "low-power" })
            || canvas.getContext("experimental-webgl");
    } catch (e) { gl = null; }
    if (!gl) { return; }

    var VERT = "attribute vec2 p;void main(){gl_Position=vec4(p,0.0,1.0);}";
    // Satin folds: a warped sine field gives the long folds; the sheen sits on the fold crests
    // and slowly brightens and dims along them; a little grain keeps it from looking flat.
    var FRAG = [
        "precision mediump float;",
        "uniform vec2 uRes;uniform float uTime;",
        "uniform vec3 uLight;uniform vec3 uDeep;uniform vec3 uSheen;",
        "float grain(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}",
        "void main(){",
        "  vec2 uv=gl_FragCoord.xy/uRes;",
        "  vec2 p=vec2(uv.x*uRes.x/uRes.y,uv.y)*1.15;",
        "  float a=-0.55;p=mat2(cos(a),-sin(a),sin(a),cos(a))*p;",
        "  float t=uTime;",
        "  float w=p.x+0.07*sin(6.0*p.y-t*0.5)+0.04*sin(3.1*p.x+t*0.21);",
        "  float fold=0.5+0.5*sin(4.2*(w+p.y+0.38*cos(2.4*w+3.6*p.y)+0.045*t));",
        "  fold=smoothstep(0.0,1.0,fold);",
        "  float shade=pow(fold,0.9);",
        "  float sheen=pow(fold,7.0)*0.20*(0.55+0.45*sin(1.2*(w-p.y)+t*0.22));",
        "  vec3 col=mix(uDeep,uLight,shade)+uSheen*sheen;",
        "  col+=(grain(gl_FragCoord.xy+floor(t*8.0))-0.5)*0.018;",
        "  gl_FragColor=vec4(col,1.0);",
        "}"
    ].join("\n");

    function compile(type, src) {
        var s = gl.createShader(type);
        gl.shaderSource(s, src);
        gl.compileShader(s);
        return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null;
    }
    var vs = compile(gl.VERTEX_SHADER, VERT);
    var fs = compile(gl.FRAGMENT_SHADER, FRAG);
    if (!vs || !fs) { return; }
    var prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { return; }
    gl.useProgram(prog);

    var buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    var loc = gl.getAttribLocation(prog, "p");
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

    var uRes = gl.getUniformLocation(prog, "uRes");
    var uTime = gl.getUniformLocation(prog, "uTime");
    // Rose silk: pale blush satin with rose folds and a white sheen.
    gl.uniform3f(gl.getUniformLocation(prog, "uLight"), 0.992, 0.925, 0.925);
    gl.uniform3f(gl.getUniformLocation(prog, "uDeep"), 0.870, 0.535, 0.560);
    gl.uniform3f(gl.getUniformLocation(prog, "uSheen"), 1.0, 0.985, 0.98);

    var SCALE = 0.34;           // canvas pixels per CSS pixel
    var MAX_SIDE = 760;         // cap on the canvas size
    var FRAME_MS = 1000 / 24;   // ~24 fps
    var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var start = performance.now() - 40000;  // start mid-flow, not at the pattern's origin
    var last = 0;
    var raf = 0;
    var shown = false;

    function resize() {
        var w = Math.max(1, Math.round(window.innerWidth * SCALE));
        var h = Math.max(1, Math.round(window.innerHeight * SCALE));
        var k = Math.min(1, MAX_SIDE / Math.max(w, h));
        w = Math.max(1, Math.round(w * k));
        h = Math.max(1, Math.round(h * k));
        if (canvas.width !== w || canvas.height !== h) {
            canvas.width = w;
            canvas.height = h;
            gl.viewport(0, 0, w, h);
        }
        gl.uniform2f(uRes, w, h);
    }

    function draw(now) {
        gl.uniform1f(uTime, (now - start) / 1000);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        if (!shown) {
            shown = true;
            canvas.classList.add("is-on");
        }
    }

    function loop(now) {
        raf = requestAnimationFrame(loop);
        if (now - last < FRAME_MS) { return; }
        last = now;
        draw(now);
    }

    function play() {
        if (reduceMotion || raf || document.hidden) { return; }
        raf = requestAnimationFrame(loop);
    }

    function pause() {
        if (raf) { cancelAnimationFrame(raf); raf = 0; }
    }

    resize();
    draw(performance.now());
    play();

    window.addEventListener("resize", function () { resize(); draw(performance.now()); }, { passive: true });
    document.addEventListener("visibilitychange", function () { if (document.hidden) { pause(); } else { play(); } });
    canvas.addEventListener("webglcontextlost", function (e) { e.preventDefault(); pause(); canvas.classList.remove("is-on"); });
})();
