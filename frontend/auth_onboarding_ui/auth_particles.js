document.addEventListener('DOMContentLoaded', () => {
    initParticles();
});

function initParticles() {
    const fContainer = document.getElementById('particles-container') || document.body;
    let canvas = document.getElementById('particles');
    
    // If canvas isn't setup right, make sure it covers the background
    if (canvas) {
        canvas.style.position = 'absolute';
        canvas.style.top = '0';
        canvas.style.left = '0';
        canvas.style.width = '100%';
        canvas.style.height = '100%';
        canvas.style.zIndex = '1';
        canvas.style.pointerEvents = 'none'; // Let clicks pass through to the form, but we'll catch mouse moves on the container
    } else {
        return;
    }

    if (typeof THREE === 'undefined') {
        console.error('Three.js not loaded!');
        return;
    }

    const fScene = new THREE.Scene();
    let fW = fContainer.offsetWidth;
    let fH = fContainer.offsetHeight;
    
    // Orthographic camera for flat 2D feel but with 3D particles
    const fCamera = new THREE.PerspectiveCamera(45, fW / fH, 1, 1000);
    fCamera.position.z = 25;

    const fRenderer = new THREE.WebGLRenderer({ canvas: canvas, alpha: true, antialias: true });
    fRenderer.setSize(fW, fH);
    fRenderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

    // Create a circular gradient texture for the particles
    const sCanvas = document.createElement('canvas');
    sCanvas.width = 64; sCanvas.height = 64;
    const sCtx = sCanvas.getContext('2d');
    
    // Create 4 different particle textures in a 2x2 grid for variety
    // 1: Solid circle
    sCtx.beginPath(); sCtx.arc(16, 16, 12, 0, Math.PI * 2); sCtx.fillStyle = '#ffffff'; sCtx.fill();
    // 2: Ring
    sCtx.beginPath(); sCtx.arc(48, 16, 10, 0, Math.PI * 2); sCtx.strokeStyle = '#ffffff'; sCtx.lineWidth = 4; sCtx.stroke();
    // 3: Soft glow
    const g3 = sCtx.createRadialGradient(16, 48, 0, 16, 48, 14);
    g3.addColorStop(0, 'rgba(255,255,255,1)'); g3.addColorStop(1, 'rgba(255,255,255,0)');
    sCtx.beginPath(); sCtx.arc(16, 48, 14, 0, Math.PI * 2); sCtx.fillStyle = g3; sCtx.fill();
    // 4: Tiny dot
    sCtx.beginPath(); sCtx.arc(48, 48, 4, 0, Math.PI * 2); sCtx.fillStyle = '#ffffff'; sCtx.fill();
    
    const spriteTex = new THREE.CanvasTexture(sCanvas);
    spriteTex.minFilter = THREE.NearestFilter;
    spriteTex.magFilter = THREE.NearestFilter;

    const fCount = 600; // Dense fluid
    const fGeo = new THREE.BufferGeometry();
    const fPositions = new Float32Array(fCount * 3);
    const fBasePositions = new Float32Array(fCount * 3);
    const fOffsets = new Float32Array(fCount);
    const fVelocities = new Float32Array(fCount * 3);
    const fSizes = new Float32Array(fCount);
    const fTypes = new Float32Array(fCount);

    for (let i = 0; i < fCount; i++) {
        // Fluid ball pit spanning the full width
        let xPos = (Math.random() - 0.5) * 44; 
        
        let yDist = Math.pow(Math.random(), 2.0); // heavily clustered at bottom
        let heightLimit = 16 + Math.sin(xPos * 0.2) * 4.0; // slight undulating peak
        let yPos = (yDist * heightLimit) - 14; // Start from floor
        
        let zPos = (Math.random() - 0.5) * 10;
        
        fPositions[i * 3] = xPos;
        fPositions[i * 3 + 1] = yPos;
        fPositions[i * 3 + 2] = zPos;
        
        fBasePositions[i * 3] = xPos;
        fBasePositions[i * 3 + 1] = yPos;
        fBasePositions[i * 3 + 2] = zPos;
        
        fOffsets[i] = Math.random() * Math.PI * 2.0;
        fVelocities[i*3] = 0; fVelocities[i*3+1] = 0; fVelocities[i*3+2] = 0;
        
        let size = Math.random() * 0.5 + 0.2;
        if (Math.random() > 0.95) size *= 5.0; // 5% are large distinct shapes
        fSizes[i] = size;
        
        fTypes[i] = Math.floor(Math.random() * 4.0);
    }

    fGeo.setAttribute('position', new THREE.BufferAttribute(fPositions, 3));
    fGeo.setAttribute('aSize', new THREE.BufferAttribute(fSizes, 1));
    fGeo.setAttribute('aType', new THREE.BufferAttribute(fTypes, 1));

    const fMat = new THREE.ShaderMaterial({
        uniforms: { map: { value: spriteTex } },
        vertexShader: `
            attribute float aSize;
            attribute float aType;
            varying vec2 vUvOffset;
            void main() {
                vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
                
                float t = floor(aType + 0.5);
                vec2 offset = vec2(0.0);
                if (t == 1.0) offset = vec2(0.5, 0.0);
                else if (t == 2.0) offset = vec2(0.0, 0.5);
                else if (t == 3.0) offset = vec2(0.5, 0.5);
                vUvOffset = offset;
                
                gl_PointSize = (aSize * 150.0) * (1.0 / -mvPos.z);
                gl_Position = projectionMatrix * mvPos;
            }
        `,
        fragmentShader: `
            uniform sampler2D map;
            varying vec2 vUvOffset;
            void main() {
                vec2 uv = (gl_PointCoord * 0.5) + vUvOffset;
                vec4 texColor = texture2D(map, uv);
                if (texColor.a < 0.1) discard;
                gl_FragColor = texColor;
            }
        `,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending
    });

    const fPoints = new THREE.Points(fGeo, fMat);
    fScene.add(fPoints);

    let fMouse = new THREE.Vector2(-999, -999);
    let sMouse = new THREE.Vector2(-999, -999);
    let pMouse = new THREE.Vector2(-999, -999);

    // Track mouse over the whole document for the auth page
    document.addEventListener('mousemove', (e) => {
        fMouse.x = (e.clientX / window.innerWidth) * 2 - 1;
        fMouse.y = -(e.clientY / window.innerHeight) * 2 + 1;
    });
    
    document.addEventListener('touchmove', (e) => {
        if (e.touches.length > 0) {
            fMouse.x = (e.touches[0].clientX / window.innerWidth) * 2 - 1;
            fMouse.y = -(e.touches[0].clientY / window.innerHeight) * 2 + 1;
        }
    }, { passive: true });
    
    document.addEventListener('touchend', () => fMouse.set(-999, -999));
    document.addEventListener('mouseleave', () => fMouse.set(-999, -999));

    window.addEventListener('resize', () => {
        fW = window.innerWidth;
        fH = window.innerHeight;
        fCamera.aspect = fW / fH;
        fCamera.updateProjectionMatrix();
        fRenderer.setSize(fW, fH);
    });

    const fClock = new THREE.Clock();

    function animFooter() {
        requestAnimationFrame(animFooter);
        
        sMouse.lerp(fMouse, 0.15);
        let time = fClock.getElapsedTime();
        
        let mwX = sMouse.x * 20.0;
        let mwY = sMouse.y * 12.0;
        let dxMouse = sMouse.x - pMouse.x;
        let dyMouse = sMouse.y - pMouse.y;
        let mouseSpeed = Math.sqrt(dxMouse*dxMouse + dyMouse*dyMouse) * 80.0;
        
        let posAttr = fGeo.attributes.position;
        let posArray = posAttr.array;
        
        for(let i=0; i<fCount; i++) {
            let ix = i*3, iy = ix+1, iz = ix+2;
            let px = posArray[ix];
            let py = posArray[iy];
            let pz = posArray[iz];
            
            let bx = fBasePositions[ix];
            let by = fBasePositions[iy];
            let bz = fBasePositions[iz];
            let offset = fOffsets[i];
            
            // Wave motion continuously applied to target (Ball Pit Fluid Breathing)
            let targetX = bx + Math.cos(by * 0.5 + time * 1.0 + offset) * 0.4;
            let targetY = by + Math.sin(bx * 0.4 + time * 1.5 + offset) * 0.8;
            let targetZ = bz + Math.sin(bx * 0.6 + time * 0.8) * 0.5;
            
            // Interaction: Kick them up violently
            let distToMouse = Math.sqrt((px-mwX)**2 + (py-mwY)**2);
            if(distToMouse < 4.0 && sMouse.x > -990) {
                let force = (4.0 - distToMouse) / 4.0;
                let punch = 0.2 + (mouseSpeed * 0.15);
                fVelocities[ix] += (px - mwX) * force * punch;
                fVelocities[iy] += Math.abs(py - mwY) * force * punch + 0.4; // fly up strongly
                fVelocities[iz] += (pz) * force * 0.1;
            }
            
            // Gravity pulling down slightly when above target
            if (py > targetY) {
                fVelocities[iy] -= 0.03; // falling feel
            }
            
            // Spring force pulling back to the moving fluid wave shape
            fVelocities[ix] += (targetX - px) * 0.03;
            fVelocities[iy] += (targetY - py) * 0.03;
            fVelocities[iz] += (targetZ - pz) * 0.03;
            
            // Friction
            fVelocities[ix] *= 0.88;
            fVelocities[iy] *= 0.88;
            fVelocities[iz] *= 0.88;
            
            posArray[ix] += fVelocities[ix];
            posArray[iy] += fVelocities[iy];
            posArray[iz] += fVelocities[iz];
        }
        
        posAttr.needsUpdate = true;
        pMouse.copy(sMouse);
        
        fRenderer.render(fScene, fCamera);
    }
    animFooter();
}
