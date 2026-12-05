import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// The type scale of global.css (`StonksText`'s variants and the page headings). Registered so that
// merging `text-label` with `text-positive` keeps both: unknown `text-*` names would read as colors.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["display", "title", "heading", "body", "body-sm", "label", "label-sm", "caption", "hero", "section", "lead", "copy"],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
