import { z } from "zod";
import { TICKS_PER_SECOND } from "./compiler-decisions.js";

export const RationalSchema = z
  .object({
    numerator: z.number().int(),
    denominator: z.number().int().positive(),
  })
  .strict();

export const TickSchema = z.number().int();

export const PlaybackIntervalSchema = z
  .object({
    start_tick: TickSchema,
    end_tick: TickSchema,
  })
  .strict()
  .superRefine((interval, ctx) => {
    if (interval.end_tick < interval.start_tick) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "playback intervals are half-open [start, end); end must be >= start",
      });
    }
  });

export type PlaybackInterval = z.infer<typeof PlaybackIntervalSchema>;

export function ticksFromSeconds(seconds: number): number {
  return Math.round(seconds * TICKS_PER_SECOND);
}

export function secondsFromTicks(ticks: number): number {
  return ticks / TICKS_PER_SECOND;
}

export const TimebaseSchema = z
  .object({
    ticks_per_second: z.literal(TICKS_PER_SECOND),
    frame_rate: RationalSchema,
  })
  .strict();
