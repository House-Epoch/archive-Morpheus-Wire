// Shared motion preference check for the brand animations (AnimatedLogo in
// MorpheusLogo.tsx, MorpheusRibbonAnimation). Both ribbons are decorative and
// hold their opening pose instead of spinning when the OS asks for less
// motion. Lives here rather than beside either component so importing it
// doesn't break react-refresh's "components only" rule on those files.
export function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}
