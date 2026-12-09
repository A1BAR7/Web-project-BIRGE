(() => {
  const panel = $('.moodle-panel');
  const form = $('#moodleForm');
  const login = $('#moodleLogin');
  const password = $('#moodlePassword');
  const connect = $('#moodleConnect');
  const sync = $('#moodleSync');
  const disconnect = $('#moodleDisconnect');
  const retry = $('#moodleRetry');
  const status = $('#moodleStatus');
  const error = $('#moodleError');
  const formatDate = new Intl.DateTimeFormat('kk-KZ', {dateStyle:'medium', timeStyle:'short'});
  let requestId = 0;
  let pending = false;
  let connection = null;

  function render() {
    const saved = Boolean(connection?.moodle_username);
    const connected = connection?.status === 'connected';
    $('#moodleDetails').hidden = !saved;
    $('#moodleUsername').textContent = connection?.moodle_username ?? '';
    $('#moodleLastSync').textContent = connection?.last_synced_at
      ? formatDate.format(new Date(connection.last_synced_at)) : 'Әлі синхрондалмаған';
    form.hidden = !connection?.configured || connected;
    disconnect.hidden = !saved;
    sync.hidden = !connected || !connection?.configured;
    retry.hidden = Boolean(connection) || !error.textContent;
    connect.textContent = saved ? 'Moodle аккаунтын қайта қосу' : 'Moodle аккаунтын қосу';
    status.textContent = {
      connected:'Аккаунт қосылған.',
      disconnected:'Аккаунт қосылмаған.',
      reconnect_required:'Қосылымның мерзімі аяқталды. Moodle аккаунтын қайта қосыңыз.'
    }[connection?.status] ?? '';
    if (connection && !connection.configured) {
      status.textContent = 'Moodle қосылымы серверде әлі бапталмаған.';
    }
  }

  function setPending(value) {
    pending = value;
    panel.setAttribute('aria-busy', String(value));
    for (const control of [login, password, connect, sync, disconnect, retry]) control.disabled = value;
  }

  async function run(path, options, busyText, errorText) {
    if (pending || !ME) return;
    const id = ++requestId;
    setPending(true);
    error.textContent = '';
    if (path.endsWith('/status')) retry.hidden = true;
    status.textContent = busyText;
    let focusStatus = false;
    try {
      const result = await api(path, options);
      if (id !== requestId) return;
      connection = result === null ? {...connection, status:'disconnected', moodle_username:null, last_synced_at:null} : result;
      if (path.endsWith('/sync') || path.endsWith('/disconnect')) document.dispatchEvent(new Event('birge:moodle-sync'));
      focusStatus = path.endsWith('/disconnect') || path.endsWith('/connect') || connection.status === 'reconnect_required';
      if (focusStatus) form.reset();
      if (path.endsWith('/sync') && connection.status === 'connected') toast('Moodle синхрондалды');
    } catch (failure) {
      if (id !== requestId) return;
      error.textContent = failure.status === 422 || failure.status === 502 ? errorText : failure.message;
    } finally {
      if (id === requestId) {
        setPending(false);
        render();
        if (focusStatus && $('#page-profile').classList.contains('active')) status.focus();
      }
    }
  }

  function load() {
    return run('/moodle/status', {}, 'Қосылым тексерілуде…', 'Moodle күйін жүктеу мүмкін болмады.');
  }

  document.addEventListener('birge:page', event => {
    if (event.detail === 'profile') load();
    else password.value = '';
  });
  document.addEventListener('birge:session', () => {
    requestId++;
    connection = null;
    form.reset();
    error.textContent = '';
    setPending(false);
    render();
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    if (pending) return;
    const body = JSON.stringify({username:login.value, password:password.value});
    password.value = '';
    run('/moodle/connect', {method:'POST', body}, 'Moodle аккаунты қосылуда…',
      'Moodle аккаунтын қосу мүмкін болмады. Деректерді тексеріп, қайта көріңіз.');
  });
  sync.addEventListener('click', () => run('/moodle/sync', {method:'POST'}, 'Синхрондалуда…',
    'Moodle уақытша қолжетімсіз. Соңғы сәтті синхрондау деректері сақталды.'));
  disconnect.addEventListener('click', async () => {
    const user = ME;
    if (pending || !await askConfirm('Moodle аккаунтын ажыратып, BIRGE-дегі қосылым деректерін өшіру керек пе?', 'Ажырату')) return;
    if (ME !== user) return;
    run('/moodle/disconnect', {method:'DELETE'}, 'Moodle аккаунты ажыратылуда…', 'Moodle аккаунтын ажырату мүмкін болмады.');
  });
  retry.addEventListener('click', load);
})();
