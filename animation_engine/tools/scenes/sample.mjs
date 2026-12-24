import {render} from '../../engine/render.mjs'
const [root,id,version,out,width='1024',height='1344']=process.argv.slice(2)
if(!out?.endsWith('.png'))throw Error('PROJECT ID VERSION NEW.png [WIDTH HEIGHT]')
const scene={id,version:Number(version)}
await render(root,{
  width:Number(width),height:Number(height),
  shot:{contract:1,id:'sample',mode:'video',actors:[],scene},
  task:{id:'sample',scene_id:id,mode:'video',frames:1,fps:24,events:[]}
},out)
