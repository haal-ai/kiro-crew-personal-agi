// Actual lifecycle UI; existing dependencies; no downloads or installed changes.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const root=path.resolve(import.meta.dirname,'..'),host=process.env.KIROCREW_SOURCE;
if(!host)throw Error('Use an existing KiroCrew checkout.');
const require=createRequire(path.join(host,'website/package.json')),{build}=require('esbuild');
const out=path.join(root,'test-results/lifecycle-preview');fs.mkdirSync(out,{recursive:true});
await build({stdin:{contents:`import React from 'react';import {createRoot} from 'react-dom/client';import {useAppApi} from '${root}/scripts/preview_sdk.mjs';import Panel from '${root}/ui/lifecycle_history.mjs';const h=React.createElement;function Fixture(){return h('div',{className:'pb'},h('p',{},'SOURCE PREVIEW · SYNTHETIC EVIDENCE · FAKE MODEL'),h(Panel,{api:useAppApi()}));}createRoot(document.getElementById('root')).render(h(Fixture));`,resolveDir:root,loader:'js'},bundle:true,format:'esm',outfile:path.join(out,'app.js'),nodePaths:[path.join(host,'website/node_modules')],alias:{'@kirocrew/app-sdk':path.join(root,'scripts/preview_sdk.mjs')},define:{'process.env.NODE_ENV':'"development"'}});
const css=fs.readFileSync(path.join(root,'ui/brain.mjs'),'utf8').split('export const brainCSS=`')[1].split('`;')[0];
fs.copyFileSync(path.join(host,'website/src/styles/design-tokens.css'),path.join(out,'tokens.css'));
fs.writeFileSync(path.join(out,'index.html'),`<!doctype html><html data-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/tokens.css"><style>${css}.pb{overflow:auto;height:auto;padding:24px;max-width:1180px;margin:auto}body{background:var(--bg);color:var(--text);margin:0}</style></head><body><div id="root"></div><script type="module" src="/static/app.js"></script></body></html>`);
console.log('Built lifecycle source UI preview.');
