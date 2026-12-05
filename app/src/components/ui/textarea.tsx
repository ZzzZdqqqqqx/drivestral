import * as React from "react"
import { cn } from "@/lib/utils"

// shadcn Textarea on the Drivestral tokens: paper field, ink hairline, cab focus ring.
function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "field-sizing-content min-h-11 w-full resize-none bg-transparent px-3 py-2.5 text-body text-ink outline-none placeholder:text-ink/40 disabled:opacity-50",
        className
      )}
      {...props}
    />
  )
}

export { Textarea }
