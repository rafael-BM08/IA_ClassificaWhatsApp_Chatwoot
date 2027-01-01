import sharp from "sharp";

export async function buildPhotoMessage(bytes) {
  const image = await sharp(bytes)
    .rotate()
    .flatten({ background: "#ffffff" })
    .jpeg({ quality: 90, mozjpeg: true })
    .toBuffer();
  const { width, height } = await sharp(image).metadata();
  const thumbnail = await sharp(image)
    .resize(96, 96, { fit: "inside" })
    .jpeg({ quality: 65 })
    .toBuffer();

  return {
    image,
    mimetype: "image/jpeg",
    jpegThumbnail: thumbnail.toString("base64"),
    width,
    height,
  };
}
