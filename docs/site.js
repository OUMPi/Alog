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
const language = get('lang')
const otherPage = language.href
function localizeLink() {
  language.href = otherPage + location.hash
}
localizeLink()
window.addEventListener('hashchange', localizeLink)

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
