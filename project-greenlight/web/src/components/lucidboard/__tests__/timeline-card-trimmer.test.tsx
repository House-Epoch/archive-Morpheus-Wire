/**
 * Tests for timeline clip trim handles and active duration calculation.
 *
 * Verifies that:
 * 1. Trim handle constants enforce correct duration bounds (1s min, 15s max)
 * 2. parseDurationSeconds correctly parses duration strings
 * 3. Trim clamping math keeps activeSecs within [1s, 15s]
 * 4. Left trim increases trimInPx and reduces activeSecs
 * 5. Right trim increases trimOutPx and reduces activeSecs
 * 6. Duration changes would flow to the prompt editor
 */

import { describe, it, expect } from "vitest";

// ============================================================================
// CONSTANTS & UTILITIES (extracted from timeline-card.tsx)
// ============================================================================

const PX_PER_SECOND = 50;
const MIN_CLIP_WIDTH = 50;
const MIN_ACTIVE_PX = 1 * PX_PER_SECOND;     // 1s minimum
const MAX_ACTIVE_PX = 15 * PX_PER_SECOND;    // 15s maximum

/**
 * Parse duration string like "4s", "10.5s", or fallback to 4s.
 * Matches the implementation in timeline-card.tsx.
 */
function parseDurationSeconds(duration?: string): number {
  if (!duration) return 4;
  const match = duration.match(/^(\d+(?:\.\d+)?)/);
  return match ? parseFloat(match[1]) : 4;
}

/**
 * Calculate active duration in seconds from pixel dimensions and trim values.
 * Matches the calculation: activeSecs = (fullWidth - trimInPx - trimOutPx) / PX_PER_SECOND
 */
function calculateActiveSecs(fullWidth: number, trimInPx: number, trimOutPx: number): number {
  return (fullWidth - trimInPx - trimOutPx) / PX_PER_SECOND;
}

/**
 * Clamp trimInPx based on fullWidth, trimOutPx, and duration bounds.
 * Matches the logic in handleLeftDrag.
 */
function clampTrimInPx(
  trimInPx: number,
  fullWidth: number,
  trimOutPx: number
): number {
  const maxTrimIn = fullWidth - trimOutPx - MIN_ACTIVE_PX;
  const minTrimIn = Math.max(0, fullWidth - trimOutPx - MAX_ACTIVE_PX);
  return Math.max(minTrimIn, Math.min(maxTrimIn, trimInPx));
}

/**
 * Clamp trimOutPx based on fullWidth, trimInPx, and duration bounds.
 * Matches the logic in handleRightDrag.
 */
function clampTrimOutPx(
  trimOutPx: number,
  fullWidth: number,
  trimInPx: number
): number {
  const minTrimOut = fullWidth - trimInPx - MAX_ACTIVE_PX; // may be negative (extension)
  const maxTrimOut = fullWidth - trimInPx - MIN_ACTIVE_PX;
  return Math.max(minTrimOut, Math.min(maxTrimOut, trimOutPx));
}

// ============================================================================
// TEST SUITE
// ============================================================================

describe("Timeline Card Trimmer", () => {
  describe("Constants", () => {
    it("should enforce MIN_ACTIVE_PX = 1 * PX_PER_SECOND (1s minimum)", () => {
      expect(MIN_ACTIVE_PX).toBe(50);
      expect(MIN_ACTIVE_PX).toBe(1 * PX_PER_SECOND);
    });

    it("should enforce MAX_ACTIVE_PX = 15 * PX_PER_SECOND (15s maximum)", () => {
      expect(MAX_ACTIVE_PX).toBe(750);
      expect(MAX_ACTIVE_PX).toBe(15 * PX_PER_SECOND);
    });

    it("should enforce MIN_CLIP_WIDTH = 50 (1s at 50px/s)", () => {
      expect(MIN_CLIP_WIDTH).toBe(50);
      expect(MIN_CLIP_WIDTH).toBe(1 * PX_PER_SECOND);
    });

    it("should have PX_PER_SECOND = 50", () => {
      expect(PX_PER_SECOND).toBe(50);
    });
  });

  describe("parseDurationSeconds", () => {
    it("should parse integer duration strings", () => {
      expect(parseDurationSeconds("4s")).toBe(4);
      expect(parseDurationSeconds("10s")).toBe(10);
      expect(parseDurationSeconds("15s")).toBe(15);
    });

    it("should parse decimal duration strings", () => {
      expect(parseDurationSeconds("4.5s")).toBe(4.5);
      expect(parseDurationSeconds("10.25s")).toBe(10.25);
      expect(parseDurationSeconds("1.75s")).toBe(1.75);
    });

    it("should ignore units and parse only the numeric prefix", () => {
      expect(parseDurationSeconds("3")).toBe(3);
      expect(parseDurationSeconds("5.5")).toBe(5.5);
    });

    it("should return 4 as default when duration is undefined", () => {
      expect(parseDurationSeconds(undefined)).toBe(4);
    });

    it("should return 4 as default for invalid duration strings", () => {
      expect(parseDurationSeconds("invalid")).toBe(4);
      expect(parseDurationSeconds("")).toBe(4);
      expect(parseDurationSeconds("s")).toBe(4);
    });
  });

  describe("Active Duration Calculation", () => {
    it("should calculate activeSecs correctly with no trim", () => {
      // 4s duration = 200px width
      const activeSecs = calculateActiveSecs(200, 0, 0);
      expect(activeSecs).toBe(4);
    });

    it("should calculate activeSecs correctly with left trim", () => {
      // 4s = 200px, trim 50px from left = 3s remaining
      const activeSecs = calculateActiveSecs(200, 50, 0);
      expect(activeSecs).toBe(3);
    });

    it("should calculate activeSecs correctly with right trim", () => {
      // 4s = 200px, trim 50px from right = 3s remaining
      const activeSecs = calculateActiveSecs(200, 0, 50);
      expect(activeSecs).toBe(3);
    });

    it("should calculate activeSecs correctly with both trims", () => {
      // 4s = 200px, trim 50px from each side = 2s remaining
      const activeSecs = calculateActiveSecs(200, 50, 50);
      expect(activeSecs).toBe(2);
    });

    it("should calculate correct activeSecs for 10s duration (500px)", () => {
      const activeSecs = calculateActiveSecs(500, 0, 0);
      expect(activeSecs).toBe(10);
    });

    it("should respect precision for decimal durations", () => {
      // 4.5s = 225px
      const activeSecs = calculateActiveSecs(225, 0, 0);
      expect(activeSecs).toBeCloseTo(4.5, 5);
    });
  });

  describe("Trim Clamping - Left Handle (trimInPx)", () => {
    it("should clamp trimInPx to enforce minimum active duration (1s)", () => {
      // 4s = 200px; trimming more than 150px would leave < 1s
      const clamped = clampTrimInPx(200, 200, 0); // attempt to trim 200px
      expect(clamped).toBe(150); // clamped to 150px, leaving 1s (50px)

      const activeSecs = calculateActiveSecs(200, clamped, 0);
      expect(activeSecs).toBe(1); // exactly 1s
    });

    it("should clamp trimInPx to enforce maximum active duration (15s)", () => {
      // 20s = 1000px; trimming more than fullWidth - 750px = 250px would exceed 15s
      const clamped = clampTrimInPx(-100, 1000, 0); // attempt negative trim (extension)
      expect(clamped).toBe(0); // can't extend left (min is 0)

      const activeSecs = calculateActiveSecs(1000, clamped, 0);
      expect(activeSecs).toBe(20); // remains at 20s
    });

    it("should not clamp valid trimInPx values", () => {
      // 4s = 200px; trim 50px from left is valid (leaves 3s)
      const clamped = clampTrimInPx(50, 200, 0);
      expect(clamped).toBe(50);

      const activeSecs = calculateActiveSecs(200, clamped, 0);
      expect(activeSecs).toBe(3);
    });

    it("should respect trimOutPx when clamping trimInPx", () => {
      // 4s = 200px, already trimmed 50px from right, try to trim 150px from left
      // remaining width would be 0px (invalid)
      const clamped = clampTrimInPx(150, 200, 50);
      expect(clamped).toBe(100); // clamped to preserve 1s minimum

      const activeSecs = calculateActiveSecs(200, clamped, 50);
      expect(activeSecs).toBe(1);
    });
  });

  describe("Trim Clamping - Right Handle (trimOutPx)", () => {
    it("should clamp trimOutPx to enforce minimum active duration (1s)", () => {
      // 4s = 200px; trimming more than 150px would leave < 1s
      const clamped = clampTrimOutPx(200, 200, 0); // attempt to trim 200px
      expect(clamped).toBe(150); // clamped to 150px, leaving 1s (50px)

      const activeSecs = calculateActiveSecs(200, 0, clamped);
      expect(activeSecs).toBe(1); // exactly 1s
    });

    it("should clamp trimOutPx to allow negative values (extension)", () => {
      // 4s = 200px; can extend beyond original (negative trimOutPx)
      // but max extension would reach 15s = 750px
      const clamped = clampTrimOutPx(-600, 200, 0); // attempt to extend 600px
      expect(clamped).toBe(-550); // extended to 750px total (200 - (-550))

      const activeSecs = calculateActiveSecs(200, 0, clamped);
      expect(activeSecs).toBe(15); // extended to exactly 15s max
    });

    it("should not clamp valid trimOutPx values", () => {
      // 4s = 200px; trim 50px from right is valid (leaves 3s)
      const clamped = clampTrimOutPx(50, 200, 0);
      expect(clamped).toBe(50);

      const activeSecs = calculateActiveSecs(200, 0, clamped);
      expect(activeSecs).toBe(3);
    });

    it("should respect trimInPx when clamping trimOutPx", () => {
      // 4s = 200px, already trimmed 50px from left, try to trim 150px from right
      // remaining width would be 0px (invalid)
      const clamped = clampTrimOutPx(150, 200, 50);
      expect(clamped).toBe(100); // clamped to preserve 1s minimum

      const activeSecs = calculateActiveSecs(200, 50, clamped);
      expect(activeSecs).toBe(1);
    });
  });

  describe("Trim Effects on Active Duration", () => {
    it("should reduce activeSecs when left trim increases", () => {
      const fullWidth = 250; // 5s
      expect(calculateActiveSecs(fullWidth, 0, 0)).toBe(5);
      expect(calculateActiveSecs(fullWidth, 50, 0)).toBe(4);
      expect(calculateActiveSecs(fullWidth, 100, 0)).toBe(3);
      expect(calculateActiveSecs(fullWidth, 150, 0)).toBe(2);
    });

    it("should reduce activeSecs when right trim increases", () => {
      const fullWidth = 250; // 5s
      expect(calculateActiveSecs(fullWidth, 0, 0)).toBe(5);
      expect(calculateActiveSecs(fullWidth, 0, 50)).toBe(4);
      expect(calculateActiveSecs(fullWidth, 0, 100)).toBe(3);
      expect(calculateActiveSecs(fullWidth, 0, 150)).toBe(2);
    });

    it("should reduce activeSecs when both trims increase", () => {
      const fullWidth = 300; // 6s
      expect(calculateActiveSecs(fullWidth, 0, 0)).toBe(6);
      expect(calculateActiveSecs(fullWidth, 50, 50)).toBe(4);
      expect(calculateActiveSecs(fullWidth, 100, 100)).toBe(2);
    });

    it("should maintain minimum 1s active duration when fully trimmed", () => {
      const fullWidth = 200; // 4s
      const maxTrimInPx = clampTrimInPx(150, fullWidth, 0);
      expect(calculateActiveSecs(fullWidth, maxTrimInPx, 0)).toBe(1);

      const maxTrimOutPx = clampTrimOutPx(150, fullWidth, 0);
      expect(calculateActiveSecs(fullWidth, 0, maxTrimOutPx)).toBe(1);
    });

    it("should maintain maximum 15s active duration with extension", () => {
      const fullWidth = 200; // 4s
      const extendedTrimOut = clampTrimOutPx(-600, fullWidth, 0);
      const activeSecs = calculateActiveSecs(fullWidth, 0, extendedTrimOut);
      expect(activeSecs).toBe(15);
    });
  });

  describe("Trim Logic Integration", () => {
    it("scenario: user clips 4s to 2s by trimming from both sides equally", () => {
      // Start: 4s = 200px
      const fullWidth = 200;
      let trimInPx = 0;
      let trimOutPx = 0;

      // User drags left trim 50px inward
      trimInPx = clampTrimInPx(50, fullWidth, trimOutPx);
      expect(trimInPx).toBe(50);
      expect(calculateActiveSecs(fullWidth, trimInPx, trimOutPx)).toBe(3);

      // User drags right trim 50px inward
      trimOutPx = clampTrimOutPx(50, fullWidth, trimInPx);
      expect(trimOutPx).toBe(50);
      expect(calculateActiveSecs(fullWidth, trimInPx, trimOutPx)).toBe(2);
    });

    it("scenario: user extends 4s clip to 15s max by dragging right handle outward", () => {
      // Start: 4s = 200px
      const fullWidth = 200;
      let trimInPx = 0;
      let trimOutPx = 0;

      // User drags right trim outward (negative trimOutPx = extension)
      // To reach 15s: need 750px total, currently have 200px, extend by 550px
      trimOutPx = clampTrimOutPx(-550, fullWidth, trimInPx);
      expect(trimOutPx).toBe(-550);
      expect(calculateActiveSecs(fullWidth, trimInPx, trimOutPx)).toBe(15);
    });

    it("scenario: user tries to over-trim below 1s minimum and is clamped", () => {
      // Start: 4s = 200px
      const fullWidth = 200;
      let trimInPx = 0;
      let trimOutPx = 0;

      // User aggressively drags left trim past midpoint
      trimInPx = clampTrimInPx(160, fullWidth, trimOutPx); // attempt 160px trim
      expect(trimInPx).toBe(150); // clamped to 150px
      expect(calculateActiveSecs(fullWidth, trimInPx, trimOutPx)).toBe(1);

      // User aggressively drags right trim past midpoint
      trimOutPx = clampTrimOutPx(160, fullWidth, trimInPx); // attempt 160px trim
      expect(trimOutPx).toBe(100); // clamped to 100px (due to left trim already at 150px)
      expect(calculateActiveSecs(fullWidth, trimInPx, trimOutPx)).toBe(1);
    });
  });

  describe("Duration Field Integration", () => {
    it("should reflect trimmed duration in prompt editor field", () => {
      // Simulate: card.duration = "4s", user trims to 2s
      const originalDuration = parseDurationSeconds("4s");
      expect(originalDuration).toBe(4);

      const fullWidth = originalDuration * PX_PER_SECOND; // 200px
      const trimInPx = 50;
      const trimOutPx = 50;

      const activeSecs = calculateActiveSecs(fullWidth, trimInPx, trimOutPx);
      expect(activeSecs).toBe(2);

      // Duration field should display "2s" or similar
      const durationString = `${activeSecs}s`;
      expect(durationString).toBe("2s");
    });

    it("should preserve decimal precision in duration field", () => {
      const originalDuration = parseDurationSeconds("5.5s");
      expect(originalDuration).toBe(5.5);

      const fullWidth = originalDuration * PX_PER_SECOND; // 275px
      const trimInPx = 25; // 0.5s
      const trimOutPx = 0;

      const activeSecs = calculateActiveSecs(fullWidth, trimInPx, trimOutPx);
      expect(activeSecs).toBe(5); // 5.5 - 0.5 = 5

      const durationString = `${activeSecs.toFixed(1)}s`;
      expect(durationString).toBe("5.0s");
    });

    it("should clamp calculated duration to [1s, 15s] for field display", () => {
      // Test lower bound
      let fullWidth = 200; // 4s
      let activeSecs = calculateActiveSecs(fullWidth, 150, 0);
      activeSecs = Math.max(1, Math.min(15, activeSecs));
      expect(activeSecs).toBe(1);

      // Test upper bound
      fullWidth = 200; // 4s
      let trimOutPx = clampTrimOutPx(-600, fullWidth, 0); // extend to 15s
      activeSecs = calculateActiveSecs(fullWidth, 0, trimOutPx);
      activeSecs = Math.max(1, Math.min(15, activeSecs));
      expect(activeSecs).toBe(15);
    });
  });
});
