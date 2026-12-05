import * as React from "react"
import { cn } from "@/lib/utils"

// The app's `StonksInput`: a field on the card surface, `rounded-field`, 16 px text. `aria-invalid`
// turns its border and text `negative`, like the field's `invalid` prop.
// Static Astro markup uses `inputClass` on its own element, like `cardClass`.
const inputClass = cn(
  "h-11 w-full min-w-0 border border-ink/15 bg-paper px-3.5 text-base font-medium text-foreground transition-[border-color,box-shadow] outline-none selection:bg-brand/30 placeholder:font-normal placeholder:text-muted-foreground disabled:pointer-events-none disabled:opacity-50",
  "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30",
  "aria-invalid:border-negative aria-invalid:text-negative aria-invalid:ring-negative/20"
)

function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(inputClass, className)}
      {...props}
    />
  )
}

export { Input, inputClass }
