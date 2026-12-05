// @ts-check
import react from "@astrojs/react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, fontProviders } from "astro/config";

// Same identity as the HyperFrames promo (video/): Inter for display, IBM Plex Mono for labels.
export default defineConfig({
  integrations: [react()],
  fonts: [
    {
      provider: fontProviders.local(),
      name: "Inter",
      cssVariable: "--font-inter",
      fallbacks: ["sans-serif"],
      options: { variants: [{ src: ["@fontsource-variable/inter/files/inter-latin-wght-normal.woff2"], weight: "100 900", style: "normal" }] },
    },
    {
      provider: fontProviders.local(),
      name: "IBM Plex Mono",
      cssVariable: "--font-plex-mono",
      fallbacks: ["monospace"],
      options: {
        variants: [
          { src: ["@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2"], weight: "400", style: "normal" },
          { src: ["@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-500-normal.woff2"], weight: "500", style: "normal" },
          { src: ["@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-600-normal.woff2"], weight: "600", style: "normal" },
        ],
      },
    },
  ],
  vite: { plugins: [tailwindcss()] },
});
