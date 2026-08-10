function initWaterOverlay() {
    const canvas = document.createElement('canvas');
    canvas.id = 'water-ripple-overlay';
    Object.assign(canvas.style, {
        position: 'absolute',
        top: '0',
        left: '0',
        width: '100%',
        height: '100%',
        pointerEvents: 'none',
        zIndex: '0' 
    });

    // Insert into video container behind the blur overlay
    const bgContainer = document.querySelector('.video-bg-container');
    if (bgContainer) {
        const overlay = bgContainer.querySelector('.video-bg-overlay');
        if (overlay) {
            bgContainer.insertBefore(canvas, overlay);
        } else {
            bgContainer.appendChild(canvas);
        }
        
        // Force hide the raw CSS videos so only WebGL shows, but keep container visible for the blur overlay
        const style = document.createElement('style');
        style.innerHTML = '.video-bg-container video { opacity: 0 !important; }';
        document.head.appendChild(style);
    } else {
        document.body.appendChild(canvas);
    }

    const gl = canvas.getContext('webgl', { alpha: false, antialias: false });
    if (!gl) return;

    function compileShader(type, source) {
        const s = gl.createShader(type);
        gl.shaderSource(s, source);
        gl.compileShader(s);
        if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
            console.error(gl.getShaderInfoLog(s));
            gl.deleteShader(s);
            return null;
        }
        return s;
    }

    // --- Vertex Shader (identical to hero) ---
    const vs = compileShader(gl.VERTEX_SHADER, `
        attribute vec2 position;
        varying vec2 vUv;
        void main() { 
            vUv = position * 0.5 + 0.5;
            vUv.y = 1.0 - vUv.y;
            gl_Position = vec4(position, 0.0, 1.0); 
        }
    `);

    // --- Fragment Shader (exact copy from hero section in script.js) ---
    const MAX_RIPPLES = 15;

    const fs = compileShader(gl.FRAGMENT_SHADER, `
        precision highp float;
        uniform sampler2D uTexture;
        uniform float uTime;
        uniform float uAspect;
        uniform vec3 uRipples[${MAX_RIPPLES}]; // xy = UV position, z = spawn time
        varying vec2 vUv;

        void main() {
            vec2 uv = vUv;
            vec2 offset = vec2(0.0);
            
            for (int i = 0; i < ${MAX_RIPPLES}; i++) {
                vec3 rip = uRipples[i];
                float age = uTime - rip.z;
                
                if (age > 0.0 && age < 4.0) {
                    vec2 dir = uv - rip.xy;
                    dir.x *= uAspect;
                    float dist = length(dir);
                    
                    float radius = age * 0.15;
                    float diff = dist - radius;
                    
                    float envelope = exp(-diff * diff * 200.0);
                    float decay = max(0.0, 1.0 - age / 4.0);
                    float wave = sin(diff * 40.0 - age * 5.0);
                    
                    offset += normalize(dir) * wave * envelope * decay * 0.02;
                }
            }
            
            vec2 finalUv = uv + offset;
            
            float ca = length(offset) * 0.8;
            float r = texture2D(uTexture, finalUv + vec2(ca, 0.0)).r;
            float g = texture2D(uTexture, finalUv).g;
            float b = texture2D(uTexture, finalUv - vec2(ca, 0.0)).b;
            
            gl_FragColor = vec4(r, g, b, 1.0);
        }
    `);

    const program = gl.createProgram();
    gl.attachShader(program, vs);
    gl.attachShader(program, fs);
    gl.linkProgram(program);
    gl.useProgram(program);

    const posBuffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([
        -1, -1,  1, -1,  -1, 1,
        -1,  1,  1, -1,   1, 1
    ]), gl.STATIC_DRAW);

    const posLoc = gl.getAttribLocation(program, "position");
    gl.enableVertexAttribArray(posLoc);
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);

    const textureLoc = gl.getUniformLocation(program, "uTexture");
    const timeLoc = gl.getUniformLocation(program, "uTime");
    const aspectLoc = gl.getUniformLocation(program, "uAspect");
    const ripplesLocs = [];
    for (let i = 0; i < MAX_RIPPLES; i++) {
        ripplesLocs.push(gl.getUniformLocation(program, `uRipples[${i}]`));
    }

    // Texture Setup
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

    // --- Ripple state (identical structure to hero) ---
    // Each ripple: [uvX, uvY, spawnTime]  — exactly like THREE.Vector3 in script.js
    const ripples = [];
    for (let i = 0; i < MAX_RIPPLES; i++) {
        ripples.push([-1, -1, -9999]); // offscreen, ancient time
    }
    let currentRipple = 0;

    // Global clock — mirrors THREE.Clock from the hero
    const clockStart = performance.now() / 1000.0;
    function getElapsedTime() {
        return (performance.now() / 1000.0) - clockStart;
    }

    // --- Ripple spawning (exact hero behavior) ---
    function addRipple(clientX, clientY) {
        const uvX = clientX / window.innerWidth;
        const uvY = 1.0 - (clientY / window.innerHeight); // Invert Y for WebGL UVs
        ripples[currentRipple][0] = uvX;
        ripples[currentRipple][1] = uvY;
        ripples[currentRipple][2] = getElapsedTime();
        currentRipple = (currentRipple + 1) % MAX_RIPPLES;
    }

    // Mousemove: 40% chance spawn — identical to hero
    document.addEventListener('mousemove', (e) => {
        if (Math.random() > 0.6) {
            addRipple(e.clientX, e.clientY);
        }
    });

    // Click: burst of 4 — identical to hero
    document.addEventListener('click', (e) => {
        for (let i = 0; i < 4; i++) {
            setTimeout(() => addRipple(e.clientX, e.clientY), i * 150);
        }
    });

    // Touch parity — identical to hero
    document.addEventListener('touchstart', (e) => {
        if (e.touches.length === 0) return;
        const { clientX, clientY } = e.touches[0];
        for (let i = 0; i < 4; i++) {
            setTimeout(() => addRipple(clientX, clientY), i * 150);
        }
    }, { passive: true });

    document.addEventListener('touchmove', (e) => {
        if (e.touches.length === 0) return;
        if (Math.random() > 0.6) {
            addRipple(e.touches[0].clientX, e.touches[0].clientY);
        }
    }, { passive: true });

    function resize() {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.uniform1f(aspectLoc, window.innerWidth / window.innerHeight);
    }
    window.addEventListener('resize', resize);
    resize();

    // --- Smart video tracking ---
    // Cache the active video reference instead of querying the DOM every frame.
    let currentVideo = document.querySelector('.video-bg-container video.active')
                    || document.querySelector('.video-bg-container video');

    // Watch for class changes on videos (when cycleVideo swaps .active)
    const allVideos = document.querySelectorAll('.video-bg-container video');
    allVideos.forEach(vid => {
        // Force all videos to load so they're ready when they become active
        vid.preload = 'auto';
        vid.load();

        // Use MutationObserver to detect when .active is added
        const obs = new MutationObserver(() => {
            if (vid.classList.contains('active')) {
                currentVideo = vid;
                // Force play in case browser paused it
                vid.play().catch(() => {});
            }
        });
        obs.observe(vid, { attributes: true, attributeFilter: ['class'] });
    });

    // Also ensure the initial video is playing
    if (currentVideo) currentVideo.play().catch(() => {});

    function render() {
        requestAnimationFrame(render);

        const elapsed = getElapsedTime();

        // Upload the current video frame as texture
        if (currentVideo && currentVideo.readyState >= 2) {
            gl.bindTexture(gl.TEXTURE_2D, texture);
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, currentVideo);
        }

        gl.clear(gl.COLOR_BUFFER_BIT);
        
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.uniform1i(textureLoc, 0);

        gl.uniform1f(timeLoc, elapsed);

        // Upload ripple uniforms (vec3 each, like the hero)
        for (let i = 0; i < MAX_RIPPLES; i++) {
            gl.uniform3f(ripplesLocs[i], ripples[i][0], ripples[i][1], ripples[i][2]);
        }

        gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    requestAnimationFrame(render);
}

// Auto-init
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initWaterOverlay);
} else {
    initWaterOverlay();
}
