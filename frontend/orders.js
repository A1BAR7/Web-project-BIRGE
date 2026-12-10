/* Däm cart, checkout, order history and administration. */
const orderLabels = {
  pending:'Күтуде', confirmed:'Расталды', preparing:'Дайындалып жатыр',
  ready_for_pickup:'Алып кетуге дайын', out_for_delivery:'Жолда',
  completed:'Аяқталды', cancelled:'Бас тартылды'
};
const meetingLabels = {
  wifi_zone:'SDU Wifi-zone',
  main_entrance:'Бас кіреберіс', university_hall:'Университет холлы',
  dormitory_entrance:'Жатақхана кіреберісі', other:'SDU ішіндегі басқа орын'
};
const fulfillmentLabel = type => type === 'pickup' ? 'Өзі алып кету' : 'Жеткізу';
const localDate = new Intl.DateTimeFormat('kk-KZ', {
  timeZone:'Asia/Almaty', dateStyle:'medium', timeStyle:'short'
});
const localClock = new Intl.DateTimeFormat('en-CA', {
  timeZone:'Asia/Almaty', year:'numeric', month:'2-digit', day:'2-digit',
  hour:'2-digit', minute:'2-digit', second:'2-digit', hourCycle:'h23'
});
const option = (value, label) => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;
const activePage = () => $('.page.active')?.id.slice(5);
const terminalOrder = status => status === 'completed' || status === 'cancelled';
const locationLabel = location => `${location.name} · ${location.floor}-қабат`;
const emptyCart = () => ({items:[], request:null});
const cartDialog = $('#cartDialog');
let cart = emptyCart(), cartMenu = new Map(), cartBusy = false, cartVersion = 0;
const cartKey = id => `dam_cart_${id}`;

function cartQuantity(foodId){
  if (!ME) return 0;
  return cart.items.find(line=>line.foodId===foodId)?.quantity || 0;
}

function syncFoodCartControls(){
  $$('[data-food-cart-slot]').forEach(slot=>{
    const id = Number(slot.dataset.foodCartSlot);
    const item = foodItems.find(x=>x.id===id) || homeFoodItems.find(x=>x.id===id) || cartMenu.get(id);
    if (item) slot.innerHTML = addFoodButton(item);
  });
}

function refreshCartCount(){
  const count = ME ? cart.items.reduce((sum,line)=>sum+line.quantity,0) : 0;
  $('#cartCount').textContent = count;
  $('#cartCount').hidden = !count;
  $('#cartButton').setAttribute('aria-label', count ? `Себет, ${count} тағам` : 'Себет');
  syncFoodCartControls();
}

function saveCart(){
  if (ME) store.set(cartKey(ME.id), cart);
  refreshCartCount();
}

function restoreCart(){
  const cached = ME ? store.get(cartKey(ME.id), null) : null;
  cart = emptyCart();
  if (cached && Array.isArray(cached.items)) {
    const ids = new Set();
    cart.items = cached.items.filter(line=>{
      if (!line || !Number.isSafeInteger(line.foodId) || line.foodId < 1 ||
          !Number.isSafeInteger(line.restaurantId) || line.restaurantId < 1 ||
          !Number.isInteger(line.quantity) || line.quantity < 1 || line.quantity > 99 ||
          ids.has(line.foodId)) return false;
      ids.add(line.foodId);
      return true;
    }).slice(0,30);
    cart.request = cached.request;
  }
  cartMenu.clear();
  cartBusy = false;
  $('#closeCart').disabled = false;
  cartVersion++;
  if (cartDialog.open) cartDialog.close();
  refreshCartCount();
}

document.addEventListener('click', async event=>{
  const qtyButton = event.target.closest('[data-card-qty]');
  if (qtyButton && !qtyButton.disabled) {
    if (!ME || cartBusy) return;
    const foodId = Number(qtyButton.dataset.foodId);
    const delta = Number(qtyButton.dataset.cardQty);
    const line = cart.items.find(entry=>entry.foodId===foodId);
    if (!line) return;
    const next = line.quantity + delta;
    if (next <= 0) {
      cart.items = cart.items.filter(entry=>entry.foodId!==foodId);
      toast('Тағам себеттен алынды');
    } else if (next <= 99) {
      line.quantity = next;
    }
    saveCart();
    return;
  }
  const button = event.target.closest('[data-add-food]');
  if (!button || button.disabled) return;
  if (!ME) { openAuth(); return; }
  const userId = ME.id;
  await withButton(button, async()=>{
    const item = await api('/food/'+button.dataset.addFood);
    if (ME?.id !== userId || cartBusy) return;
    if (!canOrderFood(item)) throw new Error('Бұл тағамға қазір тапсырыс бере алмайсыз.');
    if (cart.items.some(line=>line.restaurantId!==item.restaurant.id)) {
      if (!await askConfirm('Басқа мейрамхана таңдалды. Себетті тазалап, жаңа тапсырыс бастайсыз ба?', 'Жаңа тапсырыс')) return;
      if (ME?.id !== userId || cartBusy) return;
      cart = emptyCart();
    }
    const line = cart.items.find(line=>line.foodId===item.id);
    if (line?.quantity === 99 || (!line && cart.items.length === 30)) throw new Error('Себеттегі тағам саны шегіне жетті.');
    if (line) line.quantity++;
    else cart.items.push({foodId:item.id,restaurantId:item.restaurant.id,quantity:1});
    cartMenu.set(item.id, item);
    saveCart();
    toast('Тағам себетке қосылды');
  });
});

function cartLines(){
  return cart.items.map(line=>({...line, food:cartMenu.get(line.foodId)}));
}
const unitCents = food => Math.round(food.price * 100);
const safeCartTotal = lines => formatPrice(lines.reduce((total,line)=>(
  total + (line.food ? unitCents(line.food)*line.quantity : 0)
),0) / 100);

function cartSummary(lines, editable){
  return `<ul class="cart-lines">${lines.map(line=>`<li>
    <div><b>${escapeHtml(line.food?.name || `Тағам #${line.foodId}`)}</b>
      <small>${line.food ? `${line.quantity} × ${formatPrice(line.food.price)}` : 'Мәзірде жоқ'}</small>
      ${line.food && (!canOrderFood(line.food) || line.food.restaurant.id!==line.restaurantId)?'<small class="form-error">Тағам қазір қолжетімсіз</small>':''}</div>
    <strong>${line.food?formatPrice(unitCents(line.food)*line.quantity/100):'—'}</strong>
    ${editable?`<div class="cart-quantity"><button class="outline-button" type="button" data-change="-1" data-line="${line.foodId}" aria-label="Бір дана азайту" ${line.quantity===1?'disabled':''}>−</button><span aria-label="Саны">${line.quantity}</span><button class="outline-button" type="button" data-change="1" data-line="${line.foodId}" aria-label="Бір дана қосу" ${line.quantity===99?'disabled':''}>+</button><button class="text-button" type="button" data-remove-food="${line.foodId}">Алып тастау</button></div>`:''}
  </li>`).join('')}</ul><p class="cart-total"><strong>Жалпы сома</strong><strong>${safeCartTotal(lines)}</strong></p>`;
}

function renderCart(){
  $('#cartTitle').textContent = 'Себет';
  const root = $('#cartContent'), lines = cartLines();
  if (!lines.length) {
    root.innerHTML = '<p class="empty-state">Себет бос.</p><button type="button" class="primary-button" id="cartToMenu">Мәзірге өту</button>';
    $('#cartToMenu').onclick = ()=>{cartDialog.close();navigate('food')};
    return;
  }
  const provider = lines.find(line=>line.food)?.food.restaurant;
  const blocked = lines.some(line=>!line.food || !canOrderFood(line.food) || line.food.restaurant.id!==provider?.id ||
    line.food.restaurant.id!==line.restaurantId);
  root.innerHTML = `${provider?`<p>${escapeHtml(provider.name)}</p>`:''}${cartSummary(lines,true)}
    ${blocked?'<p class="form-error" role="status">Тапсырыс беру үшін қолжетімсіз тағамдарды алып тастаңыз.</p>':''}
    <div class="dialog-actions"><button class="outline-button" id="clearCart">Себетті тазарту</button><button class="primary-button" id="goCheckout" ${blocked?'disabled':''}>Рәсімдеу</button></div>`;
  $$('[data-change]',root).forEach(button=>button.onclick=()=>{
    const line=cart.items.find(line=>line.foodId===Number(button.dataset.line));
    line.quantity += Number(button.dataset.change);
    saveCart();
    const target = button.dataset.change;
    renderCart();
    const replacement = $(`[data-line="${line.foodId}"][data-change="${target}"]:enabled`,root)
      || $(`[data-line="${line.foodId}"]:enabled`,root);
    replacement?.focus();
  });
  $$('[data-remove-food]',root).forEach(button=>button.onclick=()=>{
    cart.items=cart.items.filter(line=>line.foodId!==Number(button.dataset.removeFood));
    saveCart();renderCart();
    $('[data-remove-food],#cartToMenu',root)?.focus();
  });
  $('#clearCart').onclick=async()=>{
    const userId=ME.id;
    if(await askConfirm('Себеттегі барлық тағамды алып тастау керек пе?', 'Тазарту', true) && ME?.id===userId){
      cart=emptyCart();saveCart();renderCart();
    }
  };
  $('#goCheckout').onclick=()=>renderCheckout(lines,provider);
}

async function openCart(){
  if (!ME) { openAuth(); return; }
  if (!cartDialog.open) cartDialog.showModal();
  $('#cartTitle').textContent = 'Себет';
  if (!cart.items.length) { renderCart(); return; }
  const version = ++cartVersion;
  $('#cartContent').innerHTML = '<p role="status">Себет жүктелуде…</p>';
  try {
    const menu = await api('/food');
    if (!cartDialog.open || version!==cartVersion) return;
    cartMenu = new Map(menu.map(item=>[item.id,item]));
    renderCart();
  } catch(error) {
    if (!cartDialog.open || version!==cartVersion) return;
    $('#cartContent').innerHTML = `<p class="form-error" role="alert">${escapeHtml(error.message)}</p><button id="retryCart" class="outline-button">Қайта көру</button>`;
    $('#retryCart').onclick=openCart;
  }
}
$('#cartButton').onclick=openCart;
$('#closeCart').onclick=()=>{if(!cartBusy)cartDialog.close()};
cartDialog.addEventListener('cancel',event=>{if(cartBusy)event.preventDefault()});
cartDialog.addEventListener('close',()=>{if(!cartDialog.open){cartVersion++;$('#cartContent').replaceChildren()}});

function localWallTime(date){
  const parts=Object.fromEntries(localClock.formatToParts(date).map(({type,value})=>[type,value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}:${parts.second}`;
}

function scheduledDate(day, time){
  const wall = `${day}T${time.length===5 ? time+':00' : time}`;
  const start = Date.parse(wall+'Z');
  if (!Number.isFinite(start)) return null;
  const offset = Date.parse(localWallTime(new Date(start))+'Z') - start;
  const date = new Date(start-offset);
  return localWallTime(date)===wall ? date : null;
}

function validateCheckoutTime(provider, date){
  const now = new Date();
  const earliest = new Date(+now+provider.prep_minutes*60_000);
  const [day,clock] = localWallTime(date || now).split('T');
  const opening = scheduledDate(day,provider.opens_at.slice(0,8));
  const closing = scheduledDate(day,provider.closes_at.slice(0,8));
  if (date && (date < earliest || date < +opening+provider.prep_minutes*60_000 || date >= closing)) {
    return 'Дайындау уақыты мен жұмыс сағатын ескеріп, басқа уақыт таңдаңыз.';
  }
  if (!date && (clock < provider.opens_at || earliest >= closing)) {
    return 'Асхана дәл қазір тапсырыс қабылдамайды. Кейінгі уақытты таңдаңыз.';
  }
  return '';
}

function newRequestKey(){
  if(globalThis.crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte=>byte.toString(16).padStart(2,'0')).join('');
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
}

function renderCheckout(lines,provider){
  $('#cartTitle').textContent='Тапсырысты рәсімдеу';
  const pickup = provider.fulfillment_type==='pickup';
  const locations = pickup ? lines[0].food.pickup_locations.filter(location=>location.is_active &&
    lines.every(line=>line.food.pickup_locations.some(other=>other.id===location.id&&other.is_active))) : [];
  const deliveryControls = `<label class="order-field">Кездесу орны<select name="delivery_meeting_point" required>
    ${option('wifi_zone',meetingLabels.wifi_zone)}</select></label>
    <label class="order-field">Жеткізуге қатысты нұсқау<textarea name="delivery_instructions" maxlength="300" rows="2"></textarea></label>`;
  const pickupControls = `<label class="order-field">Алып кету орны<select name="pickup_location_id" required>
    ${locations.length===1?'':option('','Орын таңдаңыз')}${locations.map(location=>option(location.id,locationLabel(location))).join('')}</select></label>
    ${locations.length?'':'<p class="form-error">Себеттегі барлық тағамға ортақ алып кету орны жоқ.</p>'}`;
  $('#cartContent').innerHTML = `<dl class="order-facts checkout-meta">
      <div><dt>${pickup?'Асхана':'Мейрамхана'}</dt><dd>${escapeHtml(provider.name)}</dd></div>
      <div><dt>Алу тәсілі</dt><dd>${fulfillmentLabel(provider.fulfillment_type)}</dd></div>
      <div><dt>Мекенжай</dt><dd>SDU University</dd></div>
      ${pickup?'<div><dt>Таңдалған орын</dt><dd id="checkoutLocationInfo">—</dd></div>':''}
    </dl>
    ${pickup?'':'<p class="demo-note">Бұл оқу жобасының демо тапсырысы. Тапсырыс мейрамханаға жіберілмейді.</p>'}
    ${cartSummary(lines,false)}
    <form id="checkoutForm">
      ${pickup?pickupControls:deliveryControls}
      <label class="order-field">Тапсырыс уақыты<select name="order_type">
        ${option('asap','Қазір тапсырыс беру (ASAP)')}${option('scheduled','Кейінге жоспарлау')}</select></label>
      <div class="schedule-fields" id="scheduleFields" hidden>
        <label class="order-field">Күні<input name="day" type="date" min="${localWallTime(new Date()).split('T')[0]}"></label>
        <label class="order-field">Уақыты<input name="time" type="time" min="${provider.opens_at.slice(0,5)}" max="${provider.closes_at.slice(0,5)}"></label>
      </div>
      <p class="demo-note">Алматы уақыты · ${provider.opens_at.slice(0,5)}–${provider.closes_at.slice(0,5)} · Дайындауға кемінде ${provider.prep_minutes} мин.</p>
      <p id="scheduleSummary" role="status"></p>
      <label class="order-field">Ескертпе (міндетті емес)<textarea name="notes" maxlength="300" rows="2"></textarea></label>
      <p><strong>Төлем алу кезінде</strong> · ${pickup?'Тағамды алып кеткенде':'Тағам жеткізілгенде'}</p>
      <p class="demo-note" id="checkoutStatus" role="status"></p>
      <p class="form-error" id="checkoutError" role="alert"></p>
      <div class="dialog-actions"><button class="outline-button" id="backToCart" type="button">Себетке қайту</button><button class="primary-button" type="submit" ${pickup&&!locations.length?'disabled':''}>Тапсырыс беру</button></div>
    </form>`;
  const form = $('#checkoutForm'), fields = form.elements;
  function sync(){
    const scheduled = fields.order_type.value==='scheduled';
    $('#scheduleFields').hidden=!scheduled;
    fields.day.required=fields.time.required=scheduled;
    fields.day.disabled=fields.time.disabled=!scheduled;
    if (scheduled && !fields.day.value) {
      const [today, clock] = localWallTime(new Date()).split('T');
      fields.day.value = clock >= provider.closes_at
        ? localWallTime(new Date(Date.now() + 86_400_000)).split('T')[0] : today;
    }
    if (pickup) {
      const chosen = locations.find(loc => String(loc.id) === String(fields.pickup_location_id.value));
      $('#checkoutLocationInfo').textContent = chosen ? locationLabel(chosen) : 'Таңдалмаған';
    }
    const date = scheduled ? scheduledDate(fields.day.value,fields.time.value) : null;
    $('#scheduleSummary').textContent = date ? localDate.format(date)+' · Алматы уақыты' : '';
    return date;
  }
  const draft = cart.request?.body;
  if (draft && JSON.stringify(draft.items)===JSON.stringify(lines.map(line=>({food_id:line.foodId,quantity:line.quantity})))) {
    fields.order_type.value=draft.order_type;
    fields.notes.value=draft.notes||'';
    if (pickup && draft.pickup_location_id && locations.some(loc=>loc.id===draft.pickup_location_id)) {
      fields.pickup_location_id.value=String(draft.pickup_location_id);
    } else if (!pickup) {
      fields.delivery_instructions.value=draft.delivery_instructions||'';
    }
    if (draft.scheduled_at && Number.isFinite(Date.parse(draft.scheduled_at))) {
      const [day,time]=localWallTime(new Date(draft.scheduled_at)).split('T');
      fields.day.value=day;fields.time.value=time.slice(0,5);
    }
  }
  sync();
  form.oninput=()=>{sync();$('#checkoutError').textContent='';$('#checkoutStatus').textContent=''};
  $('#backToCart').onclick=renderCart;
  form.onsubmit=async event=>{
    event.preventDefault();
    if(cartBusy)return;
    const key=cartKey(ME.id), currentCart=cart, version=cartVersion;
    const date=sync();
    const body={
      items:lines.map(line=>({food_id:line.foodId,quantity:line.quantity})),
      order_type:fields.order_type.value, scheduled_at:date?.toISOString()||null, notes:fields.notes.value.trim()||null,
      ...(pickup?{pickup_location_id:Number(fields.pickup_location_id.value)}:{
        delivery_meeting_point:fields.delivery_meeting_point.value,
        delivery_instructions:fields.delivery_instructions.value.trim()||null
      })
    };
    const reusingKey = JSON.stringify(cart.request?.body)===JSON.stringify(body);
    const error = fields.order_type.value==='scheduled'&&!date ? 'Күні мен уақытын енгізіңіз.' :
      reusingKey ? '' : validateCheckoutTime(provider,date);
    if(error){$('#checkoutError').textContent=error;return}
    const requestKey = reusingKey ? cart.request.key : newRequestKey();
    cart.request={key:requestKey,body};
    saveCart();
    cartBusy=true;
    const controls=$$('input,textarea,select,button',form).filter(control=>!control.disabled);
    controls.forEach(control=>control.disabled=true);
    $('#closeCart').disabled=true;
    $('#checkoutError').textContent='';
    $('#checkoutStatus').textContent='Жіберілуде…';
    try {
      const order = await api('/orders',{method:'POST',body:JSON.stringify({...body,request_key:requestKey})});
      store.set(key, emptyCart());
      if(currentCart!==cart || version!==cartVersion)return;
      cart=emptyCart();refreshCartCount();
      $('#cartTitle').textContent='Тапсырыс қабылданды';
      $('#cartContent').innerHTML=`<p role="status"><strong>${escapeHtml(order.order_number)}</strong> · ${orderLabels[order.status]}</p>
        <p>Жалпы сома ${formatPrice(order.total_price)}. Төлем алу кезінде.</p>
        <button class="primary-button" id="openMyOrders">Тапсырыстарымды көру</button>`;
      $('#openMyOrders').onclick=()=>{cartDialog.close();navigate('orders')};
      $('#openMyOrders').focus();
    } catch(error) {
      if(version===cartVersion){$('#checkoutStatus').textContent='';$('#checkoutError').textContent=error.message}
    } finally {
      if(version===cartVersion){
        cartBusy=false;
        $('#closeCart').disabled=false;
        controls.forEach(control=>control.disabled=false);
      }
    }
  };
}

function orderSteps(order){
  return ['pending','confirmed','preparing',
    order.fulfillment_type==='pickup'?'ready_for_pickup':'out_for_delivery','completed'];
}

function orderCard(order,admin){
  const steps = orderSteps(order), index = steps.indexOf(order.status);
  const next = index >= 0 ? steps[index+1] : null;
  const itemLines=order.items.map(line=>`<li>
    <div><strong>${escapeHtml(line.food_name)}</strong><small>${line.quantity} × ${formatPrice(line.unit_price)}</small></div>
    <b>${formatPrice(line.subtotal)}</b>
  </li>`).join('');
  const orderTime = order.scheduled_at ? localDate.format(new Date(order.scheduled_at)) : 'Мүмкіндігінше тез';
  const scheduleBadge = order.order_type === 'scheduled'
    ? `<span class="order-badge scheduled">Жоспарланған · ${escapeHtml(orderTime)}</span>`
    : '<span class="order-badge asap">Қазір (ASAP)</span>';
  const created = localDate.format(new Date(order.created_at));
  const cancellation = order.status==='pending' || (admin&&!terminalOrder(order.status));
  return `<details class="order-card" data-order-detail="${order.id}"><summary>
    <div><strong>${escapeHtml(order.order_number)}</strong> <span>${escapeHtml(order.restaurant.name)}</span>
      <small>${scheduleBadge} · ${fulfillmentLabel(order.fulfillment_type)}</small></div>
    <div><span class="order-status status-${order.status}">${orderLabels[order.status]}</span><b>${formatPrice(order.total_price)}</b></div>
  </summary><div class="order-details">
    ${index>=0?`<ol class="order-progress" aria-label="Тапсырыс барысы">${steps.map((step,i)=>`<li class="${i<=index?'reached':''}" ${i===index?'aria-current="step"':''}>${orderLabels[step]}</li>`).join('')}</ol>`:''}
    <ul class="cart-lines">${itemLines}</ul>
    <dl class="order-facts">
      ${admin?`<div><dt>Клиент</dt><dd>${escapeHtml(order.customer.username)} · ${escapeHtml(order.customer.email)}</dd></div>`:''}
      <div><dt>Құрылған күні</dt><dd>${created} · Алматы уақыты</dd></div>
      <div><dt>Тапсырыс уақыты</dt><dd>${escapeHtml(orderTime)}${order.scheduled_at?' · Жоспарланған · Алматы уақыты':''}</dd></div>
      <div><dt>Мекенжай</dt><dd>${escapeHtml(order.address)}</dd></div>
      ${order.pickup_location?`<div><dt>Алып кету орны</dt><dd>${escapeHtml(locationLabel(order.pickup_location))}</dd></div>`:''}
      ${order.delivery_meeting_point?`<div><dt>Кездесу орны</dt><dd>${meetingLabels[order.delivery_meeting_point]}</dd></div>`:''}
      ${order.delivery_instructions?`<div><dt>Жеткізу нұсқауы</dt><dd>${escapeHtml(order.delivery_instructions)}</dd></div>`:''}
      ${order.notes?`<div><dt>Ескертпе</dt><dd>${escapeHtml(order.notes)}</dd></div>`:''}
      <div><dt>Төлем</dt><dd>Төлем алу кезінде</dd></div>
    </dl>
    ${order.fulfillment_type==='delivery'?'<p class="demo-note">Демо жеткізу · тапсырыс мейрамханаға жіберілмейді.</p>':''}
    <div class="dialog-actions">
      ${cancellation?`<button class="outline-button danger-button" type="button" data-order-status="cancelled" data-order-id="${order.id}">Тапсырыстан бас тарту</button>`:''}
      ${admin&&next?`<button class="primary-button" type="button" data-order-status="${next}" data-order-id="${order.id}">${order.status==='pending'?'Растау':orderLabels[next]}</button>`:''}
    </div>
  </div></details>`;
}

const openedOrders = root => new Set($$('details[open]',root).map(detail=>detail.dataset.orderDetail));
function keepOpen(root,ids){
  $$('details',root).forEach(detail=>detail.open=ids.has(detail.dataset.orderDetail));
}
function orderError(root,error,retry){
  root.textContent = error.message+' ';
  const button = document.createElement('button');
  button.className = 'outline-button';
  button.textContent = 'Қайта көру';
  button.onclick = retry;
  root.append(button);
}

const myOrdersRoot = $('#ordersLists'), myOrdersMessage = $('#ordersMessage');
let currentOrders = [], currentOrderSignature = '', orderTimer, myOrdersRequest = 0;
let updatingMyOrder = false;

function stopOrderPolling(){clearTimeout(orderTimer)}
function scheduleOrderPolling(){
  stopOrderPolling();
  if (activePage()==='orders' && !document.hidden && currentOrders.some(order=>!terminalOrder(order.status))) {
    orderTimer=setTimeout(()=>fetchMyOrders(false),20_000);
  }
}

async function fetchMyOrders(showLoading=true){
  if(activePage()!=='orders'||!ME||document.hidden||updatingMyOrder)return;
  stopOrderPolling();
  const version=++myOrdersRequest, userId=ME.id;
  if(showLoading) myOrdersMessage.textContent='Тапсырыстар жүктелуде…';
  try{
    const orders=await api('/orders/me');
    if(version!==myOrdersRequest||ME?.id!==userId||activePage()!=='orders')return;
    currentOrders=orders;
    myOrdersMessage.textContent='';
    const signature=JSON.stringify(orders);
    if(signature!==currentOrderSignature){
      const open=openedOrders(myOrdersRoot);
      currentOrderSignature=signature;
      const section=(title,list)=>`<section class="order-section"><h2>${title}</h2><div class="order-list">${list.map(order=>orderCard(order,false)).join('')||'<p class="empty-state">Тапсырыс жоқ.</p>'}</div></section>`;
      myOrdersRoot.innerHTML=section('Белсенді тапсырыстар',orders.filter(order=>!terminalOrder(order.status)))+
        section('Тапсырыс тарихы',orders.filter(order=>terminalOrder(order.status)));
      keepOpen(myOrdersRoot,open);
    }
  }catch(error){
    if(version===myOrdersRequest&&ME?.id===userId&&activePage()==='orders'){
      orderError(myOrdersMessage,error,()=>fetchMyOrders());
    }
  }finally{
    if(version===myOrdersRequest)scheduleOrderPolling();
  }
}

myOrdersRoot.addEventListener('click',async event=>{
  const button = event.target.closest('[data-order-status]');
  if(!button||updatingMyOrder||!await askConfirm('Осы тапсырыстан бас тартасыз ба?', 'Бас тарту', true))return;
  updatingMyOrder=true;
  myOrdersRequest++;
  stopOrderPolling();
  await withButton(button,async()=>{
    await api(`/orders/${button.dataset.orderId}/cancel`,{method:'PATCH'});
    toast('Тапсырыстан бас тартылды');
  });
  updatingMyOrder=false;
  await fetchMyOrders(false);
});

let adminMenu = [], adminRestaurants = [], adminLocations = [], adminRequest = 0, menuRequest = 0;
const adminFilters = $('#adminFilters'), adminOrdersRoot = $('#adminOrdersList');
const adminMessage = $('#adminOrdersMessage'), adminMenuMessage = $('#adminMenuMessage');
const adminStatusFilter = $('#adminStatusFilter');
adminStatusFilter.innerHTML=option('','Барлығы')+Object.entries(orderLabels).map(([key,label])=>option(key,label)).join('');

async function fetchProviders(){
  const restaurants=await api('/restaurants');
  adminRestaurants=restaurants;
  const element=$('#adminRestaurantFilter'), previous=element.value;
  element.innerHTML=option('','Барлығы')+restaurants.map(provider=>option(provider.id,provider.name)).join('');
  element.value=previous;
  return restaurants;
}

async function fetchAdminOrders(){
  if(ME?.role!=='admin')return;
  const version=++adminRequest, userId=ME.id;
  const params=new URLSearchParams([...new FormData(adminFilters)].filter(([,value])=>value));
  adminMessage.textContent='Тапсырыстар жүктелуде…';
  const submit=$('button[type="submit"]',adminFilters);
  submit.disabled=true;
  try{
    const result=await api('/admin/orders?'+params);
    if(version!==adminRequest||ME?.id!==userId)return;
    const open=openedOrders(adminOrdersRoot);
    adminMessage.textContent='';
    $('#orderStats').innerHTML=Object.entries(orderLabels).filter(([key])=>key!=='cancelled').map(([key,label])=>
      `<div><strong>${result.counts[key]||0}</strong><span>${label}</span></div>`).join('');
    adminOrdersRoot.innerHTML=result.orders.map(order=>orderCard(order,true)).join('')||'<p class="empty-state">Тапсырыс табылмады.</p>';
    keepOpen(adminOrdersRoot,open);
  }catch(error){
    if(version===adminRequest&&ME?.id===userId)orderError(adminMessage,error,fetchAdminOrders);
  }finally{if(version===adminRequest)submit.disabled=false;}
}

adminFilters.onsubmit=event=>{event.preventDefault();fetchAdminOrders()};
adminOrdersRoot.addEventListener('click',async event=>{
  const button=event.target.closest('[data-order-status]');
  if(!button||button.disabled)return;
  const status=button.dataset.orderStatus;
  if(status==='cancelled'&&!await askConfirm('Осы тапсырыстан бас тарту керек пе?', 'Бас тарту', true))return;
  const buttons=$$('button[data-order-status]',button.closest('.order-card'));
  if(buttons.some(control=>control.disabled))return;
  buttons.forEach(control=>control.disabled=true);
  try{
    await api(`/admin/orders/${button.dataset.orderId}/status`,{method:'PATCH',body:JSON.stringify({status})});
    toast('Тапсырыс күйі жаңартылды');
  }catch(error){showError(error)}finally{buttons.forEach(control=>control.disabled=false);}
  await fetchAdminOrders();
});

function showAdminTab(tab){
  for(const [name,id] of [['orders','Orders'],['menu','Menu'],['moderation','Moderation']]){
    $('#admin'+id+'Tab').setAttribute('aria-pressed',String(tab===name));
    $('#admin'+id+'Panel').hidden=tab!==name;
  }
  if(tab==='menu')fetchAdminMenu();
  if(tab==='moderation')loadModeration();
  if(tab==='orders'){
    fetchProviders().catch(showError);
    fetchAdminOrders();
  }
}
$('#adminOrdersTab').onclick=()=>showAdminTab('orders');
$('#adminMenuTab').onclick=()=>showAdminTab('menu');
$('#adminModerationTab').onclick=()=>showAdminTab('moderation');

const moderationSource=$('#moderationSource'), moderationList=$('#moderationList');
let moderationVersion=0;
async function loadModeration(){
  if(ME?.role!=='admin')return;
  const selected=moderationSource.value, userId=ME.id, version=++moderationVersion;
  if(!['confessions','lost-items','skills'].includes(selected))return;
  const status=$('#moderationStatus');
  status.textContent='Жүктелуде…';
  moderationList.replaceChildren();
  try{
    const items=await api('/'+selected);
    if(version!==moderationVersion||ME?.id!==userId)return;
    status.textContent=items.length?'':'Жарияланымдар жоқ.';
    moderationList.innerHTML=items.map(item=>`<article class="order-card menu-admin-row">
      <p>${escapeHtml(item.name||item.text)}</p>
      <button class="outline-button danger-button" type="button" data-moderate-id="${item.id}">Өшіру</button>
    </article>`).join('');
  }catch(error){
    if(version===moderationVersion&&ME?.id===userId)orderError(status,error,loadModeration);
  }
}
moderationSource.onchange=loadModeration;
moderationList.onclick=async event=>{
  const button=event.target.closest('[data-moderate-id]');
  if(!button||ME?.role!=='admin')return;
  const source=moderationSource.value;
  if(!['confessions','lost-items','skills'].includes(source))return;
  if(!await askConfirm('Осы жарияланымды өшіру керек пе?','Өшіру',true))return;
  await withButton(button,async()=>{
    await api('/'+source+'/'+button.dataset.moderateId,{method:'DELETE'});
    await Promise.all([loadModeration(),loadBackend()]);
    toast('Жарияланым өшірілді');
  });
};
document.addEventListener('birge:session',()=>{
  moderationVersion++;
  moderationList.replaceChildren();
  $('#moderationStatus').textContent='';
});

async function fetchAdminMenu(){
  if(ME?.role!=='admin')return;
  const version=++menuRequest, userId=ME.id;
  adminMenuMessage.textContent='Мәзір жүктелуде…';
  $('#newFoodButton').disabled=$('#restaurantHoursButton').disabled=true;
  try{
    const [menu,locations]=await Promise.all([api('/food'),api('/pickup-locations'),fetchProviders()]);
    if(version!==menuRequest||ME?.id!==userId)return;
    adminMenu=menu;
    adminLocations=locations;
    adminMenuMessage.textContent='';
    $('#adminMenuList').innerHTML=menu.map(item=>{
      const where=item.restaurant.fulfillment_type==='pickup'
        ? (item.pickup_locations.map(locationLabel).join(', ') || 'Алып кету орны жоқ')
        : 'Жеткізу · SDU University';
      return `<div class="order-card menu-admin-row">
      <div><strong>${escapeHtml(item.name)}</strong><small>${escapeHtml(item.canteen)} · ${formatPrice(item.price)} · ${item.available?'Қолда бар':'Тапсырысқа жабық'} · ${escapeHtml(where)}</small></div>
      <div class="dialog-actions"><button class="outline-button" data-edit-food="${item.id}" type="button">Өңдеу</button>
      ${item.available?`<button class="outline-button" data-deactivate-food="${item.id}" type="button">Өшіру</button>`:`<button class="outline-button" data-activate-food="${item.id}" type="button">Қосу</button>`}</div>
    </div>`;
    }).join('')||'<p class="empty-state">Мәзір бос.</p>';
    $('#newFoodButton').disabled=$('#restaurantHoursButton').disabled=!adminRestaurants.length;
  }catch(error){
    if(version===menuRequest&&ME?.id===userId)orderError(adminMenuMessage,error,fetchAdminMenu);
  }
}

function foodEditor(item){
  const selected = item?.restaurant.id ?? adminRestaurants[0]?.id;
  openDetail(`<h2 id="detailTitle">${item?'Тағамды өңдеу':'Тағам қосу'}</h2>
    <form id="foodEditor">
      <label class="order-field">Атауы<input name="name" maxlength="100" required value="${escapeHtml(item?.name||'')}"></label>
      <label class="order-field">Асхана / мейрамхана<select name="provider" required>${adminRestaurants.map(provider=>option(provider.id,provider.name)).join('')}</select></label>
      <label class="order-field">Санат<input name="category" maxlength="80" required value="${escapeHtml(item?.category||'')}"></label>
      <label class="order-field">Бағасы (₸)<input name="price" type="number" min="0.01" max="99999999.99" step="0.01" required value="${item?.price??''}"></label>
      <label class="order-field">Сипаттама<textarea name="description" maxlength="1000" rows="3">${escapeHtml(item?.description||'')}</textarea></label>
      <label class="order-field">Жергілікті фото жолы (міндетті емес)<input name="image_url" placeholder="/static/images/food/..." value="${escapeHtml(item?.image_url?.startsWith('/static/')?item.image_url:'')}"></label>
      <label class="order-field">Құрылғыдан фото таңдау<input name="photo" type="file" accept="image/jpeg,image/png,image/webp"><small>JPG, PNG, WebP · 4 МБ дейін</small></label>
      <label class="check-field"><input name="available" type="checkbox" ${item?.available===false?'':'checked'}> Тапсырысқа қолжетімді</label>
      <fieldset id="editPickupLocations"><legend>Алып кету орындары</legend>${adminLocations.map(location=>
        `<label class="check-field"><input type="checkbox" name="pickup" value="${location.id}" ${item?.pickup_location_ids.includes(location.id)?'checked':''}> ${escapeHtml(locationLabel(location))}</label>`).join('')}</fieldset>
      <p class="form-error" role="alert"></p><div class="dialog-actions"><button class="primary-button" type="submit">Сақтау</button></div>
    </form>`);
  const form=$('#foodEditor'), fields=form.elements;
  fields.provider.value=selected;
  const provider=()=>adminRestaurants.find(provider=>provider.id===Number(fields.provider.value));
  function syncLocations(){
    $('#editPickupLocations').hidden=provider()?.fulfillment_type!=='pickup';
  }
  fields.provider.onchange=syncLocations;
  syncLocations();
  form.onsubmit=event=>{
    event.preventDefault();
    const restaurant=provider();
    const locations=restaurant.fulfillment_type==='pickup' ?
      [...new FormData(form).getAll('pickup')].map(Number) : [];
    const body={name:fields.name.value.trim(),canteen:item?.restaurant.id===restaurant.id?item.canteen:restaurant.name,
      category:fields.category.value.trim(),price:fields.price.value,description:fields.description.value.trim(),
      available:fields.available.checked,pickup_location_ids:locations};
    let path=item?'/food/'+item.id:'/food', data=body;
    const photo=fields.photo.files[0];
    if(photo){
      if(photo.size>4*1024*1024){$('.form-error',form).textContent='Фотосурет 4 МБ-тан аспауы керек.';return}
      data=new FormData();
      data.append('details',JSON.stringify(body));
      data.append('photo',photo);
      path+='/with-photo';
    }else if(fields.image_url.value.trim()){
      body.image_url=fields.image_url.value.trim();
    }else if(item?.image_url.startsWith('/static/')){
      body.image_url='/static/images/food/placeholder.svg';
    }
    submitAdminForm(form,path,item?'PATCH':'POST',data,'Тағам сақталды');
  };
}

async function submitAdminForm(form,path,method,data,success){
  const button=$('button[type="submit"]',form);
  if(button.disabled)return;
  button.disabled=true;
  const errorBox=$('.form-error',form);
  errorBox.textContent='Сақталуда…';
  try{
    await api(path,{method,body:data instanceof FormData?data:JSON.stringify(data)});
    $('#detailDialog').close();
    toast(success);
    await Promise.all([loadFood(true),fetchAdminMenu()]);
  }catch(error){errorBox.textContent=error.message}
  finally{button.disabled=false}
}

$('#newFoodButton').onclick=()=>foodEditor(null);
$('#adminMenuList').addEventListener('click',async event=>{
  const edit=event.target.closest('[data-edit-food]');
  const deactivate=event.target.closest('[data-deactivate-food]');
  const activate=event.target.closest('[data-activate-food]');
  if(edit){foodEditor(adminMenu.find(item=>item.id===Number(edit.dataset.editFood)));return}
  if(activate && !activate.disabled){
    await withButton(activate,async()=>{
      await api('/food/'+activate.dataset.activateFood,{method:'PATCH',body:JSON.stringify({available:true})});
      await Promise.all([loadFood(true),fetchAdminMenu()]);
      toast('Тағам тапсырысқа ашылды');
    });
    return;
  }
  if(!deactivate||deactivate.disabled||!await askConfirm('Тағамды тапсырысқа жабу керек пе?', 'Өшіру', true))return;
  await withButton(deactivate,async()=>{
    await api('/food/'+deactivate.dataset.deactivateFood,{method:'PATCH',body:JSON.stringify({available:false})});
    await Promise.all([loadFood(true),fetchAdminMenu()]);
    toast('Тағам тапсырысқа жабылды');
  });
});

$('#restaurantHoursButton').onclick=()=>{
  openDetail(`<h2 id="detailTitle">Жұмыс уақыты · Алматы</h2>
    <form id="hoursEditor"><label class="order-field">Асхана / мейрамхана<select name="provider">${adminRestaurants.map(provider=>option(provider.id,provider.name)).join('')}</select></label>
      <div class="schedule-fields">
        <label class="order-field">Ашылуы<input name="opens_at" type="time" required></label>
        <label class="order-field">Жабылуы<input name="closes_at" type="time" required></label>
      </div>
      <label class="order-field">Дайындау уақыты (мин.)<input name="prep_minutes" type="number" min="1" max="720" required></label>
      <label class="check-field"><input type="checkbox" name="is_active"> Тапсырыс қабылдау</label>
      <p class="form-error" role="alert"></p><div class="dialog-actions"><button class="primary-button" type="submit">Сақтау</button></div>
    </form>`);
  const form=$('#hoursEditor'), fields=form.elements;
  function fillHours(){
    const provider=adminRestaurants.find(provider=>provider.id===Number(fields.provider.value));
    fields.opens_at.value=provider.opens_at.slice(0,5);
    fields.closes_at.value=provider.closes_at.slice(0,5);
    fields.prep_minutes.value=provider.prep_minutes;
    fields.is_active.checked=provider.is_active;
  }
  fillHours();
  fields.provider.onchange=fillHours;
  form.onsubmit=event=>{
    event.preventDefault();
    submitAdminForm(form,'/admin/restaurants/'+fields.provider.value,'PATCH',{
      opens_at:fields.opens_at.value,closes_at:fields.closes_at.value,
      prep_minutes:Number(fields.prep_minutes.value),is_active:fields.is_active.checked
    },'Жұмыс уақыты сақталды');
  };
};

document.addEventListener('birge:page',event=>{
  stopOrderPolling();
  if(event.detail==='orders')fetchMyOrders();
  if(event.detail==='admin')showAdminTab('orders');
});
document.addEventListener('visibilitychange',()=>{
  stopOrderPolling();
  if(!document.hidden && activePage()==='orders')fetchMyOrders(false);
});
document.addEventListener('birge:session',()=>{
  restoreCart();
  stopOrderPolling();
  myOrdersRequest++;
  currentOrders=[];
  currentOrderSignature='';
  adminRequest++;
  menuRequest++;
  adminMenu=[];
  adminRestaurants=[];
  adminLocations=[];
  for(const node of [myOrdersMessage,adminMessage,adminMenuMessage])node.replaceChildren();
  adminFilters.reset();
  $('button[type="submit"]',adminFilters).disabled=false;
});
restoreCart();
