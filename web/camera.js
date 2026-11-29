"use strict";

(() => {
  const dialog = $("cameraDialog"), video = $("cameraVideo"), pad = $("drivePad");
  const arm = $("armDrive"), form = $("cameraForm"), status = $("cameraStatus");
  let session = null;

  function send(s, message) {
    if (session === s && s.socket.readyState === WebSocket.OPEN) s.socket.send(JSON.stringify(message));
  }

  function release() {
    const s = session;
    if (!s?.held) return;
    s.held = null;
    send(s, { type: "stop" });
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
    }
    video.srcObject = null;
    video.hidden = arm.hidden = pad.hidden = true;
    arm.disabled = pad.disabled = true;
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
      if (!s.playing) status.textContent = "שידור חי";
      s.videoTime = video.currentTime;
      s.lastFrame = now;
      s.playing = true;
    }
    const live = fresh(s);
    if (live && !s.armed && !s.arming) arm.hidden = arm.disabled = false;
    if (!live) {
      arm.disabled = pad.disabled = true;
      release();
      if (s.playing && now - s.lastFrame > 7000) return finish("השידור נעצר. אפשר להתחבר מחדש.");
    } else if (s.armed) pad.disabled = false;
    if (s.held && !s.movePending && now >= s.nextMove) {
      s.movePending = true;
      s.nextMove = now + 220;
      send(s, { type: "move", direction: s.held });
    }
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
        peer.ontrack = ({ track }) => {
          if (track.kind !== "video" || session !== s) return;
          video.srcObject = new MediaStream([track]);
          video.hidden = false;
          video.play().catch(() => { if (session === s) finish("לא הצלחנו להפעיל את הווידאו."); });
          const frame = () => {
            if (session !== s) return;
            if (!s.playing) status.textContent = "שידור חי";
            s.playing = true;
            s.lastFrame = performance.now();
            video.requestVideoFrameCallback(frame);
          };
          if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(frame);
        };
        peer.addTransceiver("video", { direction: "recvonly" });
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
        arm.hidden = true;
        pad.hidden = false;
        pad.disabled = !fresh(s);
        status.textContent = "נהיגה ידנית";
        break;
      case "moved": s.movePending = false; break;
      case "pong": s.lastPong = performance.now(); break;
      case "error": finish(msg.message); break;
    }
  }

  $("openCamera").onclick = () => {
    dialog.showModal();
    if (state?.demo || !window.isSecureContext || !window.RTCPeerConnection) {
      form.hidden = true;
      status.textContent = state?.demo ? "מצלמה זמינה בחיבור לרובוט הביתי." : "לצפייה פתחו את Rubi בכתובת HTTPS.";
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (session) return;
    const socket = new WebSocket(new URL("/api/camera", location.href).href.replace(/^http/, "ws"));
    const now = performance.now();
    const s = session = { socket, seen: new Set(), deadline: now + 50000, nextMove: 0,
      nextPoll: 0, lastPing: now, lastPong: now, lastFrame: 0 };
    form.hidden = true;
    status.textContent = "מתחבר למצלמה…";
    socket.onopen = () => {
      if (session !== s) return;
      send(s, { type: "start", pin: $("cameraPin").value });
      $("cameraPin").value = "";
    };
    let chain = Promise.resolve();
    socket.onmessage = event => {
      chain = chain.then(() => signal(s, JSON.parse(event.data))).catch(() => {
        if (session === s) finish("לא הצלחנו לפתוח את השידור באייפון.");
      });
    };
    socket.onclose = () => { if (session === s) finish("הקשר למצלמה נסגר."); };
    s.timer = setInterval(() => tick(s), 100);
  };

  arm.onclick = () => {
    const s = session;
    if (!s || !fresh(s) || s.arming || s.armed) return;
    s.arming = arm.disabled = true;
    status.textContent = "מפעיל נהיגה ידנית…";
    send(s, { type: "arm" });
  };
  function hold(button) {
    const s = session;
    if (!s?.armed || !fresh(s) || s.held) return;
    s.held = button.dataset.drive;
    tick(s);
  }
  for (const button of pad.querySelectorAll("button")) {
    button.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      e.preventDefault();
      button.setPointerCapture(e.pointerId);
      hold(button);
    };
    button.onpointerup = button.onpointercancel = button.onlostpointercapture = release;
    button.onkeydown = e => {
      if ([" ", "Enter"].includes(e.key)) { e.preventDefault(); if (!e.repeat) hold(button); }
    };
    button.onkeyup = button.onblur = release;
    button.oncontextmenu = e => e.preventDefault();
  }
  function close() { if (dialog.open) { finish(); dialog.close(); } }
  $("closeCamera").onclick = close;
  dialog.onclose = () => finish();
  window.addEventListener("pagehide", close);
  window.addEventListener("hashchange", close);
  window.addEventListener("blur", release);
  document.addEventListener("visibilitychange", () => { if (document.hidden) close(); });
})();
