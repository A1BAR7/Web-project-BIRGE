(() => {
  const deadlines = $('#campusDeadlines');
  const quickNav = $('.campus-top-links');
  const dateFormat = new Intl.DateTimeFormat('kk-KZ', {
    day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit', timeZone:'Asia/Almaty',
  });
  function dateLabel(value) {
    const fields = Object.fromEntries(dateFormat.formatToParts(new Date(value)).map(part => [part.type, part.value]));
    return fields.day + '.' + fields.month + ' · ' + fields.hour + ':' + fields.minute;
  }
  let sectionIntent = null;
  let request = 0;
  const onHome = () => $('#page-home').classList.contains('active');

  function message(text, action = '') {
    deadlines.innerHTML = `<p class="campus-empty">${text}</p>${action}`;
  }

  async function loadDeadlines() {
    const version = ++request;
    const owner = ME?.id;
    if (!owner) {
      message('Мерзімдерді көру үшін жүйеге кіріңіз.',
        '<button type="button" class="outline-button" data-campus-ac="deadlines">Кіру</button>');
      return;
    }
    message('Мерзімдер жүктелуде…');
    try {
      const snapshot = await api('/academic/overview');
      if (version !== request || owner !== ME?.id) return;
      if (snapshot.status !== 'connected') {
        message('Мерзімдеріңізді көру үшін Moodle тіркелгісін қосыңыз.',
          '<button type="button" class="outline-button" data-campus-moodle>Moodle баптаулары</button>');
        return;
      }
      const now = Date.now();
      const upcoming = [
        ...snapshot.assignments.filter(item => item.submission_status !== 'submitted' && item.due_at)
          .map(item => ({title:item.title, date:item.due_at, icon:'book-open'})),
        ...snapshot.events.filter(item => item.source === 'quiz')
          .map(item => ({title:item.title, date:item.ends_at, icon:'calendar-days'})),
      ].filter(item => Date.parse(item.date) > now).sort((a, b) => Date.parse(a.date) - Date.parse(b.date)).slice(0, 3);
      if (!upcoming.length) {
        message(snapshot.last_synced_at ? 'Алдағы мерзімдер жоқ.' : 'Оқу деректерін Moodle-мен синхрондаңыз.',
          snapshot.last_synced_at ? '' : '<button type="button" class="outline-button" data-campus-ac="overview">Оқу бөліміне өту</button>');
        return;
      }
      deadlines.innerHTML = `<ul class="campus-deadline-list">${upcoming.map(item => {
        const days = Math.ceil((Date.parse(item.date) - now) / 86400000);
        return `<li>${icon(item.icon)}<span><strong>${escapeHtml(item.title)}</strong>
          <time datetime="${escapeHtml(item.date)}">${escapeHtml(dateLabel(item.date))}</time></span>
          <span class="campus-deadline-badge" data-soon="${days <= 2}">${days === 1 ? '24 сағ. ішінде' : `${days} күн қалды`}</span></li>`;
      }).join('')}</ul>`;
    } catch {
      if (version === request && owner === ME?.id) {
        message('Мерзімдер жүктелмеді.', '<button type="button" class="outline-button" data-campus-retry>Қайталап көру</button>');
      }
    }
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('[data-campus-ac], [data-campus-moodle], [data-campus-action], [data-campus-retry]');
    if (!button) return;
    if (button.hasAttribute('data-campus-retry')) {
      loadDeadlines();
    } else if (button.dataset.campusAction) {
      setNavOpen(false);
      $('#mobileMenu').focus();
      $('#' + button.dataset.campusAction).click();
    } else {
      const moodle = button.hasAttribute('data-campus-moodle');
      sectionIntent = moodle ? 'moodle' : button.dataset.campusAc;
      navigate(moodle ? 'profile' : 'academic');
    }
  });
  document.addEventListener('birge:page', ({detail: page}) => {
    const intent = sectionIntent;
    sectionIntent = null;
    for (const button of quickNav.children) {
      const active = button.dataset.go === page || (page === 'profile' && intent === 'moodle' && button.hasAttribute('data-campus-moodle'));
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
    if (page === 'home') loadDeadlines();
    if (page === 'profile' && intent === 'moodle') {
      const heading = $('#moodleHeading');
      heading.tabIndex = -1;
      heading.focus({preventScroll:true});
      heading.scrollIntoView({block:'start'});
    }
    if (page === 'academic' && intent) $(`[data-ac-tab="${intent}"]`)?.click();
  });
  $('#authDialog').addEventListener('close', () => { if (!ME) sectionIntent = null; });
  for (const name of ['birge:session', 'birge:moodle-sync']) {
    document.addEventListener(name, () => { if (onHome()) loadDeadlines(); });
  }
  loadDeadlines();
})();
