const TARGET_MAX_BYTES = 750 * 1024;
const MAX_DIMENSION = 1600;

function renameWithExtension(filename, newExt) {
  const base = (filename || "photo").replace(/\.[^/.]+$/, "");
  return `${base}.${newExt}`;
}

async function compressSingleImage(file) {
  if (typeof window === "undefined" || !file || file.size <= TARGET_MAX_BYTES) {
    return file;
  }

  const objectUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Image decode failed"));
      el.src = objectUrl;
    });

    const scale = Math.min(1, MAX_DIMENSION / Math.max(img.naturalWidth, img.naturalHeight));
    const width = Math.max(1, Math.round(img.naturalWidth * scale));
    const height = Math.max(1, Math.round(img.naturalHeight * scale));

    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return file;
    ctx.drawImage(img, 0, 0, width, height);

    const outType = file.type === "image/webp" ? "image/webp" : "image/jpeg";
    const outExt = outType === "image/webp" ? "webp" : "jpg";
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, outType, 0.84));
    if (!blob || blob.size >= file.size) {
      return file;
    }

    return new File([blob], renameWithExtension(file.name, outExt), {
      type: outType,
      lastModified: file.lastModified,
    });
  } catch {
    return file;
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

export async function prepareImagesForUpload(files) {
  const list = Array.from(files || []);
  return Promise.all(list.map(compressSingleImage));
}
