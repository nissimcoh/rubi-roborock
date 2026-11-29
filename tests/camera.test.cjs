const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

test("drive requires live frames, releases on pointer-up and closes on background", async () => {
  const nodes = new Map(), messages = [], listeners = new Map();
  let socket, peer, clock = 10, tick, frame;
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, {});
    return nodes.get(id);
  }
  const button = { dataset: { drive: "forward" }, setPointerCapture() {} };
  node("drivePad").querySelectorAll = () => [button];
  node("cameraDialog").showModal = () => { node("cameraDialog").open = true; };
  node("cameraDialog").close = () => { node("cameraDialog").open = false; };
  node("cameraVideo").requestVideoFrameCallback = callback => { frame = callback; };
  node("cameraVideo").play = async () => {};
  class Socket {
    static OPEN = 1;
    readyState = 1;
    constructor() { socket = this; }
    send(text) { messages.push(JSON.parse(text)); }
    close() { this.readyState = 3; }
  }
  class Peer {
    constructor() { peer = this; }
    addTransceiver() {}
    async createOffer() { return { type: "offer", sdp: "test offer" }; }
    async setLocalDescription() {}
    async setRemoteDescription() {}
    close() { this.closed = true; }
  }
  const events = { addEventListener(key, fn) { listeners.set(key, fn); } };
  const document = { ...events, hidden: false };
  const context = { $: node, state: {}, location: new URL("https://house.test/"), URL, WebSocket: Socket,
    window: { ...events, isSecureContext: true, RTCPeerConnection: Peer }, document,
    RTCPeerConnection: Peer, MediaStream: class {}, performance: { now: () => clock },
    setInterval: fn => { tick = fn; }, clearInterval() {} };
  const click = { preventDefault() {}, isPrimary: true, button: 0, pointerId: 1 };
  vm.runInNewContext(readFileSync(path.join(__dirname, "../web/camera.js"), "utf8"), context);
  node("openCamera").onclick();
  node("cameraPin").value = "1234";
  node("cameraForm").onsubmit(click);
  socket.onopen();
  assert.equal(node("cameraPin").value, "");
  async function signal(msg) {
    socket.onmessage({ data: JSON.stringify(msg) });
    await new Promise(resolve => setImmediate(resolve));
  }
  await signal({ type: "ready", iceServers: [] });
  await signal({ type: "answer", sdp: "test answer" });
  button.onpointerdown(click);
  node("armDrive").onclick();
  assert.deepEqual(messages.map(m => m.type), ["start", "offer"]);
  peer.connectionState = "connected";
  peer.ontrack({ track: { kind: "video" } });
  frame();
  tick();
  node("armDrive").onclick();
  assert.equal(messages.at(-1).type, "arm");
  await signal({ type: "armed" });
  button.onpointerdown(click);
  assert.equal(messages.at(-1).direction, "forward");
  clock += 250;
  tick();
  assert.equal(messages.filter(m => m.type === "move").length, 1);
  button.onpointerup();
  assert.equal(messages.at(-1).type, "stop");
  await signal({ type: "moved" });
  button.onpointerdown(click);
  clock += 1600;
  tick();
  assert.equal(messages.at(-1).type, "stop");
  assert.equal(node("drivePad").disabled, true);
  document.hidden = true;
  listeners.get("visibilitychange")();
  assert.equal(messages.at(-1).type, "close");
  assert.equal(peer.closed, true);
  assert.equal(node("cameraDialog").open, false);
});
