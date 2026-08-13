import { describe, expect, it } from 'vitest';
import {
  ImageUploadTooLargeError,
  UPLOAD_HANDLE_MAX_EDGE,
  UPLOAD_INPUT_MAX_EDGE,
  scaledUploadSize,
} from './prepareImageUpload';

describe('scaledUploadSize', () => {
  it('leaves a 2K-or-smaller still alone', () => {
    expect(scaledUploadSize(1920, 1080)).toBe('unchanged');
    expect(scaledUploadSize(2048, 2048)).toBe('unchanged');
    expect(scaledUploadSize(1152, 2048)).toBe('unchanged');
  });

  it('scales a 4.5K still down so the long edge is 2K', () => {
    expect(scaledUploadSize(4500, 3000)).toEqual({
      width: UPLOAD_HANDLE_MAX_EDGE,
      height: 1365,
    });
    expect(scaledUploadSize(3000, 4500)).toEqual({
      width: 1365,
      height: UPLOAD_HANDLE_MAX_EDGE,
    });
  });

  it('refuses anything longer than 4.5K', () => {
    expect(scaledUploadSize(UPLOAD_INPUT_MAX_EDGE + 1, 2000)).toBe('too-large');
    expect(scaledUploadSize(2000, 8000)).toBe('too-large');
  });
});

describe('ImageUploadTooLargeError', () => {
  it('names the ceiling and the actual size', () => {
    const error = new ImageUploadTooLargeError(8000, 2000);
    expect(error.message).toContain('4500');
    expect(error.message).toContain('8000×2000');
  });
});
