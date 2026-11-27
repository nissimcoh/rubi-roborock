"use strict";

// Preserve the scanner's geometry. Only exact room colors with an unambiguous
// segment ID can be used for hit-testing. Walls and unknown pixels stay inert.
class FloorPlan {
  constructor(canvas, image, rooms) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    ctx.drawImage(image, 0, 0);
    this.ctx = ctx;
    this.base = ctx.getImageData(0, 0, canvas.width, canvas.height);
    this.frame = ctx.createImageData(canvas.width, canvas.height);
    this.roomAt = new Uint16Array(canvas.width * canvas.height);
    this.segments = rooms.map(room => room.id);
    const rgbKey = ([r, g, b]) => (r << 16) | (g << 8) | b;
    const colors = new Map();
    for (const [i, room] of rooms.entries()) {
      if (!room.color) continue;
      const key = rgbKey(room.color);
      colors.set(key, colors.has(key) ? 0 : i + 1);
    }
    const fills = [[186, 215, 205], [183, 206, 225], [230, 200, 181], [198, 193, 219],
                   [224, 207, 165], [179, 212, 213], [215, 190, 200], [202, 211, 173]];
    // A bounding-box centre can fall outside an L-shaped room. Snap the
    // label to the nearest confirmed floor pixel when that happens.
    this.anchors = new Map();
    const nearest = rooms.map(() => Infinity);
    const data = this.base.data;
    for (let i = 0; i < this.roomAt.length; i++) {
      const offset = i * 4;
      if (!data[offset + 3]) continue;
      const rgb = (data[offset] << 16) | (data[offset + 1] << 8) | data[offset + 2];
      const index = colors.get(rgb);
      this.roomAt[i] = index || 0;
      let fill;
      if (index) {
        const room = rooms[index - 1];
        fill = fills[room.id % fills.length];
        const x = i % canvas.width + 0.5, y = Math.floor(i / canvas.width) + 0.5;
        const distance = (x - room.x) ** 2 + (y - room.y) ** 2;
        if (distance < nearest[index - 1]) {
          nearest[index - 1] = distance;
          this.anchors.set(room.id, { x, y });
        }
      }
      else if (index === 0 || rgb === 0x2073b9) fill = [198, 211, 209];
      else if (rgb === 0x5d6d7e || rgb === 0x64c4fe) fill = [57, 80, 87];
      else if (rgb === 0) fill = [90, 109, 109];
      if (fill) data.set(fill, offset);
    }
    this.selectionKey = null;
  }

  draw(selected) {
    const active = new Set();
    this.segments.forEach((id, i) => { if (selected.has(id)) active.add(i + 1); });
    const key = [...active].join(",");
    if (key === this.selectionKey) return;
    this.selectionKey = key;
    this.frame.data.set(this.base.data);
    if (active.size) {
      const highlight = [78, 186, 159];
      for (let i = 0; i < this.roomAt.length; i++) {
        if (active.has(this.roomAt[i])) this.frame.data.set(highlight, i * 4);
      }
    }
    this.ctx.putImageData(this.frame, 0, 0);
  }

  hit(event) {
    const rect = this.canvas.getBoundingClientRect();
    const x = Math.floor((event.clientX - rect.left) * this.canvas.width / rect.width);
    const y = Math.floor((event.clientY - rect.top) * this.canvas.height / rect.height);
    if (x < 0 || y < 0 || x >= this.canvas.width || y >= this.canvas.height) return;
    return this.segments[this.roomAt[y * this.canvas.width + x] - 1];
  }
}
