(() => {
  const bell = $('#notificationButton');
  const popover = $('#notificationPopover');
  const page = $('#page-notifications');
  const preview = $('#notificationPreview');
  const historyList = $('#notificationPageList');
  const count = $('#notificationCount');
  const pageStatus = $('#notificationPageStatus');
  const previewStatus = $('#notificationPopoverStatus');
  const settingStatus = $('#notificationSettingsStatus');
  const reminderInput = $('#reminderMinutes');
  const reminderSave = $('#reminderSave');
  const pushStatus = $('#notificationPushStatus');
  const enablePush = $('#notificationEnable');
  const disablePush = $('#notificationDisable');
  const more = $('#notificationMore');
  const dates = new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Almaty', dateStyle:'short', timeStyle:'short'});
  const escape = escapeHtml;
  let notices = [];
  let before = null;
  let preferences = null;
  let loading = false;
  let refreshing = false;
  let generation = 0;

  function localDevice() {
    const device = store.get('notification_device', null);
    return device?.owner === ME?.id && device?.id ? device.id : null;
  }
  const supportsPush = () => window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  const activeHistory = () => page.classList.contains('active');
  function row(item) {
    const key = escape(item.activity_key || '');
    const id = escape(item.id);
    const contact = /^https:\/\/(?:t\.me|www\.instagram\.com)\/[A-Za-z0-9_.]{1,30}$/.test(item.contact_url || '')
      ? new URL(item.contact_url) : null;
    return `<li class="notification-item">
      <button type="button" data-notice-open="${id}" data-notice-key="${key}">${escape(item.title)}</button>
      <p>${escape(item.message)}</p>
      ${contact ? `<a class="notification-contact" href="${escape(contact.href)}" target="_blank" rel="noopener noreferrer">${contact.hostname === 't.me' ? 'Telegram' : 'Instagram'} · @${escape(contact.pathname.slice(1))}</a>` : ''}
      <span class="academic-meta">${escape(dates.format(new Date(item.created_at)))}</span>
      ${item.is_read ? '' : `<span class="academic-tag academic-tag--unread">Оқылмаған</span>
        <button class="text-button notification-read" type="button" data-notice-read="${id}" aria-label="${escape(item.title)} оқылды деп белгілеу">Оқылды деп белгілеу</button>`}
    </li>`;
  }
  function renderList(target, items) {
    target.innerHTML = items.length ? `<ul class="notification-items">${items.map(row).join('')}</ul>`
      : '<p class="academic-empty">Әзірге хабарлама жоқ.</p>';
  }
  function updateCount(value) {
    count.hidden = value === 0;
    count.textContent = value > 99 ? '99+' : String(value || '');
    bell.setAttribute('aria-label', value ? `Хабарламалар, оқылмағаны ${value}` : 'Хабарламалар');
  }
  function closePopover() {
    popover.hidden = true;
    bell.setAttribute('aria-expanded','false');
  }
  async function badge() {
    if (!ME) return;
    const id = generation;
    try {
      const result = await api('/notifications/unread-count');
      if (id === generation) updateCount(result.count);
    } catch {
      // The existing counter stays visible until a valid response arrives.
    }
  }
  async function refreshDue() {
    if (!ME || refreshing) return;
    const id = generation;
    refreshing = true;
    try {
      await api('/notifications/refresh', {method:'POST'});
    } catch {
      // The inbox remains usable when a refresh fails.
    } finally {
      if (id === generation) {
        refreshing = false;
        await badge();
      }
    }
  }
  async function loadPreview() {
    const id = generation;
    previewStatus.textContent = 'Жүктелуде…';
    try {
      const result = await api('/notifications?limit=5');
      if (id !== generation) return;
      renderList(preview, result.items);
      previewStatus.textContent = '';
    } catch {
      if (id === generation) previewStatus.textContent = 'Хабарламаларды жүктеу мүмкін болмады.';
    }
  }
  async function loadHistory(append = false) {
    if (loading || !ME) return;
    const id = generation;
    loading = true;
    more.disabled = true;
    pageStatus.textContent = 'Жүктелуде…';
    try {
      const suffix = append && before ? '&before=' + encodeURIComponent(before) : '';
      const result = await api('/notifications?limit=20' + suffix);
      if (id !== generation) return;
      notices = append ? [...notices, ...result.items] : result.items;
      before = result.next_before;
      more.hidden = !before;
      renderList(historyList, notices);
      pageStatus.textContent = '';
    } catch {
      if (id === generation) pageStatus.textContent = 'Хабарламаларды жүктеу мүмкін болмады.';
    } finally {
      if (id === generation) loading = more.disabled = false;
    }
  }
  function renderPreferences() {
    const supported = supportsPush();
    const subscribed = Boolean(localDevice());
    reminderSave.disabled = !preferences;
    enablePush.hidden = !preferences?.vapid_public_key || !supported || subscribed;
    disablePush.hidden = !subscribed;
    if (subscribed) pushStatus.textContent = 'Осы браузерде қосылған.';
    else if (!supported) pushStatus.textContent = 'Бұл браузер фондық хабарламаларды қолдамайды.';
    else if (!preferences?.vapid_public_key) pushStatus.textContent = 'Фондық хабарламалар серверде әлі бапталмаған.';
    else pushStatus.textContent = 'Осы браузерде өшірулі.';
  }
  async function loadPreferences() {
    const id = generation;
    try {
      const result = await api('/notifications/preferences');
      if (id !== generation) return;
      preferences = result;
      reminderInput.value = preferences.reminder_minutes.join(', ');
      renderPreferences();
    } catch {
      if (id === generation) settingStatus.textContent = 'Баптаулар жүктелмеді.';
    }
  }
  async function mark(id, target) {
    const account = generation;
    try {
      await api(id ? '/notifications/' + encodeURIComponent(id) + '/read' : '/notifications/read-all', {method:'PATCH'});
      if (account !== generation) return;
      for (const item of notices) if (!id || item.id === id) item.is_read = true;
      if (activeHistory()) renderList(historyList, notices);
      if (!popover.hidden) await loadPreview();
      await badge();
    } catch {
      if (account === generation) target.textContent = 'Хабарлама күйін сақтау мүмкін болмады.';
    }
  }

  bell.onclick = async () => {
    if (!ME) { navigate('notifications'); return; }
    if (!popover.hidden) { closePopover(); return; }
    popover.hidden = false;
    bell.setAttribute('aria-expanded','true');
    await Promise.all([loadPreview(), badge()]);
  };
  $('#notificationHistory').onclick = () => { closePopover(); navigate('notifications'); };
  more.onclick = () => loadHistory(true);
  document.addEventListener('click', async event => {
    const button = event.target.closest('button');
    const inPopover = popover.contains(event.target);
    if (!inPopover && !bell.contains(event.target)) closePopover();
    if (!button || (!inPopover && !page.contains(button))) return;
    const target = inPopover ? previewStatus : pageStatus;
    const {noticeOpen, noticeRead, noticeKey} = button.dataset;
    if ('noticeAll' in button.dataset) {
      await mark(null, target);
    } else if (noticeOpen || noticeRead) {
      const id = generation;
      const successFocus = noticeRead ? '[data-notice-open="' + CSS.escape(noticeRead) + '"]' : null;
      await mark(noticeOpen || noticeRead, target);
      if (id !== generation) return;
      if (noticeOpen && noticeKey && /^[an]-\d+$|^quiz-\d+$/.test(noticeKey)) {
        closePopover();
        document.dispatchEvent(new CustomEvent('birge:academic-item', {detail:noticeKey}));
      } else if (noticeOpen && /^(skill|lost|order)-\d+$/.test(noticeKey || '')) {
        closePopover();
        const [service, rawId] = noticeKey.split('-');
        const recordId = Number(rawId);
        if (service === 'lost') await showLostDetail(recordId);
        if (service === 'skill') {
          try { await showSkillDetail(await api('/skills/' + recordId)); }
          catch (error) { showError(error); }
        }
        if (service === 'order') navigate('orders');
      } else if (successFocus) {
        $(successFocus, inPopover ? preview : historyList)?.focus();
      }
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !popover.hidden) { closePopover(); bell.focus(); }
  });
  $('#reminderForm').onsubmit = async event => {
    event.preventDefault();
    if (reminderSave.disabled || !preferences) return;
    const parts = reminderInput.value.trim().split(/\s*,\s*/).filter(Boolean);
    if (parts.length > 8 || parts.some(value => !/^\d+$/.test(value) || +value < 1 || +value > 10080)) {
      settingStatus.textContent = '1 мен 10080 аралығындағы 8 уақытқа дейін енгізіңіз.';
      return;
    }
    const id = generation;
    reminderSave.disabled = true;
    try {
      const result = await api('/notifications/preferences', {method:'PATCH', body:JSON.stringify({reminder_minutes:parts.map(Number)})});
      if (id !== generation) return;
      preferences = result;
      reminderInput.value = preferences.reminder_minutes.join(', ');
      settingStatus.textContent = 'Еске салу уақыты сақталды.';
    } catch {
      if (id === generation) settingStatus.textContent = 'Баптауларды сақтау мүмкін болмады.';
    } finally {
      if (id === generation) renderPreferences();
    }
  };

  function decodeKey(key) {
    const padded = key.replace(/-/g,'+').replace(/_/g,'/').padEnd(Math.ceil(key.length / 4) * 4,'=');
    return Uint8Array.from(atob(padded), char => char.charCodeAt(0));
  }
  enablePush.onclick = async () => {
    const key = preferences?.vapid_public_key;
    if (!key || !supportsPush() || enablePush.disabled) return;
    const id = generation;
    enablePush.disabled = true;
    let subscription;
    try {
      if (await Notification.requestPermission() !== 'granted') {
        settingStatus.textContent = 'Браузер хабарламаларына рұқсат берілмеді.';
        return;
      }
      const registration = await navigator.serviceWorker.register('/app/notification-worker.js', {scope:'/app/'});
      const worker = registration.active ? registration : await navigator.serviceWorker.ready;
      if (id !== generation) return;
      const existing = await worker.pushManager.getSubscription();
      subscription = existing || await worker.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:decodeKey(key)});
      if (id !== generation) return;
      const result = await api('/notifications/push/subscribe', {method:'POST', body:JSON.stringify(subscription.toJSON())});
      if (id !== generation) return;
      store.set('notification_device', {owner:ME.id,id:result.id});
      settingStatus.textContent = 'Браузердегі хабарламалар қосылды.';
    } catch (error) {
      if (id === generation) {
        const reset = error.status === 409 && subscription && await subscription.unsubscribe().catch(() => false);
        if (id === generation) settingStatus.textContent = reset
          ? 'Алдыңғы браузер жазылымы өшірілді. Қайта қосыңыз.' : 'Браузердегі хабарламаларды қосу мүмкін болмады.';
      }
    } finally {
      enablePush.disabled = false;
      if (id === generation) renderPreferences();
    }
  };
  disablePush.onclick = async () => {
    const device = localDevice();
    if (!device || disablePush.disabled) return;
    const id = generation;
    disablePush.disabled = true;
    try {
      await api('/notifications/push/subscription', {method:'DELETE', body:JSON.stringify({id:device})});
      if (id !== generation) return;
      store.set('notification_device', null);
      const registration = supportsPush() ? await navigator.serviceWorker.getRegistration('/app/') : null;
      const subscription = await registration?.pushManager.getSubscription();
      await subscription?.unsubscribe();
      if (id === generation) settingStatus.textContent = 'Браузердегі хабарламалар өшірілді.';
    } catch {
      if (id === generation) settingStatus.textContent = 'Браузер жазылымын өзгерту мүмкін болмады.';
    } finally {
      disablePush.disabled = false;
      if (id === generation) renderPreferences();
    }
  };

  document.addEventListener('birge:page', async event => {
    if (event.detail !== 'notifications') return;
    await Promise.all([loadPreferences(), refreshDue()]);
    if (activeHistory()) loadHistory();
  });
  document.addEventListener('birge:moodle-sync', () => {
    badge();
    if (!popover.hidden) loadPreview();
    if (activeHistory()) loadHistory();
  });
  document.addEventListener('birge:session', () => {
    generation++;
    loading = refreshing = false;
    notices = [];
    before = preferences = null;
    reminderInput.value = '';
    settingStatus.textContent = previewStatus.textContent = pageStatus.textContent = '';
    historyList.replaceChildren();
    preview.replaceChildren();
    more.hidden = more.disabled = true;
    closePopover();
    updateCount(0);
    renderPreferences();
    if (ME) refreshDue();
  });
  function showFromPush() {
    const url = new URL(location.href);
    if (url.searchParams.get('notifications') !== '1') return;
    url.searchParams.delete('notifications');
    history.replaceState(null,'',url);
    navigate('notifications');
  }
  if (!TOKEN || ME) showFromPush();
  else document.addEventListener('birge:session', showFromPush, {once:true});
  navigator.serviceWorker?.addEventListener('message', event => {
    if (event.data?.type === 'birge:notifications') navigate('notifications');
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshDue(); });
  setInterval(() => { if (!document.hidden) refreshDue(); }, 60000);
})();
