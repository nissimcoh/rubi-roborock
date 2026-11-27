const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const FloorPlan = vm.runInNewContext(fs.readFileSync(require.resolve("../web/floorplan.js"), "utf8") + "\nFloorPlan");

test("selection matches exact segment colors at display scale, excluding walls and shared colors", () => {
  const data = Uint8ClampedArray.from([
    200, 10, 30, 255, 93, 109, 126, 255, 100, 200, 66, 255, 200, 10, 30, 0,
  ]);
  const ctx = {
    drawImage() {}, getImageData: () => ({ data }), createImageData: () => ({ data: new Uint8ClampedArray(data.length) }),
    putImageData(frame) { this.display = [...frame.data]; },
  };
  const canvas = { getContext: () => ctx, getBoundingClientRect: () => ({ left: 12, top: 8, width: 400, height: 100 }) };
  const plan = new FloorPlan(canvas, { naturalWidth: 4, naturalHeight: 1 }, [
    { id: 20, x: 2, y: 0.5, color: [200, 10, 30] }, { id: 21, color: [100, 200, 66] }, { id: 22, color: [100, 200, 66] },
  ]);
  assert.equal(plan.anchors.get(20).x, 0.5);
  plan.draw(new Set());
  const base = ctx.display;
  for (const [x, id] of [[35, 20], [130, undefined], [260, undefined], [360, undefined], [412, undefined]]) {
    assert.equal(plan.hit({ clientX: x, clientY: 50 }), id);
  }
  plan.draw(new Set([20, 21]));
  assert.notDeepEqual(ctx.display.slice(0, 4), base.slice(0, 4));
  assert.deepEqual(ctx.display.slice(4), base.slice(4));
  plan.draw(new Set());
  assert.deepEqual(ctx.display, base);
});
