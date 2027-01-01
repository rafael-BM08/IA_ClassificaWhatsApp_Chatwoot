import assert from "node:assert/strict";
import { test } from "node:test";
import sharp from "sharp";
import { buildPhotoMessage } from "./photo-message.js";

for (const format of ["png", "webp", "jpeg"]) {
  test(`campaign ${format} is sent as a JPEG photo with a preview`, async () => {
    const source = await sharp({
      create: { width: 300, height: 180, channels: 4, background: "#ff000080" },
    }).toFormat(format).toBuffer();
    const message = await buildPhotoMessage(source);

    assert.equal(message.mimetype, "image/jpeg");
    assert.equal(message.width, 300);
    assert.equal(message.height, 180);
    assert.equal((await sharp(message.image).metadata()).format, "jpeg");
    assert.equal((await sharp(Buffer.from(message.jpegThumbnail, "base64")).metadata()).format, "jpeg");
    assert.equal("document" in message, false);
    assert.equal("sticker" in message, false);
    assert.equal("gifPlayback" in message, false);
  });
}

test("invalid image is rejected before WhatsApp send", async () => {
  await assert.rejects(buildPhotoMessage(Buffer.from("not an image")));
});
