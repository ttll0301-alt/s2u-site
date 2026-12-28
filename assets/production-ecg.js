/* ---- ECG: 인터벌 심박 (강도에 따라 색·높이·속도가 함께 움직임) ---- */
  (function(){
    const cv = document.getElementById('ecg');
    const bpmEl = document.getElementById('bpm');
    const dot = document.getElementById('bpmDot');
    const numEl = document.querySelector('.bpm-n');
    const enEl = document.querySelector('.bpm-en');
    const hero = document.getElementById('top');
    if(!cv || !bpmEl) return;
    const ctx = cv.getContext('2d');

    const CYCLE = 17;            // 인터벌 한 바퀴(초)
    const REST = 58, PEAK = 178; // 심박 범위
    let W = 0, H = 0, buf = [], acc = 0, phase = 0, last = 0, t0 = 0;
    let boost = 0, lastX = null, lastY = null, beatScale = 1, drift = 0, driftV = 0;

    // 심박 존 램프: 파랑 → 초록 → 주황 → 빨강
    const STOPS = [[0,[43,108,176]], [0.34,[53,160,106]], [0.66,[232,163,61]], [1,[255,61,46]]];
    function zone(i){
      i = Math.max(0, Math.min(1, i));
      for(let k = 1; k < STOPS.length; k++){
        if(i <= STOPS[k][0]){
          const [p0, c0] = STOPS[k-1], [p1, c1] = STOPS[k];
          const t = (i - p0) / (p1 - p0);
          return [Math.round(c0[0]+(c1[0]-c0[0])*t),
                  Math.round(c0[1]+(c1[1]-c0[1])*t),
                  Math.round(c0[2]+(c1[2]-c0[2])*t)];
        }
      }
      return STOPS[STOPS.length-1][1];
    }
    const rgb = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

    // 인터벌 곡선: 빠르게 오르고 잠깐 버티다 천천히 내려옴
    function effort(p){
      const ease = x => x < 0.5 ? 4*x*x*x : 1 - Math.pow(-2*x+2, 3)/2;
      if(p < 0.40) return ease(p / 0.40);
      if(p < 0.54) return 1;
      return 1 - ease((p - 0.54) / 0.46);
    }

    function fit(){
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = Math.max(240, Math.round(cv.clientWidth));
      H = Math.max(70, Math.round(cv.clientHeight));
      cv.width = W * dpr; cv.height = H * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if(buf.length !== W) buf = new Array(W).fill(0).map(() => ({v:0, i:0}));
    }
    fit(); window.addEventListener('resize', fit);

    if(hero) hero.addEventListener('pointermove', e => {
      if(lastX !== null){
        const d = Math.hypot(e.clientX - lastX, e.clientY - lastY);
        boost = Math.min(1, boost + d * 0.0016);
      }
      lastX = e.clientX; lastY = e.clientY;
    });

    function wave(p){
      const g = (c, w, a) => a * Math.exp(-Math.pow((p - c) / w, 2));
      return g(0.150, 0.030, 0.115) + g(0.252, 0.0085, -0.130) + g(0.278, 0.0090, 1.000)
           + g(0.308, 0.0130, -0.320) + g(0.500, 0.050, 0.235) + g(0.660, 0.030, 0.045);
    }

    function frame(t){
      requestAnimationFrame(frame);
      if(!t0) t0 = t;
      const dt = Math.min((t - last) / 1000, 0.05); last = t;

      // 강도 = 인터벌 순환 + 사용자 움직임, 합쳐서 0~1
      const cyc = effort(((t - t0) / 1000 % CYCLE) / CYCLE);
      boost *= 0.988;
      const inten = Math.min(1, cyc * 0.82 + boost * 0.55);

      const bpm = REST + inten * (PEAK - REST);
      const speed = 96 + inten * 145;                 // px/sec — 빨라졌다 느려짐
      const ampF = 0.48 + inten * 0.72;               // 높낮이
      const col = zone(inten);

      bpmEl.textContent = Math.round(bpm);
      window._hr = {bpm: bpm, col: col, inten: inten};
      if(numEl) numEl.style.color = rgb(col, 1);
      if(dot){ dot.style.background = rgb(col, 1); dot.style.animationDuration = (60/bpm).toFixed(2)+'s'; }
      if(enEl) enEl.textContent = inten > 0.62 ? 'MOVEMENT — 강도 구간'
                                : inten > 0.3 ? 'BUILDING — 올라가는 중'
                                : 'RECOVERY — 회복 구간';

      driftV += (Math.random()-0.5)*0.0016; driftV *= 0.94; drift += driftV; drift *= 0.985;

      const beat = (60 / bpm) * beatScale;
      acc += speed * dt;
      while(acc >= 1){
        acc -= 1;
        phase += (1 / speed) / beat;
        if(phase >= 1){ phase -= 1; beatScale = 0.94 + Math.random()*0.12; }
        buf.push({v: (wave(phase) + drift + (Math.random()-0.5)*0.006) * ampF, i: inten});
        buf.shift();
      }

      const mid = H * 0.62, amp = H * 0.44;
      ctx.clearRect(0, 0, W, H);

      // 모니터 그리드
      ctx.strokeStyle = 'rgba(244,242,237,0.045)'; ctx.lineWidth = 1;
      ctx.beginPath();
      for(let x = 0; x < W; x += 26){ ctx.moveTo(x+0.5, 0); ctx.lineTo(x+0.5, H); }
      for(let y = mid % 26; y < H; y += 26){ ctx.moveTo(0, y+0.5); ctx.lineTo(W, y+0.5); }
      ctx.stroke();
      ctx.strokeStyle = 'rgba(244,242,237,0.10)';
      ctx.beginPath(); ctx.moveTo(0, mid+0.5); ctx.lineTo(W, mid+0.5); ctx.stroke();

      // 지나간 구간은 그때의 강도 색을 그대로 유지
      const grad = ctx.createLinearGradient(0, 0, W, 0);
      for(let k = 0; k <= 14; k++){
        const p = k / 14, idx = Math.min(W-1, Math.round(p * (W-1)));
        grad.addColorStop(p, rgb(zone(buf[idx].i), Math.min(1, 0.12 + p * 1.05)));
      }
      ctx.strokeStyle = grad; ctx.lineWidth = 1.6 + inten * 1.1;
      ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      ctx.shadowColor = rgb(col, 0.55); ctx.shadowBlur = 6 + inten * 10;
      ctx.beginPath();
      for(let x = 0; x < W; x++){
        const y = mid - buf[x].v * amp;
        x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.stroke();

      const hy = mid - buf[W-1].v * amp;
      ctx.shadowBlur = 14 + inten * 14;
      ctx.fillStyle = rgb(col, 1);
      ctx.beginPath(); ctx.arc(W-1.5, hy, 2.6 + inten * 1.8, 0, Math.PI*2); ctx.fill();
      ctx.shadowBlur = 0;
    }
    requestAnimationFrame(t => { last = t; frame(t); });
  })();
