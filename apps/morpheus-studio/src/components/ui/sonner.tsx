import {
  CircleCheckIcon,
  InfoIcon,
  Loader2Icon,
  OctagonXIcon,
  TriangleAlertIcon,
} from "lucide-react"
import { Toaster as Sonner, type ToasterProps } from "sonner"

// Hard-coded `theme="dark"` because Morpheus Wire is dark-mode only —
// every CSS variable in `index.css` and the marketing/auth surfaces
// assume a dark background. The previous version of this wrapper read
// the theme from `next-themes::useTheme()` but the app has no
// `<ThemeProvider>` mounted, so `useContext(ThemeContext)` returned
// null and the entire component crashed at render time. Inlining the
// known-correct value drops the dead dependency and makes the toaster
// safe to mount at the root without any provider plumbing.
const Toaster = ({ toastOptions, ...props }: ToasterProps) => {
  const descriptionClassName = [
    'mw-toast-description',
    toastOptions?.descriptionClassName,
  ].filter(Boolean).join(' ');

  return (
    <Sonner
      theme="dark"
      className="toaster group"
      icons={{
        success: <CircleCheckIcon className="size-4" />,
        info: <InfoIcon className="size-4" />,
        warning: <TriangleAlertIcon className="size-4" />,
        error: <OctagonXIcon className="size-4" />,
        loading: <Loader2Icon className="size-4 animate-spin" />,
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--popover-foreground)",
          "--normal-border": "var(--border)",
          "--border-radius": "var(--radius)",
        } as React.CSSProperties
      }
      toastOptions={{
        duration: 8_000,
        ...toastOptions,
        descriptionClassName,
      }}
      {...props}
    />
  )
}

export { Toaster }
