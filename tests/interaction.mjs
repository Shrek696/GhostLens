import assert from 'node:assert/strict'
import { chromium } from '../web/node_modules/playwright/index.mjs'
import { readFileSync } from 'node:fs'
const root=process.argv[2]||'http://127.0.0.1:4174/GhostLens/'
const browser=await chromium.launch({channel:'msedge',headless:true})
try {
 const p=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'})
 const leaks=[]
 await p.route(/^https:/,route=>{leaks.push(new URL(route.request().url()).host);return route.abort()})
 await p.goto(root)
 const $=name=>p.locator('#'+name)
 const enter=async name=>{await $(name).focus();await p.keyboard.press('Enter')}
 const desktop=await $('edition').textContent()==='Desktop'
 const resized=()=>p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)
 await p.evaluate(()=>document.documentElement.style.zoom='200%')
 assert(await resized())
 await enter('language')
 await p.keyboard.type('sv')
 await p.keyboard.press('Tab')
 await p.keyboard.press('Tab')
 assert.equal(await p.evaluate(()=>document.activeElement.lang),'sv')
 await p.keyboard.press('Enter')
 assert.equal(await p.locator('html').getAttribute('lang'),'sv')
 assert(await resized())
 const [picker]=await Promise.all([p.waitForEvent('filechooser'),enter('choose')])
 await picker.setFiles('.work/orbit.png')
 await $('analyze').waitFor()
 await $('zoom').focus()
 await p.keyboard.press('ArrowRight')
 assert.equal(await $('zoom').inputValue(),'1.25')
 await enter('clear')
 assert(await $('choose').evaluate(b=>b===document.activeElement))
 const png=readFileSync('.work/orbit.png').toString('base64')
 for(const mode of ['paste','drop']){
   await p.evaluate(({png,mode})=>{
     const input=new DataTransfer()
     const file=new File([Uint8Array.from(atob(png),c=>c.charCodeAt(0))],'local.png',{type:'image/png'})
     input.items.add(file)
     dispatchEvent(mode==='paste'?new ClipboardEvent(mode,{clipboardData:input}):new DragEvent(mode,{dataTransfer:input}))
   },{mode,png})
   await $('analyze').waitFor()
   assert(await resized())
   await enter('clear')
 }
 console.log('PASS keyboard, file picker, zoom/reset, paste/drop events and 200% CSS zoom')
 if(!desktop){
    await $('file').setInputFiles('.work/orbit.png')
    await $('analyze').waitFor()
    await p.evaluate(()=>{Cache.prototype.put=async()=>{throw new DOMException('test','QuotaExceededError')}})
    await $('weights').setInputFiles('models/image.onnx')
    await p.waitForFunction(()=>document.querySelector('#status').textContent.includes('lagringsutrymmet') || document.querySelector('#status').textContent.includes('Lagringsutrymmet'))
    assert.equal(await $('score').textContent(),'')
    assert(!(await $('remove').isVisible()))
    console.log('PASS injected storage quota failure, no cached model or result')
 }
 assert.deepEqual(leaks,[])
} finally {
 await browser.close()
}
