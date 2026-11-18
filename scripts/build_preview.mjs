// Uses existing host dependencies, never downloads or modifies the host repo.
import {createRequire} from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Set KIROCREW_SOURCE to an existing Crew source checkout (preview only).');
const root=path.resolve(import.meta.dirname,'..'), website=path.join(host,'website');
const require=createRequire(path.join(website,'package.json'));
const esbuild=require('esbuild');
const output=path.join(root,'proof','preview');fs.mkdirSync(output,{recursive:true});
await esbuild.build({entryPoints:[path.join(root,'scripts/preview_entry.mjs')],outdir:output,bundle:true,format:'esm',splitting:true,nodePaths:[path.join(website,'node_modules')],
  alias:{'@kirocrew/app-sdk':path.join(root,'scripts/preview_sdk.mjs'),'@preview-host/ui':path.join(website,'src/components/ui.tsx')},define:{'process.env.NODE_ENV':'"development"','import.meta.env':'{}'}});
fs.copyFileSync(path.join(website,'src/styles/design-tokens.css'),path.join(output,'design-tokens.css'));
const assets=path.join(website,'dist/assets');
const hostCss=fs.readdirSync(assets).find(f=>/^main-.*\.css$/.test(f));
if(!hostCss)throw Error('Existing compiled host main CSS required; do not install or build the host as a workaround.');
fs.copyFileSync(path.join(assets,hostCss),path.join(output,'host-main.css'));
fs.writeFileSync(path.join(output,'index.html'),'<!doctype html><html data-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/host-main.css"><link rel="stylesheet" href="/design-tokens.css"><style>html,body,#root{height:100%;margin:0}body{background:var(--bg);color:var(--text)}*{box-sizing:border-box}</style></head><body><div id="root"></div><script type="module" src="/preview_entry.js"></script></body></html>');
console.log('Built isolated source preview with actual host Btn and unmodified host theme tokens: '+output);
