import {copyFileSync,writeFileSync} from 'node:fs'
copyFileSync('index.html','dist/index.html')
if(process.env.VERCEL || process.env.API_URL){
  const api=new URL(process.env.API_URL)
  if(api.protocol!=='https:'||api.origin!==process.env.API_URL.replace(/\/$/,'')) throw Error('Set API_URL to the HTTPS backend origin')
  writeFileSync('dist/config.js','window.API_URL='+JSON.stringify(api.origin)+';window.hosted=true;')
}else copyFileSync('config.js','dist/config.js')
