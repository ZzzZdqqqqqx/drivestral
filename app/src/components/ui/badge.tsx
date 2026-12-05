import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

// The app's `StonksPill`: a small round surface, neutral (glass) or in the soft gain / loss tone.
const badgeVariants = cva(
  "inline-flex w-fit shrink-0 items-center gap-1.5 border px-2 py-0.5 font-mono text-[11px] font-medium tracking-[0.06em] uppercase whitespace-nowrap [&>svg]:pointer-events-none [&>svg]:shrink-0",
  {
    variants: {
      variant: {
        neutral: "border-ink/15 bg-paper text-ink",
        positive: "border-transparent bg-positive-soft text-positive",
        negative: "border-transparent bg-negative-soft text-negative",
        cab: "border-transparent bg-cab text-ink",
        ink: "border-transparent bg-ink text-white",
        dark: "border-panel-line bg-panel-row text-panel-muted",
      },
    },
    defaultVariants: {
      variant: "neutral",
    },
  }
)

function Badge({
  className,
  variant = "neutral",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
