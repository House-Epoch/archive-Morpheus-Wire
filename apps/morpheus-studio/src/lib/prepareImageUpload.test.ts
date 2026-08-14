import { describe, expect, it } from 'vitest';
import { UPLOAD_HANDLE_MAX_EDGE, scaledUploadSize } from './prepareImageUpload';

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

  it('scales an 8K phone still instead of refusing it', () => {
    expect(scaledUploadSize(8064, 6048)).toEqual({
      width: UPLOAD_HANDLE_MAX_EDGE,
      height: 1536,
    });
    expect(scaledUploadSize(2000, 8000)).toEqual({
      width: 512,
      height: UPLOAD_HANDLE_MAX_EDGE,
    });
  });
});
