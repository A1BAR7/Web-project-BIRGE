/* Presentation helpers only. API calls and business decisions live in script.js. */
function setNavOpen(open) {
  document.body.classList.toggle('nav-open', open);
  $('#mobileMenu').setAttribute('aria-expanded', String(open));
  $('#navScrim').hidden = !open;
  if (open) ($('.nav-link.active') || $('.nav-link')).focus();
}
$('#mobileMenu').addEventListener('click', () => setNavOpen(!document.body.classList.contains('nav-open')));
$('#navScrim').addEventListener('click', () => setNavOpen(false));
const mobileLayout = matchMedia('(max-width: 760px)');
mobileLayout.addEventListener('change', () => setNavOpen(false));
document.addEventListener('keydown', event => {
  if (!document.body.classList.contains('nav-open')) return;
  if (event.key === 'Escape') {
    setNavOpen(false);
    $('#mobileMenu').focus();
  }
  if (event.key === 'Tab') {
    const nodes = $$('a[href], button', $('#sidebar')).filter(node => !node.hidden);
    if (event.shiftKey && document.activeElement === nodes[0]) {
      event.preventDefault(); nodes.at(-1).focus();
    } else if (!event.shiftKey && document.activeElement === nodes.at(-1)) {
      event.preventDefault(); nodes[0].focus();
    }
  }
});

function presentAction({title, description = '', field = null, choices}) {
  const dialog = $('#actionDialog');
  if (dialog.open) return Promise.resolve(null);
  const previousFocus = document.activeElement;
  dialog.returnValue = '';
  $('#actionTitle').textContent = title;
  const fields = $('#actionFields');
  fields.replaceChildren();
  if (description) {
    const paragraph = document.createElement('p');
    paragraph.textContent = description;
    fields.append(paragraph);
  }
  let input;
  if (field) {
    const group = document.createElement('div');
    group.className = 'form-field';
    const label = document.createElement('label');
    label.htmlFor = 'actionInput';
    label.textContent = field.label;
    input = document.createElement('textarea');
    input.id = 'actionInput';
    input.value = field.value || '';
    input.required = true;
    input.minLength = field.minLength || 3;
    input.maxLength = field.maxLength || 300;
    group.append(label, input);
    fields.append(group);
  }
  const actions = $('#actionButtons');
  actions.replaceChildren();
  actions.classList.toggle('choice-actions', choices.length > 2 && !field);
  choices.forEach(choice => {
    const button = document.createElement('button');
    button.type = choice.id === 'submit' ? 'submit' : 'button';
    button.className = choice.primary ? 'primary-button' : 'outline-button';
    if (choice.danger) button.classList.add('danger-button');
    button.textContent = choice.label;
    if (button.type === 'button') button.onclick = () => dialog.close(choice.id);
    actions.append(button);
  });
  $('#actionForm').onsubmit = event => {
    event.preventDefault();
    if (input && input.value.trim().length < input.minLength) {
      input.setCustomValidity(`Кемінде ${input.minLength} таңба енгізіңіз`);
      input.reportValidity();
      return;
    }
    dialog.close('submit');
  };
  if (input) input.oninput = () => input.setCustomValidity('');
  $('#closeAction').onclick = () => dialog.close('cancel');
  dialog.showModal();
  (input || actions.querySelector('button')).focus();
  return new Promise(resolve => dialog.addEventListener('close', () => {
    const result = dialog.returnValue;
    if (previousFocus?.isConnected) previousFocus.focus();
    resolve(result === 'submit' && input ? input.value.trim() : result || 'cancel');
  }, {once: true}));
}

async function askConfirm(title, label = 'Растау', danger = false) {
  return await presentAction({title, choices: [
    {id: 'cancel', label: 'Болдырмау'},
    {id: 'confirm', label, primary: true, danger}
  ]}) === 'confirm';
}

async function askText(title, value) {
  const result = await presentAction({title, field: {label: 'Хабарлама', value, minLength: 3, maxLength: 300}, choices: [
    {id: 'cancel', label: 'Болдырмау'}, {id: 'submit', label: 'Жіберу', primary: true}
  ]});
  return result === 'cancel' || result === null ? null : result;
}

async function askSocialContact(optional = false) {
  const platform = await presentAction({title:'Байланыс тәсілін таңдаңыз', choices:[
    {id:'telegram', label:'Telegram'}, {id:'instagram', label:'Instagram'},
    ...(optional ? [{id:'skip', label:'Байланыс дерегінсіз'}] : []),
    {id:'cancel', label:'Болдырмау'}
  ]});
  if (platform === 'cancel') return null;
  if (platform === 'skip') return {};
  const handle = await presentAction({title:platform === 'telegram' ? 'Telegram атыңыз' : 'Instagram атыңыз',
    field:{label:'Пайдаланушы аты', value:'', minLength:1, maxLength:31},
    choices:[{id:'cancel', label:'Болдырмау'}, {id:'submit', label:'Жалғастыру', primary:true}]
  });
  if (handle === 'cancel') return null;
  if (!/^@?[a-zA-Z0-9_.]{1,30}$/.test(handle)) {
    toast('Пайдаланушы атын тексеріңіз');
    return null;
  }
  return {platform, handle};
}

async function choosePublication() {
  const type = await presentAction({title: 'Қай бөлімге жариялайсыз?', choices: [
    {id: 'lost', label: 'Lost & Found — зат жариялау'},
    {id: 'skill', label: 'SkillQos — дағды ұсыну'},
    {id: 'confess', label: 'Ishimde — анонимді жазба'}
  ]});
  if (type === 'lost' || type === 'skill') openModal(type);
  else if (type === 'confess') { navigate('confess'); $('#confessInput').focus(); }
}

let campusPickupId = 'red';
function renderHomeMenu() {
  const target = $('#heroMenu');
  const filters = $('#campusPickup');
  const choices = [['red', 'SDU RedCanteen'], ['maki', 'Maki Maki']];
  const pickupMarkup = choices.map(([id, label]) => `<button type="button" data-campus-pickup="${id}" aria-pressed="${id === campusPickupId}">${icon(id === 'red' ? 'map-pin' : 'utensils')}${label}</button>`).join('');
  if (filters.dataset.markup !== pickupMarkup) {
    filters.innerHTML = pickupMarkup;
    filters.dataset.markup = pickupMarkup;
  }
  if (!homeFoodItems.length) {
    target.innerHTML = `<p class="campus-empty">${foodLoading ? 'Мәзір жүктелуде…' : foodError ? 'Мәзірді Däm бөлімінде қайта жүктеңіз.' : 'Мәзір әзірге бос.'}</p>`;
    return;
  }
  const candidates = homeFoodItems.filter(item => campusPickupId === 'maki'
    ? item.canteen.toLowerCase() === 'maki maki'
    : item.pickup_locations.some(place => place.is_active && place.floor === 1))
    .sort((a, b) => Number(canOrderFood(b)) - Number(canOrderFood(a)) ||
      Number(b.image_kind !== 'placeholder') - Number(a.image_kind !== 'placeholder') ||
      Number(a.category === 'Combo') - Number(b.category === 'Combo')).slice(0, 3);
  target.innerHTML = candidates.length ? candidates.map(item => `<article class="campus-dish">
    <button type="button" class="campus-dish-detail" data-hero-food="${item.id}">
      <span class="campus-dish-cover"><img src="${escapeHtml(assetUrl(item.image_url))}" alt="" width="240" height="152" />
      ${item.image_kind === 'representative' ? '<small>Үлгі фото</small>' : ''}</span>
      <strong>${escapeHtml(item.name)}</strong>
    </button><div class="campus-dish-base"><b>${formatPrice(item.price)}</b>
      <button type="button" class="icon-button" data-add-food="${item.id}" aria-label="${escapeHtml(item.name)} — себетке қосу"
        ${canOrderFood(item) ? '' : 'disabled'}>${icon('plus')}</button>
    </div></article>`).join('') : '<p class="campus-empty">Бұл орында тағам әзірге қолжетімсіз.</p>';
  imageFallbacks(target);
}
$('#campusPickup').addEventListener('click', event => {
  const button = event.target.closest('[data-campus-pickup]');
  if (!button) return;
  campusPickupId = button.dataset.campusPickup;
  renderHomeMenu();
  $(`[data-campus-pickup="${campusPickupId}"]`, $('#campusPickup'))?.focus({preventScroll:true});
});
$('#heroMenu').addEventListener('click', event => {
  const item = event.target.closest('[data-hero-food]');
  if (item) showFoodDetail(Number(item.dataset.heroFood));
});
