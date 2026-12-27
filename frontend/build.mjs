import {build} from "esbuild";
import {readFile,writeFile,realpath} from "node:fs/promises";

const licenses = await Promise.all(["react","react-dom","glisse","scheduler"].map(async lib => {
  const root = lib === "scheduler" ? (await realpath("node_modules/react-dom"))+"/../scheduler" : "node_modules/" + lib;
  return lib + "\n" + await readFile(root+"/LICENSE","utf8");
}));
await writeFile("static/libraries.txt",licenses.join("\n"));
await build({
  entryPoints: ["frontend/glass.jsx"],
  bundle:true, format:"iife", platform:"browser", target:["safari16.4","chrome111","firefox116"],
  jsx:"automatic", define:{"process.env.NODE_ENV":'"production"'}, minify:true, legalComments:"inline",
  banner:{js:"/* WithYUAN · React + Glisse | licenses: libraries.txt */"},
  outfile:"static/glass.js",
});
