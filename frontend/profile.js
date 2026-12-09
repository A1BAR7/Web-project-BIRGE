(() => {
  const categories = {
    hat: ['Бас киімдер', 'graduation-cap', [
      ['S бейсболкасы', 334, 0, 668, 322], ['Тоқылған бас киім', 315, 0, 668, 299],
      ['Академиялық бас киім', 282, 1, 747, 365], ['Панама', 319, 24, 711, 321],
    ]],
    clothes: ['Киім', 'shirt', [
      ['Бомбер SDU', 266, 411, 720, 758], ['Өрнекті жемпір', 259, 389, 721, 767],
      ['Торкөз жейде', 266, 414, 723, 774], ['Күртеше', 244, 394, 714, 785],
    ]],
    shoes: ['Аяқ киім', 'footprints', [
      ['Кеды', 293, 753, 654, 976], ['Бәтеңке', 303, 785, 647, 969],
      ['Кроссовки', 311, 817, 662, 992], ['Табан пішінді тәпішке', 289, 793, 656, 977],
    ]],
    acc: ['Аксессуарлар', 'glasses', [
      ['Көзілдірік', 335, 197, 698, 326], ['Шарф', 367, 385, 629, 687],
      ['ID карта', 369, 416, 602, 746],
    ]],
  };
  const stack = ['shoes', 'clothes', 'acc', 'hat'];
  const fields = ['full_name', 'faculty', 'major', 'year', 'phone', 'instagram', 'student_id'];
  const defaultProfile = () => ({
    full_name: '', faculty: '', major: '', year: null, phone: '', instagram: '', student_id: '',
    outfit: {hat: 2, clothes: 1, shoes: 1, acc: null},
  });
  const assetRoot = '/static/images/mascot/';
  const preview = $('#wardrobePreview');
  const editDialog = $('#studentEditDialog');
  const cardDialog = $('#studentCardDialog');
  const editForm = $('#studentEditForm');
  const schoolOptions = new Set([...editForm.elements.faculty.options].map(option => option.value));
  const grid = $('#wardrobeGrid');
  const filters = $('#wardrobeFilters');
  const tabbar = $('.mobile-tabbar');
  const profilePage = $('#page-profile');
  const status = $('#studentSyncStatus');
  const faces = [$('#studentCardFace'), $('#studentCardLarge')];
  let account = null;
  let wardrobeFilter = 'all';
  let afterTabLogin = null;

  const file = (layer, number) => `${assetRoot}${layer}_${number}.png`;

  function withoutHeadphones(outfit) {
    return outfit?.acc === 4 ? {...outfit, acc: null} : outfit;
  }

  function renderMascot(stage, outfit) {
    const layerSources = [['base', assetRoot + 'base_mascot.png']];
    for (const layer of stack) {
      const number = outfit[layer];
      if (categories[layer][2][number - 1]) layerSources.push([layer, file(layer, number)]);
    }
    for (const image of stage.children) {
      image.hidden = !layerSources.some(([layer]) => layer === image.dataset.layer);
    }
    for (const [layer, url] of layerSources) {
      let image = $(`[data-layer="${layer}"]`, stage);
      if (!image) {
        image = new Image();
        image.alt = '';
        image.dataset.layer = layer;
        stage.append(image);
      }
      if (image.getAttribute('src') !== url) image.src = url;
      image.hidden = false;
    }
  }

  function renderCard() {
    const profile = account.profile;
    const badge = $('#studentIdBadge');
    badge.hidden = !profile.student_id;
    badge.textContent = profile.student_id ? `ID: ${profile.student_id}` : '';
    for (const face of faces) {
      for (const field of $$('[data-card-field]', face)) {
        const name = field.dataset.cardField;
        const value = name === 'faculty' && !schoolOptions.has(profile[name]) ? '' : profile[name];
        field.textContent = value
          ? (name === 'instagram' && !value.startsWith('@') ? '@' + value : value)
          : (name === 'full_name' ? ME.username : '—');
      }
      renderMascot($('.mascot-stage', face), profile.outfit);
      const codes = $('.student-codes', face);
      const id = profile.student_id;
      codes.hidden = !id;
      if ((codes.dataset.studentId || '') === id) continue;
      codes.dataset.studentId = id;
      const barcode = $('.student-barcode', codes);
      const qr = $('.student-qr', codes);
      if (!id) {
        barcode.replaceChildren();
        qr.replaceChildren();
        continue;
      }
      JsBarcode(barcode, id, {format: 'CODE128', displayValue: false, margin: 0, marginLeft: 24, marginRight: 24, width: 2, height: 44});
      barcode.removeAttribute('style');
      barcode.setAttribute('preserveAspectRatio', 'none');
      const code = qrcode(0, 'M');
      code.addData(id, 'Numeric');
      code.make();
      qr.innerHTML = code.createSvgTag({cellSize: 4, margin: 16, scalable: true});
      $('svg', qr).setAttribute('aria-hidden', 'true');
    }
  }

  function renderWardrobe() {
    for (const button of filters.children) {
      button.setAttribute('aria-pressed', String(button.dataset.filter === wardrobeFilter));
    }
    for (const button of grid.children) {
      const {layer, item} = button.dataset;
      button.hidden = wardrobeFilter !== 'all' && layer !== wardrobeFilter;
      button.setAttribute('aria-pressed', String(account.draft[layer] === Number(item)));
    }
    renderMascot(preview, account.draft);
    const items = stack.map(layer => categories[layer][2][account.draft[layer] - 1]?.[0]).filter(Boolean);
    preview.setAttribute('aria-label', items.length ? `Маскот. Таңдалған бұйымдар: ${items.join(', ')}` : 'Маскотта гардероб бұйымдары жоқ');
  }

  function cache(ctx) {
    try {
      localStorage.setItem(ctx.key, JSON.stringify({profile: ctx.profile, pending: ctx.pending}));
      return true;
    } catch {
      return false;
    }
  }

  function syncStatus(ctx) {
    status.hidden = !ctx.pending && !ctx.loadFailed;
    $('span', status).textContent = ctx.pending
      ? (ctx.sending ? 'Синхрондалуда…' : ctx.error)
      : 'Сервер қолжетімсіз. Жеке парақшаның осы құрылғыда сақталған нұсқасы көрсетілді.';
    $('button', status).hidden = ctx.sending;
  }

  async function flush(ctx) {
    if (ctx.sending || !ctx.pending) return;
    ctx.sending = true;
    syncStatus(ctx);
    try {
      while (ctx === account && ctx.pending) {
        const sent = ctx.pending;
        try {
          const synced = await api('/api/profile', {method: 'PUT', body: JSON.stringify(sent)});
          if (ctx !== account) return;
          if (ctx.pending === sent) {
            ctx.profile = synced;
            ctx.pending = null;
            ctx.loadFailed = false;
            if (!ctx.draftChanged) ctx.draft = {...synced.outfit};
            cache(ctx);
            renderCard();
            renderWardrobe();
            if (ctx.successMessage) toast(ctx.successMessage);
            ctx.successMessage = null;
          }
        } catch (error) {
          if (ctx !== account) return;
          if (ctx.pending !== sent) continue;
          ctx.error = error.status === 422 ? 'Сервер жеке парақша деректерін қабылдамады.' : ctx.backedUp
            ? 'Осы құрылғыда сақталды. Сервермен синхрондау күтілуде.'
            : 'Сервер қолжетімсіз. Өзгерістер бет жабылғанға дейін сақталады.';
          break;
        }
      }
    } finally {
      ctx.sending = false;
      if (ctx === account) syncStatus(ctx);
    }
  }

  async function load(ctx) {
    if (ctx.pending) return flush(ctx);
    if (ctx.loading) return;
    const before = ctx.profile;
    ctx.loading = true;
    try {
      const profile = await api('/api/profile');
      if (ctx !== account || ctx.profile !== before) return;
      ctx.profile = profile;
      ctx.loadFailed = false;
      if (!ctx.draftChanged) ctx.draft = {...profile.outfit};
      cache(ctx);
      renderCard();
      renderWardrobe();
    } catch {
      if (ctx === account && ctx.profile === before) ctx.loadFailed = true;
    } finally {
      ctx.loading = false;
      if (ctx === account) syncStatus(ctx);
    }
  }

  function save(patch, message) {
    const ctx = account;
    ctx.profile = {...ctx.profile, ...patch};
    ctx.pending = {...ctx.pending, ...patch};
    ctx.backedUp = cache(ctx);
    ctx.successMessage = message;
    renderCard();
    flush(ctx);
  }

  function resetAccount() {
    for (const dialog of [editDialog, cardDialog]) if (dialog.open) dialog.close();
    editForm.reset();
    const user = ME;
    if (!user) {
      account = null;
      $('#studentIdBadge').hidden = true;
      $('#studentIdBadge').textContent = '';
      for (const face of faces) face.replaceChildren();
      status.hidden = true;
      return;
    }
    const key = 'birge_student_profile_v1_' + user.id;
    let cached;
    try { cached = JSON.parse(localStorage.getItem(key)); } catch {}
    const defaults = defaultProfile();
    const profile = {...defaults, ...cached?.profile, outfit: {...defaults.outfit, ...withoutHeadphones(cached?.profile?.outfit)}};
    const pending = cached?.pending || null;
    if (pending?.outfit) pending.outfit = withoutHeadphones(pending.outfit);
    if (pending && !schoolOptions.has(pending.faculty)) delete pending.faculty;
    account = {
      key, profile, pending, backedUp: Boolean(cached),
      draft: {...profile.outfit}, loadFailed: false,
      error: 'Осы құрылғыда сақталды. Сервермен синхрондау күтілуде.',
    };
    wardrobeFilter = 'all';
    for (const face of faces) face.replaceChildren($('#studentCardTemplate').content.cloneNode(true));
    renderCard();
    renderWardrobe();
    syncStatus(account);
    load(account);
  }

  const filterItems = [['all', 'Барлығы', 'layout-grid'], ...Object.entries(categories).map(([key, [name, symbol]]) => [key, name, symbol])];
  filters.innerHTML = filterItems.map(([key, name, symbol]) =>
    `<button type="button" data-filter="${key}">${icon(symbol)}<span>${name}</span></button>`).join('');
  for (const [layer, [, , items]] of Object.entries(categories)) {
    for (const [index, [name, left, top, right, bottom]] of items.entries()) {
      const size = Math.max(right - left, bottom - top) / 0.84;
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.layer = layer;
      button.dataset.item = index + 1;
      button.innerHTML = `<span class="wardrobe-icon"><img alt="" loading="lazy"></span>
        <span class="wardrobe-item-name">${name}</span><span class="wardrobe-check">${icon('check')}</span>`;
      const image = $('img', button);
      image.src = file(layer, index + 1);
      image.style.setProperty('--thumb-size', `${100000 / size}%`);
      image.style.setProperty('--thumb-x', `${50 - (left + right) * 50 / size}%`);
      image.style.setProperty('--thumb-y', `${50 - (top + bottom) * 50 / size}%`);
      grid.append(button);
    }
  }
  status.innerHTML = '<span></span> <button type="button">Қайталап көру</button>';
  $('button', status).onclick = () => { if (account) load(account); };

  filters.onclick = event => {
    const button = event.target.closest('[data-filter]');
    if (!button || !account) return;
    wardrobeFilter = button.dataset.filter;
    renderWardrobe();
  };
  grid.onclick = event => {
    const button = event.target.closest('[data-item]');
    if (!button || !account) return;
    const layer = button.dataset.layer;
    const item = Number(button.dataset.item);
    account.draft[layer] = account.draft[layer] === item ? null : item;
    account.draftChanged = true;
    renderWardrobe();
  };
  $('#wardrobeSave').onclick = () => {
    if (!account) return;
    account.draftChanged = false;
    save({outfit: {...account.draft}}, 'Маскот бейнесі картаға сақталды');
  };
  $('#studentCardOpen').onclick = () => { if (account) cardDialog.showModal(); };
  $('#studentCardEdit').onclick = () => {
    if (!account) return;
    for (const field of fields) editForm.elements[field].value = account.profile[field] ?? '';
    if (!schoolOptions.has(account.profile.faculty)) editForm.elements.faculty.value = '';
    editDialog.showModal();
  };
  editForm.onsubmit = event => {
    event.preventDefault();
    if (!account) return;
    const patch = Object.fromEntries(new FormData(editForm));
    for (const field of fields) patch[field] = patch[field].trim();
    patch.year = patch.year ? Number(patch.year) : null;
    editDialog.close();
    save(patch, 'Карта деректері сақталды');
  };
  for (const button of $$('[data-close-student-dialog]')) {
    button.onclick = () => button.closest('dialog').close();
  }
  editDialog.addEventListener('click', event => { if (event.target === editDialog) editDialog.close(); });

  function showSettings() {
    const title = $('#profileAccountTitle');
    title.focus({preventScroll: true});
    title.scrollIntoView({block: 'start'});
    setCurrentTab($('[data-profile-settings]', tabbar));
  }
  function setCurrentTab(current) {
    for (const button of tabbar.children) {
      if (button === current) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
  }
  for (const button of $$('[data-profile-settings]')) {
    button.onclick = () => {
      afterTabLogin = 'settings';
      navigate('profile');
    };
  }
  $('[data-bottom-schedule]').onclick = () => {
    afterTabLogin = 'schedule';
    navigate('academic');
  };
  document.addEventListener('birge:page', event => {
    const page = event.detail;
    setCurrentTab(page === 'academic' ? $('[data-bottom-schedule]') : $(`[data-go="${page}"]`, tabbar));
    if (page === 'profile') {
      if (!account) resetAccount();
      if (account) load(account);
      if (afterTabLogin === 'settings') showSettings();
    }
    if (page === 'academic' && afterTabLogin === 'schedule') $('[data-ac-tab="calendar"]').click();
    afterTabLogin = null;
  });
  document.addEventListener('birge:session', resetAccount);
  window.addEventListener('online', () => { if (account) load(account); });
  if (ME) resetAccount();
})();
