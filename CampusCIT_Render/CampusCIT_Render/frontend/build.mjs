import {build} from "esbuild";

await build({
    entryPoints: ["main.tsx"],
    outfile: "../static/app.js",
    bundle: true,
    minify: true,
    jsx: "automatic",
    define: {"process.env.NODE_ENV": '"production"'}
});
