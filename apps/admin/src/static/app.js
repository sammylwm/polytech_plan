const tg = window.Telegram?.WebApp
tg?.ready()
tg?.expand()
const $ = selector => document.querySelector(selector)
const names = {users:'Пользователи', deadlines:'Дедлайны', week_schedules:'Расписание', owner_subjects:'Предметы'}
let table = 'users', page = 0, query = '', tab = 'base', ticket = '', revision = 0
const notice = text => $('#notice').textContent = text
function node(tag, value) {
  const el = document.createElement(tag)
  el.textContent = value
  return el
}
async function api(path, method='GET', body, headers={}) {
  if (!tg?.initData) throw Error('Открой панель из личного чата с ботом')
  const response = await fetch('./api/' + path, {method, body, cache:'no-store',
    headers:{'X-Telegram-Init-Data':tg.initData, ...headers}})
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Ошибка запроса ' + response.status)
  return data
}
for (const [key,label] of Object.entries(names)) {
  const button = node('button',label)
  button.append(node('strong','…'))
  button.onclick = () => {
    table = key
    page = 0
    query = $('form input').value = ''
    $('select').value = key
    refresh()
  }
  button.dataset.table = key
  $('#cards').append(button)
  $('select').add(new Option(label,key))
}
function record(row) {
  const item = node('details','')
  const summary = node('summary',row.fio || row.subject || row.owner || row.tg_uid)
  summary.append(node('small',[row.group,row.date,row.kind,row.week_start,'#'+row.id].filter(Boolean).join(' · ')))
  const list = node('dl','')
  for (const [key,value] of Object.entries(row)) {
    list.append(node('dt',key),node('dd',typeof value==='object' ? JSON.stringify(value,null,2) : String(value)))
  }
  item.append(summary,list)
  return item
}
async function refresh() {
  const current = ++revision
  notice('')
  $('#status').className = ''
  $('#status').textContent = 'Обновление…'
  try {
    if (tab==='mail') {
      await progress()
      if (current!==revision) return
    } else if (tab==='log') {
      const events = await api('errors')
      if (current!==revision) return
      $('#events').replaceChildren(...events.map(item => {
        const el = node('div','')
        el.className = 'event'
        el.append(node('b',item.source+' · '+item.error),node('small',new Date(item.time).toLocaleString('ru')))
        return el
      }))
      if (!events.length) $('#events').textContent = 'Ошибок пока нет'
    } else {
      $('#rows').replaceChildren()
      $('#prev').disabled = $('#next').disabled = true
      $('#page').textContent = ''
      for (const card of $('#cards').children) card.classList.toggle('selected',table===card.dataset.table)
      const [counts,data] = await Promise.all([api('counts'),tab==='base' && api('rows/'+table+'?'+new URLSearchParams({page,q:query}))])
      if (current!==revision) return
      for (const card of $('#cards').children) card.lastChild.textContent = counts[card.dataset.table].toLocaleString('ru')
      if (data) {
        $('#rows').replaceChildren(...data.rows.map(record))
        if (!data.rows.length) $('#rows').textContent = 'Записей нет'
        $('#page').textContent = 'Страница '+(page+1)
        $('#prev').disabled = page===0
        $('#next').disabled = !data.more
      }
    }
    $('#status').className = 'ok'
    $('#status').textContent = (['log','mail'].includes(tab)?'Redis':'API и PostgreSQL')+' · '+new Date().toLocaleTimeString('ru')
  } catch (e) {
    if (current===revision) {
      $('#status').textContent = 'Нет свежих данных'
      notice(e.message)
    }
  }
}
for (const button of $('nav').children) button.onclick = () => {
  tab = button.dataset.tab
  for (const other of $('nav').children) {
    other.classList.toggle('selected',other===button)
    $('#'+other.dataset.tab).hidden = other!==button
  }
  refresh()
}
$('#refresh').onclick = refresh
$('form').onsubmit = e => {e.preventDefault(); page=0; query=$('form input').value.trim(); refresh()}
$('#prev').onclick = () => {page--; refresh()}
$('#next').onclick = () => {page++; refresh()}
function reset() {
  ticket=''
  $('#preview').hidden=true
  $('#file').value=''
}
$('#cancel').onclick = reset
async function action(work) {
  const controls = document.querySelectorAll('#mail button,#mail textarea,#files button,#files input,#files select,nav button,#refresh')
  controls.forEach(el=>el.disabled=true)
  notice('Подожди…')
  try { await work() } catch(e) {notice(e.message)}
  finally {controls.forEach(el=>el.disabled=false)}
}
$('#export').onclick = () => action(async () => {
  const data=await api('export/'+$('select').value,'POST')
  notice('Файл отправлен в чат. Записей - '+data.sent)
})
$('#file').onchange = () => action(async () => {
  const file=$('#file').files[0]
  reset()
  if (!file || file.size>33555456) throw Error('Выбери JSON общего бэкапа или одной таблицы')
  const data=await api('preview','POST',file)
  ticket=data.ticket
  const all = data.table === 'all'
  $('#sample-label').textContent = all ? 'Количество записей по таблицам' : 'Первая запись'
  $('#preview h3').textContent=(all ? 'Общий бэкап' : names[data.table])+' · записей для добавления - '+data.count
  $('pre').textContent=JSON.stringify(data.sample,null,2)
  $('#preview').hidden=false
  notice('Подтверждение действует 2 минуты')
})
$('#confirm').onclick = () => action(async () => {
  const key=ticket
  reset()
  const data=await api('import','POST',undefined,{'X-Ticket':key})
  notice('Добавлено записей - '+data.added)
})
let draftKey = '', timer
const input = $('textarea')
input.oninput = () => $('#length').textContent = input.value.length+' / 4096'
function edit() {
  draftKey = ''
  $('#draft').hidden = true
  $('#editor').hidden = false
  notice('')
}
async function progress() {
  clearTimeout(timer)
  const data = await api('broadcast')
  $('#phase').textContent = data.active ? 'Рассылка идёт' : 'Последняя рассылка'
  $('#results').textContent = data.total
    ? 'Получателей - '+data.total+' · Отправлено - '+data.sent+' · Ошибок - '+data.failed
    : 'Рассылок пока нет'
  if (data.active && tab==='mail') {
    timer = setTimeout(() => {
      if (tab==='mail') progress().catch(e => notice(e.message))
    },3000)
  }
}
$('#edit').onclick = edit
$('#prepare').onclick = () => action(async () => {
  const data = await api('broadcast/preview','POST',input.value)
  draftKey = data.ticket
  $('#editor').hidden = true
  $('#draft').hidden = false
  $('#message').textContent = data.text
  $('#publish').textContent = 'Отправить всем ('+data.count+')'
  notice('Подтверждение действует 2 минуты')
})
$('#publish').onclick = () => action(async () => {
  const key = draftKey
  edit()
  const data = await api('broadcast','POST',undefined,{'X-Ticket':key})
  input.value = ''
  input.oninput()
  notice('В очереди на отправку - '+data.count)
  await progress()
})
refresh()
