const store = {
  get(key, fallback){ try{return JSON.parse(localStorage.getItem('birge_'+key)) ?? fallback}catch{return fallback} },
  set(key, value){try{localStorage.setItem('birge_'+key, JSON.stringify(value))}catch{}}
};

let foodItems = [], homeFoodItems = [];
let foodLoading = true, foodError = '', foodRequest = 0, foodFiltersReady = false;
// The FastAPI server is the source of truth for all three interactive sections.
let lostItems = [], skills = [], confessions = [];
// Authenticated user (JWT in localStorage); ownership is decided by the server.
let ME = null, TOKEN = null;
try { TOKEN = localStorage.getItem('birge_token'); } catch {}
const privatePages = new Set(['skills','confess','profile','orders','admin','academic','notifications']);
let afterLogin = null;
const fieldLabels = {
  name: 'Атауы', place: 'Орны', desc: 'Сипаттамасы', person: 'Есіміңіз',
  detail: 'Сипаттамасы', exchange: 'Алмасу дағдысы', text: 'Хабарлама'
};
async function api(path, options={}) {
  let response;
  const token = TOKEN;
  const method = (options.method||'GET').toUpperCase();
  const publicRead = /^\/(food|lost-items|restaurants|pickup-locations|health)(\/|\?|$)/.test(path);
  if (!token && !path.startsWith('/auth/') && (method !== 'GET' || !publicRead)) {
    openAuth();
    throw new Error('Алдымен жүйеге кіріңіз.');
  }
  try {
    response = await fetch(path, { ...options, headers: {...(options.body && !(options.body instanceof FormData) ? {'Content-Type':'application/json'} : {}),...(token ? {Authorization:'Bearer '+token} : {}),...(options.headers||{})} });
  } catch {
    throw new Error('Серверге қосылу мүмкін емес. FastAPI іске қосылғанын тексеріңіз.');
  }
  if (response.status===204) return null;
  const result = await response.json().catch(()=>null);
  if (token && token === TOKEN && !path.startsWith('/auth/login') &&
      (response.status===401 || (response.status===403 && result?.detail==='Inactive user'))) {
    const previous = $('.page.active')?.id.slice(5);
    setSession(null);
    if (privatePages.has(previous)) { afterLogin = previous; navigate('home'); }
    openAuth();
    $('#authError').textContent = 'Сессия аяқталды. Қайта кіріңіз.';
    throw new Error('Сессия аяқталды. Қайта кіріңіз.');
  }
  if (!response.ok) {
    const detail = result?.detail;
    const message = Array.isArray(detail)
      ? detail.map(error => `${fieldLabels[error.loc?.at(-1)] || error.loc?.at(-1) || 'Өріс'}: ${error.msg}`).join('; ')
      : typeof detail === 'string' ? detail : 'Қате: ' + response.status;
    const localized = {
      401: 'Email, пайдаланушы аты немесе құпиясөз қате.',
      429: 'Кіру әрекеті тым көп. Біраздан кейін қайта көріңіз.',
      500: 'Сервер қатесі. Қайта көріңіз.',
      503: 'Қызмет уақытша қолжетімсіз. Қайта көріңіз.'
    };
    const error = new Error(localized[response.status] || message);
    error.status = response.status;
    throw error;
  }
  if (result === null) {
    throw new Error('API жауабы дұрыс емес. Серверді тексеріңіз.');
  }
  return result;
}
async function loadBackend(){
    const token = TOKEN;
    const [lost, skillList, posts] = await Promise.allSettled([
      api('/lost-items'), token ? api('/skills') : [], token ? api('/confessions') : []
    ]);
    if (token !== TOKEN) return;
    if (lost.status === 'fulfilled') lostItems = lost.value.map(x=>({...x,date:'Жарияланды'}));
    if (skillList.status === 'fulfilled') skills = skillList.value.map(x=>({...x,initial:x.person?.[0]?.toUpperCase()||'?',tag:'COMMUNITY'}));
    if (posts.status === 'fulfilled') confessions = posts.value.map(x=>({...x,time:'Жарияланды'})).reverse();
    refresh();
    if (ME && $('.page.active')?.id === 'page-profile') renderProfile();
    for (const [result, selector] of [[lost,'#lostGrid'], [skillList,'#skillGrid'], [posts,'#confessFeed']]) {
      if (result.status !== 'rejected') continue;
      const retry = document.createElement('button');
      retry.className = 'outline-button';
      retry.textContent = 'Қайта жүктеу';
      retry.onclick = () => loadBackend();
      const status = document.createElement('p');
      status.className = 'empty-state';
      status.textContent = result.reason.message + ' ';
      status.append(retry);
      $(selector).replaceChildren(status);
    }
}
function showError(err){toast(err.message||'Сұрау орындалмады')}

let lostFilter='all', skillFilter='all';

let toastTimer;
function toast(msg){const t=$('#toast');clearTimeout(toastTimer);t.textContent=msg;t.classList.add('show');toastTimer=setTimeout(()=>t.classList.remove('show'),5000)}
function navigate(page){
 if(privatePages.has(page) && !ME){ afterLogin=page; setNavOpen(false); openAuth(); return; }
 if(page==='admin' && ME?.role!=='admin'){toast('Әкімші рұқсаты қажет.');return}
 $$('.page').forEach(p=>p.classList.toggle('active',p.id===`page-${page}`));
 $$('.nav-link').forEach(button=>{const active=button.dataset.page===page;button.classList.toggle('active',active);if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current')});
 setNavOpen(false);
 const labels={home:'Basty bet',food:'Däm',lost:'Lost & Found',skills:'SkillQos',confess:'Ishimde',orders:'Tapsyrystarym',profile:'Jeke paraqsha',admin:'Basqaru',academic:'Oqu',notifications:'Хабарламалар'};
 $('#crumbCurrent').textContent=labels[page]||'BIRGE';
 document.title=`${labels[page]||labels.home} · BIRGE — SDU кампус қауымдастығы`;
 const heading=$('h1',$('#page-'+page));
 if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true})}
 window.scrollTo({top:0,behavior:'instant'});
 document.dispatchEvent(new CustomEvent('birge:page',{detail:page}));
 if(page==='profile') renderProfile();
}
$$('[data-page]').forEach(b=>b.addEventListener('click',()=>navigate(b.dataset.page)));
$$('[data-go]').forEach(el=>el.addEventListener('click',()=>navigate(el.dataset.go)));

$('#themeToggle').addEventListener('click',()=>{document.body.classList.toggle('dark');store.set('dark',document.body.classList.contains('dark'))});
if(store.get('dark',false))document.body.classList.add('dark');
$('#todayDate').textContent=new Intl.DateTimeFormat('kk-KZ',{day:'numeric',month:'long'}).format(new Date())+' · SDU';

function renderFood(){
 const grid=$('#foodGrid');
 grid.setAttribute('aria-busy',String(foodLoading));
 renderHomeMenu();
 if(foodLoading){grid.innerHTML=Array.from({length:6},()=>'<div class="food-card skeleton" aria-label="Жүктелуде…"></div>').join('');return}
 if(foodError){grid.innerHTML=`<div class="empty-state" role="alert">${escapeHtml(foodError)}<p><button class="primary-button" id="retryFood">Қайта көру</button></p></div>`;$('#retryFood').onclick=()=>loadFood();return}
 const sort=$('#foodSort').value;
 const items=[...foodItems].sort((a,b)=>sort==='asc'?a.price-b.price:sort==='desc'?b.price-a.price:0);
 grid.innerHTML=items.length?items.map(x=>`<article class="food-card"><div class="food-cover"><img src="${escapeHtml(assetUrl(x.image_url))}" alt="${escapeHtml(x.image_alt)}" loading="lazy"><span>${foodPhotoLabel(x.image_kind)}</span></div><div class="food-body"><h3>${escapeHtml(x.name)}</h3>${x.description?`<p>${escapeHtml(x.description)}</p>`:''}<div class="food-meta"><span>${escapeHtml(x.canteen)}</span><b>${formatPrice(x.price)}</b></div><div class="food-meta"><span>${escapeHtml(x.category)}</span><span class="availability ${canOrderFood(x)?'':'unavailable'}">${canOrderFood(x)?'Қолда бар':'Қазір жоқ'}</span></div><div class="food-card-actions"><div data-food-cart-slot="${x.id}">${addFoodButton(x)}</div><button class="outline-button full" data-food-detail="${x.id}">Толығырақ ${icon('arrow-up-right')}</button></div></div></article>`).join(''):'<div class="empty-state">Тағам табылмады. Сүзгілерді тазалап көріңіз.</div>';
 $$('[data-food-detail]').forEach(button=>button.onclick=()=>showFoodDetail(Number(button.dataset.foodDetail)));
 imageFallbacks(grid);
}
const formatPrice=value=>new Intl.NumberFormat('kk-KZ').format(value)+' ₸';
function foodPhotoLabel(kind, detail=false){return kind==='placeholder'?'Фото жоқ':kind==='authentic'?'Мәзір фотосы':detail?'Үлгі фото · Асхананың нақты фотосы емес':'Үлгі фото'}
function assetUrl(url){return url}
function canOrderFood(item){return item.available && item.restaurant.is_active && (item.restaurant.fulfillment_type==='delivery' || item.pickup_locations.some(location=>location.is_active))}
function addFoodButton(item){
 const qty=typeof cartQuantity==='function'?cartQuantity(item.id):0;
 if(qty>0 && canOrderFood(item)){
  return `<div class="food-qty-control" aria-label="Себеттегі саны"><button class="outline-button" type="button" data-card-qty="-1" data-food-id="${item.id}" aria-label="Бір дана азайту">−</button><span>${qty} дана</span><button class="outline-button" type="button" data-card-qty="1" data-food-id="${item.id}" aria-label="Бір дана қосу" ${qty>=99?'disabled':''}>+</button></div>`;
 }
 return `<button class="primary-button full" type="button" data-add-food="${item.id}" ${canOrderFood(item)?'':'disabled'}>Себетке қосу</button>`;
}
function imageFallbacks(root){$$('img',root).forEach(img=>img.onerror=()=>{img.onerror=null;img.src=assetUrl('/static/images/food/placeholder.svg');img.alt='Фото қолжетімсіз';const cover=img.closest('.food-cover, .board-photo');const label=cover?.querySelector('span, small');if(label)label.textContent='Фото қолжетімсіз'})}
async function loadFood(initial=false){
 const request=++foodRequest;
 foodLoading=true;foodError='';renderFood();
 const params=new URLSearchParams();
 for(const [key,id] of [['search','foodSearch'],['canteen','foodCanteen'],['category','foodCategory']]){const value=$('#'+id).value.trim();if(value)params.set(key,value)}
 try{
  const items=await api('/food?'+params);
  if(request!==foodRequest)return;
  foodItems=items;
  if(initial||!homeFoodItems.length)homeFoodItems=items;
  if(initial||!foodFiltersReady){
   const allItems=params.size ? await api('/food') : items;
   if(request!==foodRequest)return;
   homeFoodItems=allItems;
   for(const [field,id] of [['canteen','foodCanteen'],['category','foodCategory']]){
    const select=$('#'+id), selected=select.value;
    select.innerHTML='<option value="">Барлығы</option>'+[...new Set(allItems.map(x=>x[field]))].map(value=>`<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join('');select.value=selected;
   }
   $('#foodCount').textContent=allItems.length;
   foodFiltersReady=true;
  }
 }catch(error){if(request===foodRequest)foodError=error.message}
 finally{if(request===foodRequest){foodLoading=false;renderFood()}}
}
let foodTimer;
$('#foodSearch').addEventListener('input',()=>{clearTimeout(foodTimer);foodRequest++;foodLoading=true;renderFood();foodTimer=setTimeout(()=>loadFood(),250)});
for(const id of ['foodCanteen','foodCategory'])$('#'+id).addEventListener('change',()=>loadFood());
$('#foodSort').addEventListener('change',renderFood);
$('#clearFoodFilters').onclick=()=>{clearTimeout(foodTimer);for(const id of ['foodSearch','foodCanteen','foodCategory','foodSort'])$('#'+id).value='';loadFood(true)};
async function showFoodDetail(id){
 try{const x=await api(`/food/${id}`);const locations=x.restaurant.fulfillment_type==='pickup'?x.pickup_locations.filter(l=>l.is_active).map(l=>`${l.name} (${l.floor}-қабат)`).join(', '):'Жеткізу · SDU University';openDetail(`<h2 id="detailTitle">${escapeHtml(x.name)}</h2><div class="food-cover detail-cover"><img src="${escapeHtml(assetUrl(x.image_url))}" alt="${escapeHtml(x.image_alt)}"><span>${foodPhotoLabel(x.image_kind,true)}</span></div>${x.description?`<p>${escapeHtml(x.description)}</p>`:''}<p>${escapeHtml(x.canteen)} · ${escapeHtml(x.category)}</p><p><b>${formatPrice(x.price)}</b> · ${canOrderFood(x)?'Қолда бар':'Қазір жоқ'}</p><p class="demo-note">${escapeHtml(locations || 'Алып кету орны көрсетілмеген')}</p><div data-food-cart-slot="${x.id}">${addFoodButton(x)}</div>${x.image_credit?`<p class="demo-note">${escapeHtml(x.image_credit)} · <a href="/static/images/food/ATTRIBUTION.md" target="_blank" rel="noopener">Дереккөз және лицензия</a></p>`:''}`)}catch(error){showError(error)}
}

function renderLost(){
 const q=$('#lostSearch').value.toLowerCase();
 const items=lostItems.filter(x=>(lostFilter==='all'||x.status===lostFilter)&&(x.name+' '+x.place+' '+x.desc).toLowerCase().includes(q));
 $('#lostGrid').innerHTML=items.length?items.map(x=>`<article class="listing-card"><div class="listing-cover">${x.images?.length?`<img src="${escapeHtml(assetUrl(x.images[0].url))}" alt="${escapeHtml(x.name)}" loading="lazy">`:'<small class="photo-placeholder">Фото жоқ</small>'}<span class="status-label ${x.status}">${x.resolved?'Аяқталды':x.status==='lost'?'Жоғалған':'Табылған'}</span></div><div class="listing-body"><h3>${escapeHtml(x.name)}</h3><p>${escapeHtml(x.desc)}</p><button class="outline-button full" data-lost-detail="${x.id}">Толығырақ · ${x.images?.length||0} фото</button><div class="listing-foot"><small>${icon('map-pin')} ${escapeHtml(x.place)} · ${escapeHtml(x.date)}</small>${!x.resolved&&ME&&x.owner_id===ME.id?`<button class="outline-button" data-contact="${x.id}">Аяқталды деп белгілеу</button>`:''}</div></div></article>`).join(''):'<div class="empty-state">Бұл бөлімде әзірге жарияланым жоқ.</div>';
 $$('[data-lost-detail]').forEach(button=>button.onclick=()=>showLostDetail(Number(button.dataset.lostDetail)));
 imageFallbacks($('#lostGrid'));
 $$('[data-contact]').forEach(b=>b.addEventListener('click',async()=>{
  const item=lostItems.find(x=>x.id===Number(b.dataset.contact));
  if(!item)return;
  if(!ME){openAuth();return}
  if(item.owner_id!==ME.id){toast('Бұл хабарландыруды тек иесі аяқтай алады.');return}
  if(!await askConfirm('Зат табылды / қайтарылды деп белгілеу керек пе?', 'Аяқталды деп белгілеу'))return;
  try{await api(`/lost-items/${item.id}/resolve`,{method:'POST'});await loadBackend();toast('Хабарландыру аяқталды')}catch(err){showError(err)}
}));
}
$('#lostSearch').addEventListener('input',renderLost);
$$('#lostFilters button').forEach(b=>b.addEventListener('click',()=>{lostFilter=b.dataset.filter;$$('#lostFilters button').forEach(x=>x.classList.toggle('active',x===b));renderLost()}));

function renderSkills(){
 const q=$('#skillSearch').value.toLowerCase();
 const items=skills.filter(x=>(skillFilter==='all'||x.kind===skillFilter)&&(x.name+' '+x.person+' '+x.detail+' '+x.tag).toLowerCase().includes(q));
 $('#skillGrid').innerHTML=items.length?items.map(x=>`<article class="skill-card"><div class="skill-body"><div class="skill-head"><div class="skill-avatar">${escapeHtml(x.initial)}</div><div><b >${escapeHtml(x.person)}</b><small>SDU студенті</small></div></div><span class="skill-type">${x.kind==='teach'?'Үйретемін':'Үйренемін'}</span><h3>${escapeHtml(x.name)}</h3><p>${escapeHtml(x.detail)}</p><div class="skill-bottom"><span>${icon('repeat-2')} ${escapeHtml(x.exchange)}</span><button class="outline-button" data-skill="${x.id}">${x.owner_id===ME?.id?'Өтінімдерді көру':'Ұсыныс жіберу'}</button></div></div></article>`).join(''):'<div class="empty-state">Сұранысқа сай дағды табылмады.</div>';
 $$('[data-skill]').forEach(button=>button.onclick=()=>showSkillDetail(skills.find(item=>item.id===Number(button.dataset.skill))));
}
async function showSkillDetail(item){
 if(!item) return;
 const path = `/skills/${item.id}`, owner = item.owner_id===ME?.id, removable = owner||ME?.role==='admin';
 try {
   const requests = owner ? await api(path+'/requests') : [];
   const labels = {pending:'Күтуде', accepted:'Қабылданды', rejected:'Қабылданбады'};
   openDetail(`<h2 id="detailTitle">${escapeHtml(item.name)}</h2><p>${escapeHtml(item.detail)}</p><p>${escapeHtml(item.exchange)}</p>
     ${owner ? `<button class="outline-button" id="editSkill">Өңдеу</button><h3>Өтінімдер</h3><div class="order-list">${requests.map(request=>`<div class="order-card"><p>${escapeHtml(request.message)}</p><small>${labels[request.status]}</small>${request.status==='pending'?`<div class="dialog-actions"><button class="outline-button" data-request-id="${request.id}" value="rejected">Бас тарту</button><button class="primary-button" data-request-id="${request.id}" value="accepted">Қабылдау</button></div>`:''}</div>`).join('')||'<p>Әзірге өтінім жоқ.</p>'}</div>` :
      `<button class="primary-button" id="applySkill" ${item.active?'':'disabled'}>Өтінім жіберу</button>`}
     ${removable?'<button class="outline-button" id="deleteSkill">Ұсынысты өшіру</button>':''}`);
   $('#applySkill')?.addEventListener('click',async event=>{
     const button=event.currentTarget;
     const message=await askText('Өтінімге хабарлама жазыңыз','Бірге үйренгім келеді');
     if(message===null)return;
     const contact=await askSocialContact(true);
     if(!contact)return;
     await withButton(button,async()=>{
       await api(path+'/requests',{method:'POST',body:JSON.stringify({message,contact:contact.platform?contact:null})});
       toast('Өтінім жіберілді');
     });
   });
   $$('[data-request-id]', $('#detailContent')).forEach(button=>button.onclick=()=>withButton(button,async()=>{
     const contact=button.value==='accepted'?await askSocialContact(true):{};
     if(!contact)return;
     await api(`${path}/requests/${button.dataset.requestId}?decision=${button.value}`,{
       method:'PATCH',body:JSON.stringify(contact.platform?contact:null)
     });
     await showSkillDetail(item);
     toast(labels[button.value]);
   }));
   $('#editSkill')?.addEventListener('click',()=>editRecord(path,item,[['name','Дағды атауы',3,100],['detail','Сипаттама',5,500],['exchange','Алмасу дағдысы',2,120]]));
   bindRecordDelete('#deleteSkill',path,'Осы дағды ұсынысын өшіру керек пе?');
 } catch(error){showError(error)}
}
$('#skillSearch').addEventListener('input',renderSkills);
$$('#skillFilters button').forEach(b=>b.addEventListener('click',()=>{skillFilter=b.dataset.filter;$$('#skillFilters button').forEach(x=>x.classList.toggle('active',x===b));renderSkills()}));

function renderConfessions(){
 $('#confessFeed').innerHTML=confessions.length?confessions.map(x=>`<article class="confess-card"><div class="confess-top"><div class="anonymous-label"><span>${icon('message-circle')}</span> Анонимді студент</div><time>${escapeHtml(x.time)}</time></div><p>${escapeHtml(x.text)}</p><div class="confess-actions"><button class="reaction" aria-pressed="${x.liked}" data-like="${x.id}">${icon('heart')} <span>${x.likes}</span> Қолдау</button><button class="reaction" data-comments="${x.id}">${icon('message-circle')} Пікірлер</button></div></article>`).join(''):'<div class="empty-state">Алғашқы ойыңызды бөлісіңіз.</div>';
 $$('[data-like]').forEach(button=>button.onclick=()=>withButton(button,async()=>{
   const item=confessions.find(post=>post.id===Number(button.dataset.like));
   await api(`/confessions/${item.id}/likes`,{method:item.liked?'DELETE':'POST'});
   await loadBackend();
 }));
 $$('[data-comments]').forEach(button=>button.onclick=()=>showComments(Number(button.dataset.comments)));
}
async function showComments(id){
 const path=`/confessions/${id}`;
 try{
   const [post, comments] = await Promise.all([api(path),api(path+'/comments')]);
   openDetail(`<h2 id="detailTitle">Анонимді жазба</h2><p>${escapeHtml(post.text)}</p><div class="dialog-actions">${post.can_edit?'<button class="outline-button" id="editPost">Өңдеу</button>':''}${post.can_delete?'<button class="outline-button" id="deletePost">Жазбаны өшіру</button>':''}</div>
     <h3>Пікірлер</h3><div class="order-list">${comments.map(comment=>`<div class="order-card"><p>${escapeHtml(comment.text)}</p>${comment.can_delete?`<button class="outline-button" data-delete-comment="${comment.id}">Пікірді өшіру</button>`:''}</div>`).join('')||'<p>Әзірге пікір жоқ.</p>'}</div>
     <form id="commentForm"><div class="form-field"><label for="commentText">Анонимді пікір</label><textarea name="text" id="commentText" required minlength="3" maxlength="280"></textarea></div><div class="dialog-actions"><button type="submit" class="primary-button">Жіберу</button></div></form>`);
   $('#commentForm').onsubmit=event=>{
     event.preventDefault();
     withButton($('#commentForm button'),async()=>{
       await api(path+'/comments',{method:'POST',body:JSON.stringify({text:$('#commentText').value.trim()})});
       await showComments(id);
     });
   };
   $$('[data-delete-comment]').forEach(button=>button.onclick=async()=>{
     if(!await askConfirm('Осы пікірді өшіру керек пе?', 'Өшіру', true))return;
     await withButton(button,async()=>{await api(path+'/comments/'+button.dataset.deleteComment,{method:'DELETE'});await showComments(id)});
   });
   $('#editPost')?.addEventListener('click',()=>editRecord(path,post,[['text','Жазба',3,280]]));
   bindRecordDelete('#deletePost',path,'Осы анонимді жазбаны өшіру керек пе?');
 }catch(error){showError(error)}
}
$('#confessInput').addEventListener('input',e=>$('#charCount').textContent=`${e.target.value.length} / 280`);
$('#publishConfess').addEventListener('click',async()=>{
  const text=$('#confessInput').value.trim();
  if (text.length < 3) { toast('Хабарлама кемінде 3 таңбадан тұруы керек.'); return; }
  await withButton($('#publishConfess'),async()=>{
    await api('/confessions',{method:'POST',body:JSON.stringify({text})});
    $('#confessInput').value='';$('#charCount').textContent='0 / 280';
    await loadBackend();toast('Анонимді жазба жарияланды');
  });
});

function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

async function withButton(button, action){
  if (button.disabled) return;
  button.disabled=true;
  try{await action()}catch(error){showError(error)}finally{button.disabled=false}
}
function editRecord(path,item,fields){
  openDetail(`<h2 id="detailTitle">Өңдеу</h2><form id="recordEdit">${fields.map(([key,label,min,max])=>`<div class="form-field"><label for="edit-${key}">${label}</label><textarea id="edit-${key}" name="${key}" required minlength="${min}" maxlength="${max}">${escapeHtml(item[key])}</textarea></div>`).join('')}<p class="form-error" role="alert"></p><div class="dialog-actions"><button class="primary-button" type="submit">Сақтау</button></div></form>`);
  $('#recordEdit').onsubmit=async event=>{
    event.preventDefault();
    const form=event.currentTarget, button=$('button',form);
    await withButton(button,async()=>{
      try{
        const changes=Object.fromEntries([...new FormData(form)].map(([key,value])=>[key,value.trim()]));
        await api(path,{method:'PATCH',body:JSON.stringify(changes)});
        $('#detailDialog').close();
        await loadBackend();
        toast('Өзгерістер сақталды');
      }catch(error){$('.form-error',form).textContent=error.message}
    });
  };
}
function bindRecordDelete(selector,path,prompt){
  $(selector)?.addEventListener('click',async event=>{
    const button=event.currentTarget;
    if(!await askConfirm(prompt,'Өшіру',true))return;
    await withButton(button,async()=>{
      await api(path,{method:'DELETE'});
      $('#detailDialog').close();
      await loadBackend();
      toast('Жазба өшірілді');
    });
  });
}

let detailUploader = null;
function openDetail(content){
  detailUploader?.clear();
  detailUploader=null;
  $('#detailContent').innerHTML=content;
  imageFallbacks($('#detailContent'));
  if(!$('#detailDialog').open)$('#detailDialog').showModal();
}
$('#detailDialog').addEventListener('close',()=>{detailUploader?.clear();detailUploader=null});
$('#closeDetail').onclick=()=>$('#detailDialog').close();
$('#closeImage').onclick=()=>$('#imageDialog').close();
for(const id of ['detailDialog','imageDialog'])$('#'+id).addEventListener('click',event=>{if(event.target===event.currentTarget){const rect=event.currentTarget.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)event.currentTarget.close()}});
async function showLostDetail(id){
 try{
  const item=await api(`/lost-items/${id}`), owner=item.owner_id===ME?.id;
  const canDelete=owner||ME?.role==='admin';
  const images=item.images||[];
  openDetail(`<h2 id="detailTitle">${escapeHtml(item.name)}</h2><p>${escapeHtml(item.desc)}</p><p>${icon('map-pin')} ${escapeHtml(item.place)} · ${item.resolved?'Аяқталды':item.status==='lost'?'Жоғалған':'Табылған'}</p><div class="image-gallery">${images.length?images.map(image=>`<div><button type="button" class="gallery-image" data-enlarge="${escapeHtml(image.url)}" aria-label="Фотосуретті үлкейту"><img src="${escapeHtml(assetUrl(image.url))}" alt="${escapeHtml(item.name)}"></button>${canDelete?`<button type="button" class="outline-button" data-delete-image="${escapeHtml(image.id)}">Фотоны өшіру</button>`:''}</div>`).join(''):'<p class="photo-placeholder">Фото жоқ</p>'}</div>
    ${owner?`${item.resolved?'':'<button type="button" class="outline-button" id="editLost">Өңдеу</button><button type="button" class="outline-button" id="resolveLostDetail">Аяқталды деп белгілеу</button>'}${images.length<5?'<div id="detailUploader"></div><button type="button" class="primary-button full" id="saveLostImages">Фотоларды қосу</button>':''}`:''}
    ${ME&&!owner&&!item.resolved&&item.status==='lost'?'<button type="button" class="primary-button" id="lostContactOwner">Затты таптым</button>':''}
    ${canDelete?'<button type="button" class="outline-button full" id="deleteLostItem">Хабарландыруды өшіру</button>':''}`);
  $$('[data-enlarge]').forEach(button=>button.onclick=()=>{$('#enlargedImage').src=assetUrl(button.dataset.enlarge);$('#enlargedImage').alt=item.name;$('#imageDialog').showModal()});
  if($('#detailUploader')){
   const uploader=detailUploader=setupUploader($('#detailUploader'),images.length);
   $('#saveLostImages').onclick=async event=>{if(!uploader.files.length){uploader.error('Алдымен фото таңдаңыз.');return}const button=event.currentTarget;button.disabled=true;button.textContent='Жүктелуде…';try{await sendImages(id,uploader.files);uploader.clear();await loadBackend();await showLostDetail(id);toast('Фотолар қосылды')}catch(error){uploader.error(error.message)}finally{button.disabled=false;button.textContent='Фотоларды қосу'}};
  }
  $$('[data-delete-image]').forEach(button=>button.onclick=async()=>{
    if(!await askConfirm('Осы фотоны өшіру керек пе?', 'Фотоны өшіру', true))return;
    await withButton(button,async()=>{await api(`/lost-items/${id}/images/${encodeURIComponent(button.dataset.deleteImage)}`,{method:'DELETE'});await loadBackend();await showLostDetail(id);toast('Фото өшірілді')});
  });
  $('#editLost')?.addEventListener('click',()=>editRecord(`/lost-items/${id}`,item,[['name','Зат атауы',3,100],['place','Орны',2,120],['desc','Сипаттама',5,500]]));
  $('#resolveLostDetail')?.addEventListener('click',async event=>{
    if(!await askConfirm('Зат табылды / қайтарылды деп белгілеу керек пе?', 'Аяқталды деп белгілеу'))return;
    await withButton(event.currentTarget,async()=>{await api(`/lost-items/${id}/resolve`,{method:'POST'});await loadBackend();await showLostDetail(id);toast('Хабарландыру аяқталды')});
  });
  $('#lostContactOwner')?.addEventListener('click',async event=>{
    const button=event.currentTarget, contact=await askSocialContact();
    if(!contact)return;
    await withButton(button,async()=>{
      await api(`/lost-items/${id}/contact`,{method:'POST',body:JSON.stringify(contact)});
      toast('Байланыс дерегі иесіне жіберілді');
    });
  });
  bindRecordDelete('#deleteLostItem',`/lost-items/${id}`,'Хабарландыру мен оның фотоларын өшіру керек пе?');
 }catch(error){showError(error)}
}
async function sendImages(id,files){const body=new FormData();files.forEach(file=>body.append('files',file));return api(`/lost-items/${id}/images`,{method:'POST',body})}
function setupUploader(container,existing=0){
 const state={files:[],urls:[],error:message=>$('.upload-error',container).textContent=message,clear(){state.urls.forEach(URL.revokeObjectURL);state.urls=[];state.files=[];render()}};
 container.innerHTML=`<div class="upload-zone"><p>Фотоларды осы жерге апарыңыз</p><label class="outline-button upload-label">${icon('upload')} Фото таңдау<input class="file-picker" type="file" accept="image/jpeg,image/png,image/webp" multiple aria-label="Фото таңдау"></label><p class="demo-note">JPG, PNG, WebP · әр фото 5 МБ дейін · <span class="image-counter"></span></p></div><p class="upload-error form-error" role="alert"></p><div class="upload-previews"></div>`;
 const zone=$('.upload-zone',container), picker=$('.file-picker',container);
 function render(){
  $('.image-counter',container).textContent=`${existing+state.files.length}/5`;
  $('.upload-previews',container).innerHTML=state.files.map((file,index)=>`<div><img src="${state.urls[index]}" alt="${escapeHtml(file.name)}"><button type="button" class="remove-preview" data-remove="${index}" aria-label="${escapeHtml(file.name)} — алып тастау">${icon('x')}</button></div>`).join('');
  $$('[data-remove]',container).forEach(button=>button.onclick=()=>{const index=Number(button.dataset.remove);URL.revokeObjectURL(state.urls[index]);state.urls.splice(index,1);state.files.splice(index,1);state.error('');render()});
 }
 function add(files){
  state.error('');
  const incoming=[...files];
  if(existing+state.files.length+incoming.length>5){state.error('Барлығы 5 фотодан аспауы керек.');return}
  for(const file of incoming){if(!['image/jpeg','image/png','image/webp'].includes(file.type)||!/\.(jpe?g|png|webp)$/i.test(file.name)){state.error('Тек JPG, PNG және WebP қабылданады.');return}if(file.size>5*1024*1024){state.error('Әр фото 5 МБ аспауы керек.');return}}
  state.files.push(...incoming);state.urls.push(...incoming.map(file=>URL.createObjectURL(file)));render();
 }
 picker.onchange=()=>{add(picker.files);picker.value=''};
 zone.addEventListener('dragover',event=>{event.preventDefault();zone.classList.add('dragging')});
 zone.addEventListener('dragleave',()=>zone.classList.remove('dragging'));
 zone.addEventListener('drop',event=>{event.preventDefault();zone.classList.remove('dragging');add(event.dataTransfer.files)});
 render();return state;
}
let modalUploader=null, modalReturnFocus=null;

// Reusable add-item modal
const modalConfig={
 lost:{title:'Зат жариялау',desc:'Жоғалған немесе табылған зат туралы ақпарат бер.',fields:[['name','Заттың атауы','text','Мысалы: Қара құлаққап'],['status','Статусы','select',['Жоғалған','Табылған']],['place','Қай жерде?','text','Мысалы: Library, 2-қабат'],['desc','Сипаттамасы','textarea','Зат туралы қосымша ақпарат']],async submit(data){const item=await api('/lost-items',{method:'POST',body:JSON.stringify({name:data.name,status:data.status==='Жоғалған'?'lost':'found',place:data.place,desc:data.desc})});if(modalUploader?.files.length){try{await sendImages(item.id,modalUploader.files)}catch(error){try{await api(`/lost-items/${item.id}`,{method:'DELETE'})}catch{throw new Error(`Фото жүктелмеді. Хабарландыру #${item.id} сақталған болуы мүмкін; қайта жарияламас бұрын тізімді тексеріңіз.`)}throw error}}await loadBackend()}},
 skill:{title:'SkillQos ұсынысы',desc:'Қандай дағды үйретесің немесе үйренгің келеді?',fields:[['name','Дағды атауы','text','Мысалы: Python негіздері'],['kind','Бағыт','select',['Үйретемін','Үйренемін']],['person','Есімің','text','Мысалы: Аян'],['detail','Қысқаша сипаттама','textarea','Не ұсына аласың?'],['exchange','Қандай дағдыға қызығасың?','text','Мысалы: English speaking']],async submit(data){await api('/skills',{method:'POST',body:JSON.stringify({name:data.name,kind:data.kind==='Үйретемін'?'teach':'learn',person:data.person,detail:data.detail,exchange:data.exchange})});await loadBackend()}}
};
function openModal(type){
 if(!ME){openAuth();return}
 modalReturnFocus=document.activeElement;
 $('#modalError').textContent='';document.body.classList.add('modal-open');$('.app-shell').inert=true;
 modalUploader?.clear();modalUploader=null;
 const cfg=modalConfig[type];$('#modalTitle').textContent=cfg.title;$('#modalDescription').textContent=cfg.desc;
 $('#modalFields').innerHTML=cfg.fields.map(([name,label,kind,placeholder])=>`<div class="form-field"><label>${label}</label>${kind==='select'?`<select name="${name}">${placeholder.map(v=>`<option>${v}</option>`).join('')}</select>`:kind==='textarea'?`<textarea name="${name}" required placeholder="${placeholder}"></textarea>`:`<input name="${name}" required placeholder="${placeholder}">`}</div>`).join('');
 if(type==='lost'){const container=document.createElement('div');$('#modalFields').append(container);modalUploader=setupUploader(container)}
 $$('.form-field', $('#modalFields')).forEach(field=>{const input=$('input,textarea,select',field),label=$('label',field);input.id='field-'+input.name;label.htmlFor=input.id;const bounds={name:[3,100],place:[2,120],desc:[5,500],person:[2,60],detail:[5,500],exchange:[2,120]}[input.name];if(bounds&&input.tagName!=='SELECT'){input.minLength=bounds[0];input.maxLength=bounds[1]}});
 $('#modalBackdrop').classList.add('show');$('#modalForm').dataset.type=type;$('#modalFields input, #modalFields select')?.focus();
}
function closeModal(){if($('#modalForm [type="submit"]').disabled)return;modalUploader?.clear();$('#modalBackdrop').classList.remove('show');document.body.classList.remove('modal-open');$('.app-shell').inert=false;modalReturnFocus?.focus()}
document.addEventListener('keydown',event=>{
 if(!$('#modalBackdrop').classList.contains('show')||$('#detailDialog').open||$('#imageDialog').open)return;
 if(event.key==='Escape'){event.preventDefault();closeModal()}
 if(event.key==='Tab'){const nodes=$$('button,input,textarea,select,a[href]', $('.modal')).filter(node=>!node.disabled),first=nodes[0],last=nodes.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}}
});
$('#addLost').addEventListener('click',()=>openModal('lost'));$('#addSkill').addEventListener('click',()=>openModal('skill'));
$('#quickAdd').addEventListener('click',choosePublication);
$('#modalClose').addEventListener('click',closeModal);$('#modalBackdrop').addEventListener('click',e=>{if(e.target.id==='modalBackdrop')closeModal()});
$('#modalForm').addEventListener('submit', async e => {
  e.preventDefault();
  const form = e.currentTarget;
  const type = form.dataset.type;
  const data = Object.fromEntries(
    [...new FormData(form).entries()].map(([key, value]) => [key, String(value).trim()])
  );
  if (Object.values(data).some(value => !value)) {
    toast('Барлық өрісті толтырыңыз.');
    return;
  }
  const button = form.querySelector('[type="submit"]');
  button.disabled = true;
  button.textContent='Жүктелуде…';
  try {
    await modalConfig[type].submit(data);
    form.reset();
    button.disabled=false;closeModal();
    toast('Жарияланым қосылды');
  } catch (err) {
    $('#modalError').textContent=err.message;
    modalUploader?.error(err.message);
    showError(err);
  } finally {
    button.disabled = false;
    button.textContent='Жариялау';
  }
});
// ---- Authentication ----
function setSession(token, user=null){
  const changed = ME?.id !== user?.id;
  TOKEN = token; ME = user;
  try { token ? localStorage.setItem('birge_token', token) : localStorage.removeItem('birge_token'); } catch {}
  $('#profileButton b').textContent = user ? user.username : 'Қонақ студент';
  $('#profileButton small').textContent = user ? (user.role === 'admin' ? 'Әкімші · SDU' : 'SDU University') : 'Кіру / Тіркелу';
  $('#profileButton .avatar').textContent = (user?.username?.[0] || 'B').toUpperCase();
  $('#adminNavigation').hidden = user?.role !== 'admin';
  if (changed || !user) {
    skills = [];
    confessions = [];
    for (const id of ['ordersLists','adminOrdersList','orderStats','adminMenuList','profileContent']) $('#'+id).replaceChildren();
    $('#profileEmail').textContent = '';
    $('#profileMeta').textContent = '';
    $('#profileError').textContent = '';
    $('#profileForm').reset();
    $('#confessInput').value = '';
    $('#charCount').textContent = '0 / 280';
    refresh();
    document.dispatchEvent(new Event('birge:session'));
  }
}
async function restoreSession(){
  if (TOKEN) {
    const token = TOKEN;
    try { const user = await api('/auth/me'); if (token === TOKEN) setSession(token, user); }
    catch (error) { if (token === TOKEN) {setSession(null); showError(error);} }
  } else setSession(null);
  await loadBackend();
}
let authMode = 'login';
function openAuth(mode='login'){
  authMode = mode;
  const register = mode === 'register';
  $('#authTitle').textContent = register ? 'Тіркелу' : 'Кіру';
  $('#authEmailField').hidden = !register;
  $('#authEmail').required = register;
  $('#authSubmit').textContent = register ? 'Тіркелу' : 'Кіру';
  $('#authSwitch').textContent = register ? 'Аккаунт бар ма? Кіру' : 'Аккаунт жоқ па? Тіркелу';
  $('#authLoginLabel').textContent = register ? 'Пайдаланушы аты' : 'Email немесе пайдаланушы аты';
  $('#authPassword').autocomplete = register ? 'new-password' : 'current-password';
  $('#authError').textContent = '';
  if (!$('#authDialog').open) $('#authDialog').showModal();
}
$('#authSwitch').addEventListener('click', () => openAuth(authMode === 'login' ? 'register' : 'login'));
$('#closeAuth').addEventListener('click', () => $('#authDialog').close());
$('#authForm').addEventListener('submit', async event => {
  event.preventDefault();
  const username = $('#authLogin').value.trim(), password = $('#authPassword').value;
  const button = $('#authSubmit'), mode = authMode;
  if (button.disabled) return;
  button.disabled = $('#authSwitch').disabled = true;
  button.textContent = 'Жүктелуде…';
  $('#authError').textContent = '';
  try {
    if (mode === 'register') {
      await api('/auth/register', {method:'POST', body:JSON.stringify({email:$('#authEmail').value.trim(), username, password})});
      openAuth('login');
    }
    const login = await api('/auth/login', {method:'POST',
      headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:new URLSearchParams({username, password})});
    TOKEN = login.access_token;
    setSession(TOKEN, await api('/auth/me'));
    $('#authForm').reset(); $('#authDialog').close();
    const page = afterLogin;
    afterLogin = null;
    if (page) navigate(page);
    await loadBackend(); toast('Қош келдіңіз, ' + ME.username + '!');
  } catch (err) { if (!ME) TOKEN = null; $('#authError').textContent = err.message; }
  finally {button.disabled = $('#authSwitch').disabled = false; button.textContent = authMode === 'register' ? 'Тіркелу' : 'Кіру';}
});
$('#profileButton').addEventListener('click', () => navigate('profile'));
function renderProfile(){
  if(!ME) return;
  $('#profileEmail').textContent = ME.email;
  const joined = ME.created_at ? new Intl.DateTimeFormat('kk-KZ',{dateStyle:'medium'}).format(new Date(ME.created_at)) : '';
  $('#profileMeta').textContent = `${ME.role === 'admin' ? 'Рөлі: Әкімші' : 'Рөлі: Студент'}${joined ? ' · Тіркелген: ' + joined : ''}`;
  $('#profileError').textContent = '';
  if(document.activeElement !== $('#profileForm input')) $('#profileForm input').value = ME.username;
  const content = $('#profileContent');
  const owned = [
    ...lostItems.filter(item=>item.owner_id===ME.id).map(item=>[item.name, ()=>showLostDetail(item.id)]),
    ...skills.filter(item=>item.owner_id===ME.id).map(item=>[item.name, ()=>showSkillDetail(item)]),
    ...confessions.filter(item=>item.can_edit).map(item=>[item.text, ()=>showComments(item.id)])
  ];
  content.replaceChildren();
  if (!owned.length) content.textContent = 'Әзірге жарияланым жоқ.';
  for (const [label, open] of owned) {
    const button = document.createElement('button');
    button.className = 'outline-button';
    button.textContent = label;
    button.onclick = open;
    content.append(button);
  }
}
$('#profileForm').onsubmit = async event => {
  event.preventDefault();
  const button = $('[type="submit"]',event.currentTarget);
  if(button.disabled) return;
  $('#profileError').textContent = '';
  button.disabled = true;
  try {
    const user = await api('/auth/me',{method:'PATCH', body:JSON.stringify({username:$('#profileForm input').value})});
    setSession(TOKEN, user);
    renderProfile();
    toast('Жеке парақша сақталды');
  } catch(error){$('#profileError').textContent = error.message; showError(error)} finally{button.disabled=false}
};
$('#logoutButton').addEventListener('click', async event => {
  const button = event.currentTarget;
  if (button.disabled || !await askConfirm('Жүйеден шығу керек пе?', 'Шығу')) return;
  button.disabled = true;
  try {
    const device = store.get('notification_device', null);
    const headers = device?.owner === ME?.id ? {'X-BIRGE-Push-Device':device.id} : {};
    await api('/auth/logout',{method:'POST',headers});
    if (device?.owner === ME?.id) store.set('notification_device', null);
    afterLogin = null;
    setSession(null);
    navigate('home');
    await loadBackend();
    toast('Жүйеден шықтыңыз');
  } catch(error){showError(error)} finally{button.disabled=false}
});
function renderHomeFeed(){const all=[...confessions].slice(0,2);$('#homeFeed').innerHTML=all.length?all.map(x=>`<div class="mini-feed-item"><div class="feed-dot">${icon('message-circle')}</div><div><b>Анонимді студент</b><p>${escapeHtml(x.text.slice(0,105))}${x.text.length>105?'…':''}</p></div></div>`).join(''):'<div class="empty-state">Әзірге жазба жоқ. Ishimde бөлімінде алғашқы ойыңызды бөлісіңіз.</div>';$('#postStat').textContent=String(confessions.length+lostItems.length+skills.length)}
function refresh(){renderFood();renderLost();renderSkills();renderConfessions();renderHomeFeed()}
refresh();
restoreSession().catch(showError);
loadFood(true);
$$('.feature-card').forEach(card=>{card.tabIndex=0;card.setAttribute('role','link');card.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();navigate(card.dataset.go)}})});
$$('.nav-link').forEach(button=>button.setAttribute('aria-label',button.textContent.trim()));
$('#confessInput').setAttribute('aria-label','Анонимді жазба');
hydrateIcons();
for(const group of ['lostFilters','skillFilters'])$('#'+group).addEventListener('click',()=>$$('button',$('#'+group)).forEach(button=>button.setAttribute('aria-pressed',String(button.classList.contains('active')))));
$('#themeToggle').setAttribute('aria-pressed',String(document.body.classList.contains('dark')));
$('#themeToggle').addEventListener('click',()=>$('#themeToggle').setAttribute('aria-pressed',String(document.body.classList.contains('dark'))));
$('#lostSearch').setAttribute('aria-label','Зат іздеу');
$('#skillSearch').setAttribute('aria-label','Дағды іздеу');
