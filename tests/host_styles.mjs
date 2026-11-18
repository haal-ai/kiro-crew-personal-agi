import fs from 'node:fs/promises';
import path from 'node:path';

export async function hostStyles(website){
 const html=await fs.readFile(path.join(website,'dist/index.html'),'utf8');
 const files=[...html.matchAll(/<link\b(?=[^>]*\brel="stylesheet")[^>]*\bhref="\/assets\/([^"/]+\.css)"/g)].map(match=>match[1]);
 if(!files.length)throw Error('The existing host build has no stylesheet entry points');
 return (await Promise.all(files.map(file=>fs.readFile(path.join(website,'dist/assets',file),'utf8')))).join('\n');
}
