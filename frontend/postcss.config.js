// Tailwind v4 is wired through @tailwindcss/vite, not PostCSS. This file exists so
// Vite stops searching parent directories for a config: a stray postcss.config.js on
// the developer desktop used to break `npm run build` before Vite reached this project.
export default { plugins: {} }
