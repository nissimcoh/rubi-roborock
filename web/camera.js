"use strict";

(() => {
  const dialog = $("cameraDialog"), video = $("cameraVideo"), live = $("liveView");
  const arm = $("armDrive"), form = $("cameraForm"), status = $("cameraStatus");
  const joy = $("joystick"), knob = $("knob"), listenBtn = $("btnListen"), talkBtn = $("btnTalk");
  let session = null;

  function send(s, message) {
    if (session === s && s.socket.readyState === WebSocket.OPEN) s.socket.send(JSON.stringify(message));
  }

  // ---------------------------------------------------------------- driving (joystick)
  function release() {
    const s = session;
    resetKnob();
    if (!s?.stick) return;
    s.stick = null;
    send(s, { type: "stop" });
  }
  function resetKnob() {
    joy.classList.remove("active");
    knob.style.transform = "";
  }

  // ---------------------------------------------------------------- audio
  function setVoice(s, on) {
    if (s.voiceWanted === on) return;
    s.voiceWanted = on;
    send(s, { type: "voice", on });
  }
  function syncVoice(s) {
    setVoice(s, s.listening || s.talking);
  }

  function finish(message = "") {
    const s = session;
    if (s) {
      release();
      send(s, { type: "close" });
      session = null;
      clearInterval(s.timer);
      s.socket.close();
      s.peer?.close();
      s.mic?.getTracks().forEach(t => t.stop());
    }
    video.srcObject = null;
    video.muted = true;
    live.hidden = true;
    joy.hidden = true;
    arm.disabled = true;
    arm.setAttribute("aria-pressed", "false");
    listenBtn.setAttribute("aria-pressed", "false");
    talkBtn.classList.remove("talking");
    setImmersive(false);
    form.hidden = false;
    $("cameraPin").value = "";
    status.textContent = message;
  }

  function fresh(s) {
    return s.playing && s.peer?.connectionState === "connected" &&
      performance.now() - s.lastFrame < 1500 && !document.hidden && dialog.open;
  }

  function tick(s) {
    if (session !== s) return;
    const now = performance.now();
    if (now > s.deadline && !s.playing) return finish("לא התקבלה תמונה מהרובוט. אפשר לנסות שוב.");
    if (now - s.lastPong > 20000) return finish("הקשר למצלמה נותק.");
    if (now - s.lastPing > 5000) {
      s.lastPing = now;
      send(s, { type: "ping" });
    }
    if (s.offered && !s.polling && s.peer.connectionState !== "connected" && now >= s.nextPoll) {
      s.polling = true;
      send(s, { type: "poll" });
    }
    if (!video.requestVideoFrameCallback && video.readyState >= 3 && video.currentTime !== s.videoTime) {
      s.videoTime = video.currentTime;
      s.lastFrame = now;
      s.playing = true;
    }
    const isLive = fresh(s);
    arm.disabled = !isLive || s.arming;
    if (!isLive) {
      release();
      if (s.playing && now - s.lastFrame > 7000) return finish("השידור נעצר. אפשר להתחבר מחדש.");
    }
    if (s.stick && !s.movePending && now >= s.nextMove) {
      s.movePending = true;
      s.nextMove = now + 200;
      send(s, { type: "move", v: s.stick.v, w: s.stick.w });
    }
  }

  function showLive(s) {
    if (session !== s) return;
    status.textContent = "";
    form.hidden = true;
    live.hidden = false;
    if (matchMedia("(orientation: landscape)").matches) setImmersive(true);
  }

  async function signal(s, msg) {
    if (session !== s) return;
    switch (msg.type) {
      case "ready": {
        const peer = s.peer = new RTCPeerConnection({ iceServers: msg.iceServers });
        const pending = [];
        peer.onicecandidate = ({ candidate }) => {
          if (!candidate || session !== s) return;
          const ice = { type: "ice", ...candidate.toJSON() };
          if (s.offered) send(s, ice);
          else pending.push(ice);
        };
        peer.onconnectionstatechange = () => {
          if (session !== s) return;
          if (["failed", "disconnected"].includes(peer.connectionState)) finish("הקשר למצלמה נותק.");
        };
        s.stream = new MediaStream();
        peer.ontrack = ({ track }) => {
          if (session !== s) return;
          s.stream.addTrack(track);
          if (track.kind !== "video") return;
          video.srcObject = s.stream;
          video.play().catch(() => { if (session === s) finish("לא הצלחנו להפעיל את הווידאו."); });
          const frame = () => {
            if (session !== s) return;
            if (!s.playing) showLive(s);
            s.playing = true;
            s.lastFrame = performance.now();
            video.requestVideoFrameCallback(frame);
          };
          if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(frame);
          else video.addEventListener("playing", () => showLive(s), { once: true });
        };
        peer.addTransceiver("video", { direction: "recvonly" });
        // Audio both ways: the robot's microphone to us, and our microphone to its speaker.
        s.audio = peer.addTransceiver("audio", { direction: "sendrecv" });
        const offer = await peer.createOffer();
        await peer.setLocalDescription(offer);
        send(s, { type: "offer", sdp: offer.sdp });
        s.offered = true;
        for (const ice of pending) send(s, ice);
        break;
      }
      case "answer":
        await s.peer.setRemoteDescription({ type: "answer", sdp: msg.sdp });
        break;
      case "candidates":
        for (const item of msg.items) {
          const key = JSON.stringify(item);
          if (s.seen.has(key)) continue;
          await s.peer.addIceCandidate(item);
          s.seen.add(key);
        }
        s.polling = false;
        s.nextPoll = performance.now() + 600;
        break;
      case "armed":
        s.arming = false;
        s.armed = true;
        arm.setAttribute("aria-pressed", "true");
        joy.hidden = false;
        $("liveBadge").textContent = "נהיגה ידנית";
        break;
      case "voice":
        s.voiceOn = msg.on;
        break;
      case "moved": s.movePending = false; break;
      case "pong": s.lastPong = performance.now(); break;
      case "error": finish(msg.message); break;
    }
  }

  // ---------------------------------------------------------------- full screen
  function setImmersive(on) {
    dialog.classList.toggle("immersive", on);
    $("liveFull").textContent = on ? "⤡" : "⤢";
    $("liveFull").setAttribute("aria-label", on ? "יציאה ממסך מלא" : "מסך מלא");
    if (on && dialog.requestFullscreen && !document.fullscreenElement) dialog.requestFullscreen().catch(() => {});
    if (!on && document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
  $("liveFull").onclick = () => setImmersive(!dialog.classList.contains("immersive"));
  matchMedia("(orientation: landscape)").addEventListener("change", e => {
    if (session?.playing && !live.hidden) setImmersive(e.matches);
  });

  $("openCamera").onclick = () => {
    dialog.showModal();
    if (state?.demo || !window.isSecureContext || !window.RTCPeerConnection) {
      form.hidden = true;
      status.textContent = state?.demo ? "מצלמה זמינה בחיבור לרובוט הביתי." : "לצפייה פתחו את Rubi בכתובת HTTPS.";
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    const pin = $("cameraPin").value.trim();
    if (!/^[0-9]{1,32}$/.test(pin)) return $("cameraPin").focus();
    connect({ pin });
  };

  function connect(credential) {
    if (session) return;
    const socket = new WebSocket(new URL("/api/camera", location.href).href.replace(/^http/, "ws"));
    const now = performance.now();
    const s = session = { socket, seen: new Set(), deadline: now + 50000, nextMove: 0,
      nextPoll: 0, lastPing: now, lastPong: now, lastFrame: 0 };
    form.hidden = true;
    status.textContent = "מתחבר למצלמה…";
    $("liveBadge").textContent = "שידור חי";
    socket.onopen = () => {
      if (session !== s) return;
      send(s, { type: "start", ...credential });
      $("cameraPin").value = "";
      credential = null;
    };
    let chain = Promise.resolve();
    socket.onmessage = event => {
      chain = chain.then(() => signal(s, JSON.parse(event.data))).catch(() => {
        if (session === s) finish("לא הצלחנו לפתוח את השידור באייפון.");
      });
    };
    socket.onclose = () => { if (session === s) finish("הקשר למצלמה נסגר."); };
    s.timer = setInterval(() => tick(s), 100);
  }

  // ---- 3x3 pattern lock, drawn like in the Roborock app (dots numbered row by row from the top-left)
  const lock = $("patternSvg"), line = $("patternLine"), tail = $("patternTail");
  const DOT = i => ({ x: 50 + (i % 3) * 100, y: 50 + Math.floor(i / 3) * 100 });
  let trace = null;
  lock.insertAdjacentHTML("beforeend", [...Array(9).keys()].map(i => `<circle class="pdot" data-i="${i}" cx="${DOT(i).x}" cy="${DOT(i).y}" r="14"/>`).join(""));
  function padPoint(e) {
    const r = lock.getBoundingClientRect();
    return { x: (e.clientX - r.left) * 300 / r.width, y: (e.clientY - r.top) * 300 / r.height };
  }
  function addDot(i) {
    const last = trace.at(-1);
    if (last !== undefined) {  // passing over a dot in the middle counts, as on any pattern lock
      const a = DOT(last), b = DOT(i), mid = [0, 1, 2, 3, 4, 5, 6, 7, 8].find(k =>
        DOT(k).x === (a.x + b.x) / 2 && DOT(k).y === (a.y + b.y) / 2);
      if (mid !== undefined && !trace.includes(mid)) trace.push(mid);
    }
    trace.push(i);
    line.setAttribute("points", trace.map(k => `${DOT(k).x},${DOT(k).y}`).join(" "));
    lock.querySelectorAll(".pdot").forEach(c => c.classList.toggle("on", trace.includes(Number(c.dataset.i))));
  }
  function hitDot(p) {
    for (let i = 0; i < 9; i++) {
      const d = DOT(i);
      if ((p.x - d.x) ** 2 + (p.y - d.y) ** 2 < 36 ** 2 && !trace.includes(i)) return i;
    }
  }
  function resetPad() {
    trace = null;
    line.setAttribute("points", "");
    tail.setAttribute("x1", 0); tail.setAttribute("x2", 0); tail.setAttribute("y1", 0); tail.setAttribute("y2", 0);
    lock.querySelectorAll(".pdot").forEach(c => c.classList.remove("on"));
  }
  lock.onpointerdown = e => {
    if (session) return;
    e.preventDefault();
    lock.setPointerCapture(e.pointerId);
    trace = [];
    const i = hitDot(padPoint(e));
    if (i !== undefined) addDot(i);
  };
  lock.onpointermove = e => {
    if (!trace) return;
    const p = padPoint(e), i = hitDot(p);
    if (i !== undefined) addDot(i);
    const last = trace.at(-1);
    if (last !== undefined) {
      tail.setAttribute("x1", DOT(last).x); tail.setAttribute("y1", DOT(last).y);
      tail.setAttribute("x2", p.x); tail.setAttribute("y2", p.y);
    }
  };
  lock.onpointerup = lock.onpointercancel = () => {
    if (!trace) return;
    const drawn = trace;
    resetPad();
    if (drawn.length >= 4) connect({ pattern: drawn });
    else if (drawn.length) status.textContent = "התבנית צריכה לעבור דרך לפחות 4 נקודות.";
  };
  $("usePin").onclick = () => {
    const pinMode = $("pinFields").hidden;
    $("pinFields").hidden = !pinMode;
    $("patternBox").hidden = pinMode;
    $("usePin").textContent = pinMode ? "יש לי תבנית" : "יש לי קוד מספרי";
    if (pinMode) $("cameraPin").focus();
  };

  // ---------------------------------------------------------------- listen / talk
  listenBtn.onclick = () => {
    const s = session;
    if (!s?.playing) return;
    s.listening = !s.listening;
    listenBtn.setAttribute("aria-pressed", String(s.listening));
    video.muted = !s.listening;
    if (s.listening) video.play().catch(() => {});
    syncVoice(s);
  };

  async function startTalk(e) {
    const s = session;
    if (!s?.playing || s.talking) return;
    e?.preventDefault();
    try {
      if (!s.mic) {
        s.mic = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        await s.audio.sender.replaceTrack(s.mic.getAudioTracks()[0]);
      }
    } catch {
      $("liveBadge").textContent = "צריך לאשר גישה למיקרופון";
      return;
    }
    if (session !== s) return;
    s.mic.getAudioTracks().forEach(t => { t.enabled = true; });
    s.talking = true;
    talkBtn.classList.add("talking");
    talkBtn.querySelector("span").textContent = "מדבר…";
    syncVoice(s);
  }
  function stopTalk() {
    const s = session;
    talkBtn.classList.remove("talking");
    talkBtn.querySelector("span").textContent = "החזיקו לדבר";
    if (!s?.talking) return;
    s.talking = false;
    s.mic?.getAudioTracks().forEach(t => { t.enabled = false; });
    syncVoice(s);
  }
  talkBtn.onpointerdown = e => { talkBtn.setPointerCapture(e.pointerId); startTalk(e); };
  talkBtn.onpointerup = talkBtn.onpointercancel = talkBtn.onlostpointercapture = stopTalk;
  talkBtn.oncontextmenu = e => e.preventDefault();
  talkBtn.onkeydown = e => { if ([" ", "Enter"].includes(e.key) && !e.repeat) startTalk(e); };
  talkBtn.onkeyup = stopTalk;

  // ---------------------------------------------------------------- driving
  arm.onclick = () => {
    const s = session;
    if (!s || !fresh(s) || s.arming) return;
    if (s.armed) {  // second tap hides the joystick
      joy.hidden = !joy.hidden;
      arm.setAttribute("aria-pressed", String(!joy.hidden));
      return release();
    }
    s.arming = arm.disabled = true;
    $("liveBadge").textContent = "מפעיל נהיגה…";
    send(s, { type: "arm" });
  };

  function steer(e) {
    const s = session;
    if (!s?.armed || !fresh(s)) return release();
    const r = joy.getBoundingClientRect(), radius = r.width / 2;
    let dx = e.clientX - (r.left + radius), dy = e.clientY - (r.top + radius);
    const dist = Math.hypot(dx, dy), max = radius - 20;
    if (dist > max) { dx *= max / dist; dy *= max / dist; }
    knob.style.transform = `translate(${dx}px, ${dy}px)`;
    const x = dx / max, y = -dy / max;               // screen axes, -1..1
    const dead = v => (Math.abs(v) < 0.15 ? 0 : v);
    // Up = forward, right = turn right (negative omega). Ease in for fine control near the centre.
    const v = dead(y), w = dead(-x);
    s.stick = { v: +(Math.sign(v) * v * v).toFixed(3), w: +(Math.sign(w) * w * w).toFixed(3) };
    if (!s.stick.v && !s.stick.w) s.stick = null;
  }
  joy.onpointerdown = e => {
    if (!e.isPrimary) return;
    e.preventDefault();
    joy.setPointerCapture(e.pointerId);
    joy.classList.add("active");
    steer(e);
  };
  joy.onpointermove = e => { if (joy.classList.contains("active")) steer(e); };
  joy.onpointerup = joy.onpointercancel = joy.onlostpointercapture = release;

  // Arrow keys on a computer
  const keys = new Set();
  function keySteer() {
    const s = session;
    if (!s?.armed || joy.hidden) return;
    const v = (keys.has("ArrowUp") ? 1 : 0) - (keys.has("ArrowDown") ? 1 : 0);
    const w = (keys.has("ArrowLeft") ? 1 : 0) - (keys.has("ArrowRight") ? 1 : 0);
    s.stick = v || w ? { v: v * 0.6, w: w * 0.6 } : null;
    if (!s.stick) send(s, { type: "stop" });
  }
  dialog.addEventListener("keydown", e => {
    if (!e.key.startsWith("Arrow") || e.repeat) return;
    e.preventDefault(); keys.add(e.key); keySteer();
  });
  dialog.addEventListener("keyup", e => { if (keys.delete(e.key)) keySteer(); });

  function close() { if (dialog.open) { finish(); dialog.close(); } }
  $("closeCamera").onclick = close;
  $("liveClose").onclick = close;
  dialog.onclose = () => finish();
  window.addEventListener("pagehide", close);
  window.addEventListener("hashchange", close);
  window.addEventListener("blur", () => { release(); stopTalk(); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) close(); });
})();
