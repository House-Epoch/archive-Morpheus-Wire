// First step of every reference upload: accept a 4.5K still, keep a 2K one.
//
// Operators shoot at phone/camera resolution. Downstream plates, identity
// lock, and the 10 MiB body cap do not want that. Anything longer than
// 2048px on an edge is scaled to fit before the file leaves the browser.
// Anything longer than 4500px is refused — that is the advertised input
// ceiling, not a second size we try to ship.

export const UPLOAD_INPUT_MAX_EDGE = 4500;
export const UPLOAD_HANDLE_MAX_EDGE = 2048;

export class ImageUploadTooLargeError extends Error {
  readonly width: number;
  readonly height: number;

  constructor(width: number, height: number) {
    super(
      `Images can be up to ${UPLOAD_INPUT_MAX_EDGE}px on the long edge. This one is ${width}×${height}.`,
    );
    this.name = 'ImageUploadTooLargeError';
    this.width = width;
    this.height = height;
  }
}

export function scaledUploadSize(
  width: number,
  height: number,
): { width: number; height: number } | 'too-large' | 'unchanged' {
  const w = Math.max(0, Math.round(width));
  const h = Math.max(0, Math.round(height));
  if (w <= 0 || h <= 0) return 'unchanged';
  const longEdge = Math.max(w, h);
  if (longEdge > UPLOAD_INPUT_MAX_EDGE) return 'too-large';
  if (longEdge <= UPLOAD_HANDLE_MAX_EDGE) return 'unchanged';
  const scale = UPLOAD_HANDLE_MAX_EDGE / longEdge;
  return {
    width: Math.max(1, Math.round(w * scale)),
    height: Math.max(1, Math.round(h * scale)),
  };
}

function isImageFile(file: File): boolean {
  if (file.type.startsWith('image/')) return true;
  return /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name);
}

async function loadBitmap(file: File): Promise<ImageBitmap> {
  if (typeof createImageBitmap === 'function') {
    return createImageBitmap(file);
  }
  const url = URL.createObjectURL(file);
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error('Could not read that image.'));
      element.src = url;
    });
    return createImageBitmap(image);
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Return a file the rest of the upload path can handle.
 *
 * Non-images pass through. Images above 4.5K throw. Images above 2K are
 * redrawn to fit 2048 on the long edge and returned as a PNG File.
 */
export async function prepareImageUpload(file: File): Promise<File> {
  if (!isImageFile(file)) return file;

  let bitmap: ImageBitmap;
  try {
    bitmap = await loadBitmap(file);
  } catch (error) {
    if (error instanceof ImageUploadTooLargeError) throw error;
    throw new Error(error instanceof Error ? error.message : 'Could not read that image.');
  }

  try {
    const plan = scaledUploadSize(bitmap.width, bitmap.height);
    if (plan === 'too-large') {
      throw new ImageUploadTooLargeError(bitmap.width, bitmap.height);
    }
    if (plan === 'unchanged') return file;

    const canvas = document.createElement('canvas');
    canvas.width = plan.width;
    canvas.height = plan.height;
    const context = canvas.getContext('2d');
    if (!context) {
      throw new Error('Could not resize that image in this browser.');
    }
    context.drawImage(bitmap, 0, 0, plan.width, plan.height);
    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (next) => (next ? resolve(next) : reject(new Error('Could not resize that image.'))),
        'image/png',
      );
    });
    const base = file.name.replace(/\.[^.]+$/, '') || 'upload';
    return new File([blob], `${base}.png`, { type: 'image/png', lastModified: Date.now() });
  } finally {
    bitmap.close();
  }
}
