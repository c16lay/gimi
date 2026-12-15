# Vendored files

Third-party code kept in the repo so the site needs no CDN and no build step.

- `three.min.js`: three.js 0.187.0 (MIT, see `three.LICENSE`), minified into one ES module with
  `npx esbuild node_modules/three/build/three.module.js --bundle --minify --format=esm --outfile=three.min.js`.
  Only the landing page loads it, and only after the page has painted.
- `../fonts/`: Bricolage Grotesque and IBM Plex Mono (SIL Open Font License, see the `.LICENSE`
  files), Latin subsets from the `@fontsource` packages.
