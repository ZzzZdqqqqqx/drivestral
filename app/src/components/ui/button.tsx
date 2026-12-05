import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"
import { Slot } from "radix-ui"

// The app's `StonksButton`: the inverse CTA (`default`, the solid opposite of the background) and
// the glass button (`glass`, the card surface with its hairline). Pressed = scale, never a fade.
// Square, ink-bordered controls like the promo video's "Human approval" label. Pressed = scale.
const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 font-semibold tracking-[-0.01em] whitespace-nowrap transition-[transform,background-color,color,box-shadow] duration-150 ease-[var(--ease-out)] outline-none select-none focus-visible:ring-[3px] focus-visible:ring-ring/60 active:scale-[0.97] disabled:pointer-events-none disabled:opacity-40 [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  {
    variants: {
      variant: {
        default: "bg-ink text-white hover:bg-ink/85",
        cab: "border-2 border-ink bg-cab text-ink shadow-[4px_4px_0_0_var(--dv-ink)] hover:shadow-[2px_2px_0_0_var(--dv-ink)] hover:translate-x-[2px] hover:translate-y-[2px]",
        glass: "border border-ink/15 bg-paper text-ink hover:border-ink/40",
        ghost: "text-muted-foreground hover:bg-accent hover:text-foreground",
        approve: "border-2 border-ink bg-ink text-white hover:bg-positive hover:border-positive",
        reject: "border-2 border-ink/20 bg-paper text-ink hover:border-negative hover:text-negative",
        link: "text-ink underline decoration-cab decoration-2 underline-offset-4 hover:decoration-ink",
      },
      size: {
        default: "h-12 px-6 text-body",
        lg: "h-14 px-8 text-[17px]",
        sm: "h-9 px-3.5 text-label",
        icon: "size-10",
        inline: "h-auto p-0 text-body",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
