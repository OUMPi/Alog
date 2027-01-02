const get = id => document.getElementById(id)
const menu = get('menu')
function toggleMenu(open) {
  get('nav').classList.toggle('open', open)
  menu.setAttribute('aria-expanded', String(open))
}
menu.addEventListener('click', () => toggleMenu(menu.getAttribute('aria-expanded') === 'false'))
document.addEventListener('click', event => {
  if (!menu.contains(event.target)) toggleMenu(false)
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    toggleMenu(false)
    menu.focus()
  }
})
const frame = get('frame')
const pattern = frame.getAttribute('src')
const steps = [...document.querySelectorAll('[data-step]')]
const tabs = [...document.querySelectorAll('[data-tab]')]
const play = get('play')
const dialog = document.querySelector('dialog')
let step = 0
let firstPlay = true
let timer
function stop() {
  clearTimeout(timer)
  timer = undefined
  play.classList.remove('playing')
  play.setAttribute('aria-label', play.dataset.play)
}
function show(n) {
  step = n
  steps.forEach((item, k) => item.setAttribute('aria-pressed', String(k === n)))
  frame.src = pattern.replace('-3.webp', '-' + n + '.webp')
  frame.alt = get('caption').textContent = steps[n].getAttribute('aria-label').replace(/^\d+\. /, '')
  get('prev').disabled = n === 0
  get('next').disabled = n === steps.length - 1
}
function advance() {
  if (step === steps.length - 1) return stop()
  timer = setTimeout(() => {
    show(step + 1)
    advance()
  }, 3550)
}
play.addEventListener('click', () => {
  if (timer) return stop()
  if (firstPlay || step === steps.length - 1) show(0)
  firstPlay = false
  play.classList.add('playing')
  play.setAttribute('aria-label', play.dataset.pause)
  advance()
})
get('prev').onclick = () => { stop(); firstPlay = false; show(Math.max(0,step - 1)) }
get('next').onclick = () => { stop(); firstPlay = false; show(Math.min(steps.length-1,step + 1)) }
steps.forEach((btn, k) => btn.onclick = () => { stop(); firstPlay = false; show(k) })
function select(k) {
  stop()
  tabs.forEach((btn, i) => {
    btn.setAttribute('aria-pressed', String(k === i))
    get('example-' + i).hidden = k !== i
  })
}
tabs.forEach((btn,k) => btn.onclick = () => select(k))
select(0)
show(3)
function expand() {
  stop()
  const full = new Image()
  full.src = frame.src
  full.alt = frame.alt
  dialog.querySelector('div').replaceChildren(full)
  dialog.showModal()
  dialog.scrollLeft = dialog.scrollWidth
}
get('expand').onclick = expand
frame.onclick = expand
dialog.addEventListener('click', event => {
  if (event.target === dialog || event.target.closest('button')) dialog.close()
})
document.addEventListener('visibilitychange', () => { if (document.hidden) stop() })

// Alog alone uses the engraved italic. All coordinates share a baseline at 80.
// The foot of the A runs into the l; the bowl of g echoes the o.
;(() => {
  const glyphs = [
    [74,'M-3 80V77C3 76 6 72 11 61L35 5L47 0L68 68Q70 76 76 77V80H38V77Q49 76 46 66L43 56H19L16 64C13 73 15 76 26 77V80ZM21 51H41.6L33 22Z'],
    [34,'M-1 6L26 0V64C26 73 27 76 34 77V80H0V77Q6 76 6 67V19Q6 10 -1 10Z'],
    [62,'M32 23C50 23 61 33 61 51C61 69 49 81.5 30 81.5C12 81.5 1 71 1 53C1 35 13 23 32 23ZM32 26.5C24 26.5 22 37 22 52C22 67 24 78 30 78C38 78 40 67 40 52C40 37 38 26.5 32 26.5Z'],
    [59,'M37 28L58 22V72C58 94 44 104 23 104C5 104 -6 97 -3 88C-1 81 8 79 13 84C19 90 11 100 24 100C34 100 37 90 37 77V69Q31 77 22 77C9 77 1 68 1 51C1 33 12 23 25 23Q33 23 37 28ZM37 35Q35 29 31 29C24 29 22 40 22 51C22 62 24 70 30 70Q35 70 37 63Z']
  ]
  function imprint() {
    const span=document.createElement('span')
    span.className='imprint'
    span.innerHTML='<span class="word-name">Alog</span>'+glyphs.map(([width,d])=>
      `<span class="glyph" style="width:${width/104}em"><span><svg aria-hidden="true" viewBox="0 0 ${width} 104"><path fill="currentColor" fill-rule="evenodd" transform="matrix(1 0 -.191 1 15.28 0)" d="${d}"/></svg></span></span>`
    ).join('')
    return span
  }
  // Match the weight of Latin text embedded in Songti headlines to Vlog and Plog.
  for (const heading of document.querySelectorAll(':is(h1,h2,h3):lang(zh-CN)')) {
    for (const text of [...heading.childNodes]) {
      if (text.nodeType!==Node.TEXT_NODE || !/\b(?:AI|diff)\b/.test(text.data)) continue
      text.replaceWith(...text.data.split(/\b(AI|diff)\b/).map(part=>{
        if(part!=='AI'&&part!=='diff')return part
        const roman=document.createElement('span')
        roman.className='roman'
        roman.textContent=part
        return roman
      }))
    }
  }
  for (const el of document.querySelectorAll('.pitch h1 em,.logo')) {
    if(el.lastChild?.textContent==='Alog') el.lastChild.replaceWith(imprint())
  }
})()

/* Run the entrance on visible frames only. The real headline is the landing point. */
;(() => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)')
  const ease = 'cubic-bezier(.76,0,.18,1)'
  const settle = 'cubic-bezier(.16,1,.28,1)'
  const move = (x,y,k=1) => `translate3d(${x}px,${y}px,0) scale(${k})`
  let playing = false

  function enter() {
    if (playing || scrollY > 1 || reduce.matches || !Element.prototype.animate) return
    const title = [...document.querySelectorAll('.hero h1 em')].find(el => el.getClientRects().length)
    if (!title || title.textContent !== 'Alog') return
    const hero = title.closest('.hero')
    const imprint = title.querySelector('.imprint')
    const edition = hero.closest('.edition')
    if (!imprint || !edition || edition.inert) return

    const scene = document.createElement('div')
    scene.className = 'alog-intro'
    scene.setAttribute('aria-hidden','true')
    const listeners = new AbortController()
    const animations = []
    const finish = 3650
    let frame, deadline, ready = false, dirty = true
    let elapsed = 0, previous = null
    let width, height
    function clearScene() {
      for (const animation of animations) animation.cancel()
      animations.length = 0
    }
    function close() {
      listeners.abort()
      clearTimeout(deadline)
      cancelAnimationFrame(frame)
      scene.remove()
      edition.inert = false
      document.documentElement.classList.remove('intro-playing')
      playing = false
      clearScene()
    }
    const animate = (node,frames,start,duration,easing='linear') => {
      const anim = node.animate(frames,{delay:start,duration,easing,fill:'both'})
      animations.push(anim)
      anim.pause()
      anim.currentTime = elapsed
    }

    function compose() {
      clearScene()
      const end = imprint.getBoundingClientRect()
      const w = scene.clientWidth, h = scene.clientHeight
      width = w
      height = h
      const middle = w / 2, cy = h / 2
      const r = Math.min(w,h) * .103
      const join = middle - r*.42
      const gap = Math.max(3, r * .085)
      const notch = `V${cy-r} h${r*.18} a${r},${r} 0 0 1 0,${2*r} H${join} V${h}`
      const wordSize = Math.min(w*.321, h*.68)
      const word = '<div class="word">'+[...title.querySelectorAll('.glyph')].map(g=>g.outerHTML).join('')+'</div>'
      scene.innerHTML = `
        <div class="paper"></div>
        <div class="sheet landing">${word}</div>
        <div class="sheet curtain">
          <svg class="pieces" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
            <rect width="100%" height="100%" fill="var(--minus)"/>
            <path d="M-10 -10 H${join} ${notch} v10 H-10Z" fill="var(--plus)"
              stroke="var(--paper)" stroke-width="${gap}" stroke-linejoin="round"/>
          </svg>
          <div class="mark positive"></div><div class="mark negative"></div>
          ${word}
        </div>`
      const find = selector => scene.querySelector(selector)
      const words = scene.querySelectorAll('.word')
      for (const item of words) item.style.fontSize=wordSize+'px'
      const letters=[...words[1].children]
      const boxes=letters.map((el,i)=>{
        const box=el.getBoundingClientRect()
        return {x:box.left+box.width/2,y:wordSize*[.39,.39,.50,.60][i]}
      })
      const x=middle-words[1].getBoundingClientRect().width/2
      const y=cy-wordSize/2
      const from = move(x,y)
      const ratio = end.width / words[1].getBoundingClientRect().width
      const to = move(end.left,end.top+(end.height-wordSize*ratio)/2,ratio)
      const mint = 'var(--plus)', rose = 'var(--minus)', ink = 'var(--night)'
      // Four beats: rise, draw back and assemble, hold the reversed word, then land.
      const flip=1780, lift=2190, fly=975
      const reverse = (node,color) => animate(node,[{color:ink},{color}],flip,1)
      const portrait = w < h*.85
      const spread = portrait ? [[.228,.207],[.284,.776],[.707,.218],[.767,.772]]
                              : [[.164,.234],[.311,.746],[.681,.219],[.836,.744]]
      const size = Math.min(w*.414,h*.438)/wordSize
      const recoil='cubic-bezier(.24,.75,.27,1)'
      const gather='cubic-bezier(.71,.015,.16,1)'
      const tilt=[-7,6,-6,7]
      for (const [i,letter] of letters.entries()) {
        const [px,py]=spread[i]
        const dx=px*w-x-boxes[i].x, dy=py*h-y-boxes[i].y
        letter.style.transformOrigin=(boxes[i].x-letter.offsetLeft)+'px '+boxes[i].y+'px'
        const edge=wordSize*(i===3?-.035:.19)
        letter.style.clipPath=`inset(-20% -55% ${edge}px)`
        animate(letter.firstElementChild,[
          {transform:'translateY(128%)',easing:'cubic-bezier(.21,.72,.22,1)'},
          {transform:'translateY(-3.5%)',offset:.79,easing:recoil},
          {transform:'translateY(0)'}
        ],90+i*108,770)
        const angle=tilt[i]
        const turn=(x,y,k,angle)=>move(x,y,k)+' rotate('+angle+'deg)'
        animate(letter,[
          {transform:turn(dx,dy,size,angle),easing:'ease-in-out'},
          {transform:turn(dx,dy+(py<.5?-1:1)*h*.012,size*.96,angle*1.45),offset:.24,easing:gather},
          {transform:turn(0,0,1,0)}
        ],845+i*26,1040)
        reverse(letter,i<2?mint:rose)
      }
      animate(find('.pieces'),[{opacity:1},{opacity:0}],flip,1)
      for(const [i,mark] of [...scene.querySelectorAll('.mark')].entries()){
        const sign=i===0?1:-1
        const home=move(w*.185*sign,0,1.38)
        const side=move(-w*.014*sign,0,.96)
        animate(mark,[
          {transform:home},
          {transform:home,offset:.29,easing:ease},
          {transform:move(w*.125*sign,0,0)+' rotate(90deg)',offset:.445},
          {transform:move(0,0,0)+' rotate(-80deg)',offset:.625,easing:recoil},
          {transform:side,offset:.79},
          {transform:side,offset:.865,easing:ease},
          {transform:move(-w*.1*sign,0,0)+' rotate(90deg)'}
        ],0,2450)
        reverse(mark,i===0?mint:rose)
      }

      // Expand from the centre before the word contracts into the actual headline.
      // Two synchronised copies change ink at the edge of the moving sheet.
      const peak=1.106
      const open=move(middle+(x-middle)*peak,cy+(y-cy)*peak,peak)
      for (const item of words) animate(item,[
        {transform:from,easing:'cubic-bezier(.34,0,.37,1)'},
        {transform:open,offset:.24,easing:'cubic-bezier(.67,0,.14,1)'},
        {transform:to}
      ],lift,fly)
      animate(find('.curtain'),[
        {clipPath:'inset(0 0 0% 0)'},{clipPath:'inset(0 0 100% 0)'}
      ],lift+130,810,ease)
      animate(find('.paper'),[{opacity:1},{opacity:0}],lift+563,300)
      const land=lift+fly
      animate(title,[{opacity:0},{opacity:1}],land,105)
      animate(find('.landing'),[{opacity:1},{opacity:0}],land+30,90)
      const reveal=(node,delay,distance)=>animate(node,[
        {opacity:0,translate:'0 '+distance+'px'},{opacity:1,translate:'0 0'}
      ],delay,finish-delay,settle)
      animate(hero.querySelector('.art'),[
        {opacity:0,translate:'8% 22%',rotate:'8deg',scale:'.82',easing:'cubic-bezier(.18,.72,.23,1)'},
        {opacity:1,translate:'0 -1.7%',rotate:'-1.3deg',scale:'1.016',offset:.73,easing:recoil},
        {opacity:1,translate:'0 0',rotate:'0deg',scale:'1'}
      ],2775,840)
      reveal(hero.querySelector('.pitch p'),2950,44)
      reveal(hero.querySelector('.options'),3020,38)
      reveal(hero.closest('main').previousElementSibling,2920,28)
      reveal(hero.querySelector('h1'),3010,23)
    }

    function tick(now) {
      if (document.hidden || listeners.signal.aborted) return
      try {
        // Never charge an unpainted interval (tab switch or main-thread stall).
        if (previous !== null) elapsed += Math.min(64, now - previous)
        previous = now
        if (elapsed >= finish) return close()
        if (dirty && (width !== scene.clientWidth || height !== scene.clientHeight)) compose()
        dirty = false
        for (const anim of animations) anim.currentTime = elapsed
        frame = requestAnimationFrame(tick)
      } catch (err) {
        close()
        console.warn('Alog intro',err)
      }
    }
    function sync() {
      cancelAnimationFrame(frame)
      if (!ready || listeners.signal.aborted) return
      clearTimeout(deadline)
      previous = null
      if (document.hidden) return
      deadline = setTimeout(close, 9000)
      frame = requestAnimationFrame(tick)
    }
    function start() {
      if (ready || listeners.signal.aborted) return
      ready = true
      dirty = true
      sync()
    }
    playing = true
    try {
      const options = {signal:listeners.signal}
      document.documentElement.classList.add('intro-playing')
      edition.inert = true
      document.body.append(scene)
      compose()
      // Root overflow handles native scrolling. Keep the site's wheel and
      // PageDown easing from accumulating a destination behind the curtain.
      window.addEventListener('wheel',event=>{
        if (!event.ctrlKey && !event.metaKey) event.preventDefault()
      },{...options,capture:true,passive:false})
      window.addEventListener('keydown',event=>{
        if (!event.metaKey && !event.ctrlKey && !event.altKey &&
            [' ','PageUp','PageDown','Home','End','ArrowUp','ArrowDown'].includes(event.key))
          event.preventDefault()
      },{...options,capture:true})
      window.addEventListener('resize',()=>{ dirty = true },options)
      window.addEventListener('pagehide',close,options)
      window.addEventListener('hashchange',close,options)
      reduce.addEventListener('change',close,options)
      document.addEventListener('visibilitychange',sync,options)
      // Wait for first-screen images and type, never for the lazy demos.
      // Broken or stalled media must not trap the reader behind the intro.
      deadline = setTimeout(start, 1800)
      const images = edition.querySelectorAll('header img, .hero img')
      Promise.allSettled([document.fonts?.ready, ...Array.from(images,img=>img.decode())]).then(start)
    } catch (err) {
      close()
      console.warn('Alog intro',err)
    }
  }


  for (const logo of document.querySelectorAll('header .logo')){
    logo.title=logo.closest('[lang]').lang==='en'?'Replay intro':'重播进场'
    logo.addEventListener('click',event=>{
      if (scrollY>1 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      enter()
    })
  }
  const root = document.documentElement
  const pending = root.classList.contains('intro-pending')
  root.classList.remove('intro-pending')
  if (pending && !location.hash) enter()
})()

;(() => {
  for (const section of document.querySelectorAll('.install')) {
    const copy = section.querySelector('.copy-install')
    const prompt = section.querySelector('.setup-prompt')
    const label = copy.querySelector('span')
    const original = label.textContent
    let reset
    copy.hidden = false
    copy.onclick = async () => {
      clearTimeout(reset)
      try {
        await navigator.clipboard.writeText(prompt.textContent.trim())
        label.textContent = copy.dataset.success
      } catch {
        const selection = window.getSelection()
        const range = document.createRange()
        range.selectNodeContents(prompt)
        selection.removeAllRanges()
        selection.addRange(range)
        label.textContent = copy.dataset.manual
      }
      reset = setTimeout(() => { label.textContent = original }, 3000)
    }

    const manual = section.querySelector('.manual-install')
    const bar = manual.querySelector('.platform-switch')
    const panels = [...manual.querySelectorAll('.setup-panel')]
    const switches = panels.map(panel => {
      const button = document.createElement('button')
      button.type = 'button'
      button.textContent = panel.dataset.platform
      button.setAttribute('aria-controls', panel.id)
      button.onclick = () => select(panel)
      bar.append(button)
      return button
    })
    function select(panel) {
      panels.forEach((item, index) => {
        // Keep the tallest guide in the layout without exposing inactive links.
        item.toggleAttribute('inert', item !== panel)
        switches[index].setAttribute('aria-pressed', String(item === panel))
      })
    }
    select(panels[0])
    bar.hidden = false
  }
})()

;(() => {
  // Without native modals the guide stays readable below the walkthrough.
  if (typeof HTMLDialogElement === 'undefined' || !HTMLDialogElement.prototype.showModal) return
  for (const trigger of document.querySelectorAll('.command-more')) {
    const sheet = trigger.closest('.guide').querySelector('.command-sheet')
    const close = sheet.querySelector('.command-close')
    const dialog = document.createElement('dialog')
    dialog.id = trigger.getAttribute('aria-controls')
    dialog.className = 'command-dialog'
    dialog.setAttribute('aria-labelledby', sheet.querySelector('h3').id)
    dialog.append(sheet)
    trigger.closest('.edition').append(dialog)
    close.hidden = trigger.hidden = false

    trigger.addEventListener('click', () => {
      dialog.showModal()
      dialog.scrollTop = 0
    })
    close.addEventListener('click', () => dialog.close())
    // A drag from the text onto the backdrop is not an outside click.
    let outside = false
    dialog.addEventListener('pointerdown', event => { outside = event.target === dialog })
    dialog.addEventListener('click', event => {
      if (outside && event.target === dialog) dialog.close()
    })
    dialog.addEventListener('close', () => {
      outside = false
      trigger.focus({preventScroll:true})
    })
  }
})()

;(() => {
  const calm=matchMedia('(prefers-reduced-motion: reduce)')
  const phone=matchMedia('(max-width:45em)')
  const wide=matchMedia('(min-width:52.25em) and (min-height:32.001em)')
  const desktop=matchMedia('(min-width:52.25em) and (min-height:38.125em)')
  const mouse=matchMedia('(min-width:52.25em) and (pointer:fine) and (hover:hover)')
  const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x))
  const sets=[]
  for (const root of document.querySelectorAll('.edition')) {
    const q=selector=>root.querySelector(selector)
    const examples=q('.examples'), hero=q('.hero'), motto=q('.motto')
    const prefix=root.id==='en-top'?'en-':''
    examples.id=prefix+'cases'
    motto.id=prefix+'motto'
    // The two paths and symbols use the original logo geometry.
    const tile=(view,fill,d,s)=>`<svg class="tile" aria-hidden="true" viewBox="${view}" fill="${fill}"><path d="${d}"/><path d="${s}" fill="none" stroke="var(--ink)" stroke-width="5" stroke-linecap="round"/></svg>`
    motto.insertAdjacentHTML('afterbegin',tile('17 23 38 49','#b7e5d1','M20 23 H43 Q46 23 46 26 V42 H48 C52 42 55 45 55 49 C55 53 52 56 48 56 H46 V69 Q46 72 43 72 H20 Q17 72 17 69 V26 Q17 23 20 23 Z','M32.5 39V56M24 47.5H41'))
    motto.insertAdjacentHTML('beforeend',tile('54 29 29 49','#f5bcc4','M57 29 H80 Q83 29 83 32 V75 Q83 78 80 78 H57 Q54 78 54 75 V61 C59 59 62 55 62 49 C62 43 59 39 54 37 V32 Q54 29 57 29 Z','M66.5 51H76.75'))
    const title=q('.examples h2')
    const body=document.createElement('span')
    body.className='scene-heading'
    body.append(...title.childNodes)
    title.append(body)
    title.insertAdjacentHTML('beforeend',`<i class="thread" aria-hidden="true"><svg viewBox="0 0 400 86" fill="none" overflow="visible"><path d="M0 40C78 85 152 8 135 12S135 102 237 53S317 22 394 37" stroke="#fcfaf45c" stroke-width="1.4" stroke-dasharray="3 6" stroke-linecap="round"/><path class="spark" fill="#f6bec4" d="M0 -13Q1 -1 11 0Q1 1 0 13Q-1 1 -11 0Q-1 -1 0 -13Z"/></svg></i>`)
    const sections=[hero,examples,q('.story'),q('.demo'),motto,q('.install')]
    // Keep section IDs and live controls on the original nodes. The outer
    // box supplies travel while the section itself stays in view.
    const tracks=['hero','demo','motto','install'].map(name=>{
      const panel=q('.'+name)
      const track=document.createElement('div')
      track.className='page-track '+name+'-track'
      panel.before(track)
      track.append(panel)
      return {track,panel}
    })
    const rows=[...examples.querySelectorAll('li')].map(li=>{
      const panel=document.createElement('div')
      panel.className='scene-panel'
      panel.append(...li.childNodes)
      li.append(panel)
      return {li,panel,art:li.querySelector('svg'),number:li.querySelector('.scene-index'),text:li.querySelector('h3')}
    })
    examples.classList.add('staged')
    const trace=q('.thread path')
    sets.push({root,sections,tracks,rows,trace,spark:q('.spark'),length:trace.getTotalLength(),prose:q('.prose'),
      paragraphs:[...root.querySelectorAll('.story .prose p')],
      head:body,art:q('.hero .art'),pitch:q('.pitch'),storyHead:q('.story > div'),storyArt:q('.story img'),
      demo:q('.demo .wrap'),tiles:motto.querySelectorAll('.tile'),saying:q('.motto .wrap'),install:q('.install .section-title')})
  }

  // Subtract the actual pinned title, including wrapping after text-size or language changes.
  function measureHead(heading){
    const pinned=matchMedia('(max-width:52.249em) and (min-height:38.125em)').matches
    const height=heading.offsetHeight
    heading.parentElement.style.setProperty('--pinned',height+'px')
    heading.parentElement.classList.toggle('read-through',pinned&&height>innerHeight*.44)
  }
  function measureStory(heading){
    const story=heading.parentElement
    if(!phone.matches||!heading.offsetWidth){
      story.classList.remove('pinned')
      return
    }
    const prose=heading.nextElementSibling
    const title=heading.getBoundingClientRect().height
    const last=prose.lastElementChild.getBoundingClientRect().height
    story.style.setProperty('--story-heading',title+'px')
    story.style.setProperty('--story-last',last+'px')
    // If the title or final paragraph is too tall, keep every line reachable.
    const pin=title<innerHeight*.44 && title+last+32<=innerHeight
    story.classList.toggle('pinned',pin)
    if(pin)story.style.setProperty('--story-body',prose.getBoundingClientRect().height+'px')
  }
  // A tall translation or larger type must scroll through without a pause.
  function measurePanel(panel){
    const track=panel.parentElement
    const room=track.classList.contains('page-track')?innerHeight:parseFloat(getComputedStyle(panel).minHeight)
    track.classList.toggle('fits',panel.offsetHeight>0 && panel.offsetHeight<=room+1)
  }
  const observer=new ResizeObserver(entries=>{
    const stories=new Set()
    for(const {target} of entries){
      const story=target.closest('.story')
      if(story)stories.add(story)
      else if(target.matches('h2')){
        if(target.offsetWidth)measureHead(target)
      }else measurePanel(target)
    }
    for(const story of stories)measureStory(story.firstElementChild)
    nudge()
  })
  for (const {root,head,storyHead,prose,rows,tracks} of sets){
    // The bilingual preview reveals the target language before following its fragment.
    root.addEventListener('editionchange',switchPage)
    observer.observe(head.parentElement)
    observer.observe(storyHead)
    observer.observe(prose)
    observer.observe(prose.lastElementChild)
    for(const {panel} of [...rows,...tracks])observer.observe(panel)
  }
  // Art follows the real viewport through a damped spring. Prose stays on the page.
  let page,raf=0,last=0,y=scrollY,displacement=0,speed=0,goal=0,time=0,glide=0
  function nudge(){ if(!raf)raf=requestAnimationFrame(paint) }
  function switchPage(){
    page=sets.find(s=>!s.root.hidden)
    if(page){
      measureHead(page.head.parentElement)
      measureStory(page.storyHead)
      for(const {panel} of [...page.rows,...page.tracks])measurePanel(panel)
    }
    displacement=speed=0
    y=scrollY
    nudge()
  }
  const pose=(el,dy,deg=0,k=1,dx=0)=>{
    const s=`translate3d(${dx.toFixed(2)}px,${dy.toFixed(2)}px,0) rotate(${deg.toFixed(2)}deg) scale(${k.toFixed(4)})`
    if(el._pose!==s){el._pose=s;el.style.transform=s}
  }
  // Measure the moving text rather than counting the hold as reading time.
  function focusStory(rect,h) {
    if(rect.bottom<0 || rect.top>=h)return
    const {paragraphs,prose,storyHead}=page
    const pinned=phone.matches && prose.parentElement.classList.contains('pinned')
    const reading=pinned?prose.getBoundingClientRect():rect
    const progress=clamp(-reading.top/Math.max(1,reading.height-h))
    if(desktop.matches){
      const value=progress.toFixed(6)
      if(prose.style.getPropertyValue('--read-progress')!==value)
        prose.style.setProperty('--read-progress',value)
    }
    const boxes=paragraphs.map(p=>p.getBoundingClientRect())
    const centre=(h+(pinned?storyHead.offsetHeight:0))/2
    const lift=phone.matches?Math.max(0,centre-(boxes[0].top-reading.top)):0
    const line=centre-lift*(1-progress), radius=clamp(h*.03,16,26)
    let remaining=1
    for(const [i,box] of boxes.entries()){
      const next=boxes[i+1]
      const boundary=next?(box.bottom+next.top)/2:Infinity
      const k=clamp(.5+(line-boundary)/(2*radius))
      const passed=k*k*(3-2*k)
      const amount=Math.round(100*(remaining-passed))+'%'
      remaining=passed
      if(paragraphs[i].style.getPropertyValue('--focus')!==amount)
        paragraphs[i].style.setProperty('--focus',amount)
    }
  }
  function paint(t) {
    raf=0
    const dt=clamp((t-last)/1000,.001,.035)
    last=t
    if(!page)return
    const {sections,rows,trace,length,spark,head,art,pitch,storyHead,storyArt,demo,tiles,saying,install}=page
    const h=innerHeight
    const rects=sections.map(el=>el.getBoundingClientRect())
    const mottoTrack=sections[4].parentElement.getBoundingClientRect()
    const resting=desktop.matches
    const movement=rect=>clamp(Math.abs(rect.top)/(h*.18))
    const inScenes=rects[1].top<h && rects[1].bottom>0
    const rowMotion=resting&&inScenes?rows.map(({panel})=>movement(panel.getBoundingClientRect())):null
    const top=scrollY
    displacement=clamp(displacement+top-y,-155,155)
    y=top
    if(calm.matches){
      for(const e of page.root.querySelectorAll('[style]')){
        if(e._pose){e.style.removeProperty('transform');delete e._pose}
      }
      spark.setAttribute('transform','translate(0 40)')
      return
    }
    focusStory(rects[2],h)
    // Analytic underdamped spring, independent of screen refresh rate.
    const drag=14, frequency=8.5
    const c=Math.cos(frequency*dt),s=Math.sin(frequency*dt),decay=Math.exp(-drag*dt)
    const a=(speed+drag*displacement)/frequency
    speed=decay*(c*speed-s*(frequency*displacement+drag*a))
    displacement=decay*(c*displacement+s*a)
    if(Math.abs(displacement)+Math.abs(speed)*.03>.09)nudge()
    else displacement=speed=0
    const v=displacement
    const progress=clamp(-rects[1].top/Math.max(1,rects[1].height-h))
    const pos=trace.getPointAtLength(length*progress)
    spark.setAttribute('transform',`translate(${pos.x} ${pos.y}) rotate(${progress*180})`)
    const exit=clamp((resting?-rects[0].top:top)/h)
    // Keep the pitch and its real landing point stationary during the opening.
    if (!document.querySelector('.alog-intro') && rects[0].bottom>-h){
      const drift=resting?v*movement(rects[0]):v
      pose(art,exit*h*.18+drift*.27,exit*7+drift*.029,1-exit*.11)
      pose(pitch,exit*h*.057,0,1-exit*.042)
    }
    const show=(rect)=>clamp((rect.top-h*.25)/(h*.68))
    const isWide=wide.matches
    const headingDrift=resting?clamp(Math.max(rects[1].top,h-rects[1].bottom)/(h*.18)):1
    pose(head,isWide?show(rects[1])*92+v*.044*headingDrift:0)
    // Phone panels travel with native scrolling. Only the star traces progress.
    const sway=phone.matches?0:clamp(v/110,-1,1)
    const band=isWide?1:.56
    for(const [i,row] of rows.entries()){
      const swing=sway*(rowMotion?rowMotion[i]:1)
      const amount=Math.abs(swing)
      const sign=i%2?1:-1
      pose(row.art,-amount*band*42,sign*swing*band*22,1-amount*band*.15,swing*band*25)
      if(isWide){
        pose(row.number,swing*14,0,1-amount*.1,-swing*12)
        pose(row.text,swing*7)
      }else{
        pose(row.number,0)
        pose(row.text,0)
      }
    }
    const entryRoom=phone.matches?clamp((h/2-storyHead.offsetHeight)/4,0,37.5):75
    pose(storyHead,show(rects[2])*entryRoom)
    pose(storyArt,v*.17,v*.10)
    const entry=show(rects[3])
    pose(demo,entry*62,0,1-entry*.114)
    const phase=clamp((rects[4].top+rects[4].height/2-h/2)/h,-1,1)
    // Hold at full size for 60% of the pause. The last 40% keeps the
    // original 20svh / 36svh exit while the quote is still pinned.
    const still=(mottoTrack.height-rects[4].height)*.6
    const trackPhase=(mottoTrack.top+still+(rects[4].height-h)/2)/h
    const tilePhase=mottoTrack.height ? clamp(Math.min(phase,trackPhase),-1,1) : phase
    const distance=Math.abs(tilePhase)
    const travel=distance*distance*(3-2*distance)
    const reach=Math.min(innerWidth*.37,h*.3)
    // Ease the upper piece off the sticky edge as scrolling resumes.
    const leaving=Math.max(0,-phase)
    const release=h*leaving/(1+18*leaving)
    for(const [i,node] of tiles.entries()){
      const sign=i===0?-1:1
      // Only the late-arriving lower piece needs a shorter entrance.
      // Both pieces shrink together over the full exit.
      const span=i===1 && tilePhase>0 ? .14 : .6
      const t=distance/(distance+span*(1-distance))
      const scale=1-.56*t*t*(3-2*t)
      const dy=sign*travel*102+(i===0 ? release : 0)
      pose(node,dy,Math.sign(tilePhase)*sign*travel*37,scale,sign*travel*reach)
    }
    pose(saying,phase*60,0,1-.23*phase*phase)
    pose(install,show(rects[5])*78)
  }
  function sceneInset(){
    const title=page.head.parentElement
    return !wide.matches && getComputedStyle(title).position==='sticky'?title.offsetHeight:0
  }
  const pageTop=node=>node.getBoundingClientRect().top+scrollY
  // Only explicit Page Up / Page Down commands use section boundaries.
  function sceneEdges(){
    const {sections,rows}=page
    const inset=sceneInset()
    return [pageTop(sections[1]),...rows.slice(1).map(({li})=>pageTop(li)-inset),pageTop(sections[2])]
  }
  function stops(){
    const end=document.documentElement.scrollHeight-innerHeight
    const later=page.tracks.slice(1).map(({track,panel})=>pageTop(track.offsetHeight?track:panel))
    return [0,...sceneEdges(),...later,end].map(t=>Math.min(end,t))
  }
  // Page Up / Down should still turn one page when a scene has a longer hold.
  function readingDistance(from,to){
    const start=Math.min(from,to),end=Math.max(from,to),inset=sceneInset()
    let distance=end-start
    function subtractHold(track,panel,offset){
      if(!track.classList.contains('fits')||!track.offsetHeight)return
      const top=pageTop(track)-offset
      const hold=track.offsetHeight-panel.offsetHeight
      distance-=Math.max(0,Math.min(end,top+hold)-Math.max(start,top))
    }
    for(const {li,panel} of page.rows)subtractHold(li,panel,inset)
    for(const {track,panel} of page.tracks)subtractHold(track,panel,0)
    return distance
  }
  let wheelFrame=0, target=0, previous=0, tau=0, impulse=0
  function cancel(){
    cancelAnimationFrame(wheelFrame)
    cancelAnimationFrame(glide)
    wheelFrame=glide=0
  }
  function coast(t) {
    const dt=clamp(t-previous,1,42)
    previous=t
    const diff=target-scrollY
    // Retain the full wheel distance, with a heavier onset and a short braking tail.
    const brake=clamp((t-impulse-55)/145)
    const advance=diff*(1-Math.exp(-dt/(tau*(1-.4*brake))))
    const next=Math.abs(diff)<1.2 ? target : scrollY+Math.sign(diff)*Math.max(1,Math.abs(advance))
    const before=scrollY
    scrollTo({top:Math.round(next),behavior:'instant'})
    if(Math.abs(scrollY-before)<.01){wheelFrame=0;return}
    wheelFrame=Math.abs(target-scrollY)>.75 && Math.abs(diff)>1.2 ? requestAnimationFrame(coast) : 0
  }
  // Touch uses the browser's own scrolling and inertia. A desktop wheel
  // eases only the distance requested, without choosing another destination.
  function wheel(e){
    if(calm.matches||!e.cancelable||e.defaultPrevented||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||
       !e.deltaY||Math.abs(e.deltaX)>Math.abs(e.deltaY)||document.querySelector('dialog[open]')||
       e.target.closest?.('textarea,select,[contenteditable],[data-native-scroll]')){
      cancel()
      return
    }
    const step=e.deltaY*(e.deltaMode===1?18:e.deltaMode===2?innerHeight:1)
    const limit=document.documentElement.scrollHeight-innerHeight
    if((scrollY<=0&&step<0)||(scrollY>=limit&&step>0)){cancel();return}
    e.preventDefault()
    cancelAnimationFrame(glide)
    glide=0
    if(!wheelFrame || (target-scrollY)*step<0)target=scrollY
    if(!wheelFrame)previous=performance.now()-10
    target=clamp(target+step,0,limit)
    impulse=performance.now()
    tau=Math.abs(step)>=60?150:82
    if(!wheelFrame)wheelFrame=requestAnimationFrame(coast)
  }
  function bindWheel(){
    cancel()
    window.removeEventListener('wheel',wheel)
    window.removeEventListener('wheel',cancel)
    if(mouse.matches && !calm.matches)window.addEventListener('wheel',wheel,{passive:false})
    else window.addEventListener('wheel',cancel,{passive:true})
  }
  mouse.addEventListener('change',bindWheel)
  bindWheel()
  function go(dest){
    cancel()
    const start=scrollY
    goal=dest
    if(calm.matches){scrollTo({top:dest,behavior:'instant'});return}
    time=performance.now()
    const frame=t=>{
      const f=clamp((t-time)/910)
      const k=f*f*f*(10+f*(-15+6*f))
      scrollTo({top:start+(dest-start)*k,behavior:'instant'})
      if(f<1)glide=requestAnimationFrame(frame)
      else glide=0
    }
    glide=requestAnimationFrame(frame)
  }
  window.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.altKey||e.ctrlKey||e.shiftKey||e.metaKey||document.querySelector('dialog[open]')||e.target.isContentEditable)return
    if(!['PageUp','PageDown'].includes(e.key)){cancel();return}
    const sign=e.key==='PageDown'?1:-1
    const here=glide?goal:scrollY
    const list=stops()
    const next=(sign>0?list:list.reverse()).find(n=>(n-here)*sign>2)
    if(next===undefined)return
    e.preventDefault()
    go(readingDistance(here,next)>innerHeight*1.04?here+sign*innerHeight*.85:next)
  })
  for(const name of ['pointerdown','touchstart','hashchange','pagehide','blur'])window.addEventListener(name,cancel,{passive:true})
  window.addEventListener('scroll',nudge,{passive:true})
  window.addEventListener('resize',()=>{cancel();switchPage()})
  window.addEventListener('hashchange',switchPage)
  calm.addEventListener('change',()=>{bindWheel();switchPage()})
  switchPage()
})()
