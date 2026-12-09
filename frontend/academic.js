(() => {
  const page = $('#page-academic');
  const area = $('#academicContent');
  const status = $('#academicStatus');
  const tabs = $('#academicTabs');
  const sync = $('#academicSync');
  const dialog = $('#academicDetail');
  const dialogTitle = $('#academicDetailTitle');
  const dialogContent = $('#academicDetailContent');
  const campusZone = 'Asia/Almaty';
  const campusParts = new Intl.DateTimeFormat('en', {timeZone:campusZone, year:'numeric', month:'2-digit', day:'2-digit'});
  const campusClock = new Intl.DateTimeFormat('en-GB', {timeZone:campusZone, hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
  const months = ['Қаңтар','Ақпан','Наурыз','Сәуір','Мамыр','Маусым','Шілде','Тамыз','Қыркүйек','Қазан','Қараша','Желтоқсан'];
  const escape = escapeHtml;
  const hour = 3_600_000;
  const assignmentLabels = {
    all:'Барлығы', not_submitted:'Тапсырылмаған', submitted:'Тапсырылған',
    overdue:'Мерзімі өткен', unknown:'Күйі белгісіз'
  };
  const deadlineLabels = {
    overdue:'Мерзімі өткен', today:'Бүгін', tomorrow:'Ертең',
    week:'Осы аптада', later:'Кейін', past:'Өткен мерзімдер · Күйі белгісіз'
  };
  let snapshot = null;
  let generation = 0;
  let busy = false;
  let view = 'overview';
  let activeCourse = '';
  let filterCourse = '';
  let filterStatus = 'all';
  let focusGroup = '';
  let calendarMode = 'month';
  let selectedDay = dayKey(Date.now());
  let dialogKey = '';
  let requestedActivity = '';

  function dayKey(value) {
    const p = Object.fromEntries(campusParts.formatToParts(new Date(value)).map(({type,value}) => [type,value]));
    return `${p.year}-${p.month}-${p.day}`;
  }
  function campusDate(value) {
    const [year,month,day] = dayKey(value).split('-');
    return `${day}.${month}.${year}, ${campusClock.format(new Date(value))}`;
  }
  function calendarDate(day) {
    const [year,month,date] = day.split('-');
    return `${Number(date)} ${months[Number(month)-1].toLowerCase()} ${year}`;
  }
  function calendarMonth(day) {
    const [year,month] = day.split('-');
    return `${months[Number(month)-1]} ${year}`;
  }
  const dayDate = day => new Date(day + 'T00:00:00Z');
  const isoDay = date => date.toISOString().slice(0, 10);
  function moveDay(day, count) {
    const date = dayDate(day);
    date.setUTCDate(date.getUTCDate() + count);
    return isoDay(date);
  }
  function monday(day) {
    return moveDay(day, -((dayDate(day).getUTCDay() + 6) % 7));
  }
  function duration(time, now) {
    const diff = time - now;
    const abs = Math.abs(diff);
    if (abs < 60000) return diff < 0 ? 'Жаңа ғана' : '1 минуттан аз қалды';
    const [amount, unit] = abs >= 24 * hour ? [24 * hour, 'күн'] : abs >= hour ? [hour, 'сағ'] : [60000, 'мин'];
    return `${Math.floor(abs / amount)} ${unit} ${diff < 0 ? 'бұрын' : 'қалды'}`;
  }
  function moodleLink(value, title) {
    try {
      const url = new URL(value);
      if (url.origin !== 'https://moodle.sdu.edu.kz' || url.username || url.password) return '';
      return `<a class="academic-link" href="${escape(url.href)}" target="_blank" rel="noopener noreferrer" aria-label="${escape(title)} Moodle-да ашу">Moodle-да ашу</a>`;
    } catch {
      return '';
    }
  }
  const isDeadline = item => item.kind === 'assignment' || ['quiz_deadline','due','close','deadline'].includes(item.event_type);
  const late = (item, now) => item.submission_status === 'not_submitted' && item.time !== null && item.time < now;
  const upcoming = (item, now) => item.time !== null && item.time >= now && item.submission_status !== 'submitted';

  function prepare(data) {
    const courses = new Map(data.courses.map(item => [item.moodle_course_id, item]));
    const assignments = data.assignments.map(item => ({
      ...item, kind:'assignment', key:'a-' + item.moodle_assignment_id,
      time:item.due_at ? Date.parse(item.due_at) : null
    }));
    const events = data.events.map(item => ({
      ...item, kind:item.source === 'quiz' ? 'quiz' : 'event',
      key:item.source + '-' + item.moodle_event_id,
      time:item.event_type === 'quiz_open' && !item.available_at ? null : Date.parse(item.starts_at)
    }));
    const announcements = data.announcements.map(item => ({
      ...item, kind:'announcement', key:'n-' + item.moodle_discussion_id, time:Date.parse(item.published_at)
    }));
    const calendar = [...assignments.filter(item => item.time !== null),
      ...events.filter(item => item.event_type !== 'quiz_open' || item.available_at)].sort((a,b) => a.time - b.time)
      .map(item => ({...item, day:dayKey(item.time), lastDay:dayKey(Math.max(item.time, Date.parse(item.ends_at || item.due_at) - 1))}));
    const byKey = new Map([...assignments, ...events, ...announcements].map(item => [item.key, item]));
    return {...data, courses, assignments, calendar, announcements, byKey};
  }

  const courseName = item => snapshot.courses.get(item.moodle_course_id)?.name || '';
  const empty = label => `<p class="academic-empty">${escape(label)}</p>`;
  const tags = (item, now) => {
    if (item.kind === 'announcement') return item.read_at ? '' : '<span class="academic-tag academic-tag--unread">Оқылмаған</span>';
    const values = [];
    if (item.kind === 'assignment') {
      const css = item.submission_status === 'submitted' ? 'good' : '';
      values.push([css, assignmentLabels[item.submission_status]]);
    }
    if (late(item, now)) values.push(['overdue', 'Мерзімі өткен']);
    else if (isDeadline(item) && upcoming(item, now) && item.time - now < 24 * hour) {
      values.push(item.time - now < 3 * hour ? ['urgent', 'Шұғыл'] : ['soon', '24 сағаттан аз қалды']);
    }
    return values.map(([cls, label]) => `<span class="academic-tag academic-tag--${cls}">${escape(label)}</span>`).join(' ');
  };
  function list(items, label, now, directLinks = false) {
    if (!items.length) return empty(label);
    return `<ul class="academic-list">${items.map(item => {
      const meta = [courseName(item), item.author, item.kind === 'quiz' ? 'Тест' : ''].filter(Boolean).join(' · ');
      const date = item.time === null ? 'Мерзімі көрсетілмеген' : campusDate(item.time);
      const relative = item.time !== null && isDeadline(item) && item.submission_status !== 'submitted'
        ? `<span>${escape(duration(item.time, now))}</span>` : '';
      return `<li class="academic-row"><div class="academic-row-main">
        <button type="button" class="academic-row-title" data-ac-item="${escape(item.key)}">${escape(item.title)}</button>
        ${meta ? `<p class="academic-meta">${escape(meta)}</p>` : ''}${tags(item, now)}</div>
        <div class="academic-date"><strong>${escape(date)}</strong>${relative}${directLinks ? `<div>${moodleLink(item.url, item.title)}</div>` : ''}</div>
      </li>`;
    }).join('')}</ul>`;
  }
  function panel(title, body) {
    return `<section class="content-panel academic-panel"><h2>${escape(title)}</h2>${body}</section>`;
  }
  function deadlineGroups(now) {
    const group = {overdue:[], today:[], tomorrow:[], week:[], later:[], past:[]};
    const today = dayKey(now);
    const tomorrow = moveDay(today, 1);
    const weekEnd = moveDay(monday(today), 6);
    for (const item of snapshot.calendar.filter(isDeadline)) {
      if (item.submission_status === 'submitted') continue;
      if (late(item, now)) group.overdue.push(item);
      else if (item.time < now) group.past.push(item);
      else if (item.day === today) group.today.push(item);
      else if (item.day === tomorrow) group.tomorrow.push(item);
      else if (item.day <= weekEnd) group.week.push(item);
      else group.later.push(item);
    }
    return group;
  }
  function overview(now) {
    const group = deadlineGroups(now);
    const next = [...group.today, ...group.tomorrow, ...group.week, ...group.later];
    const summaries = [
      ['today','Бүгін',group.today.length], ['tomorrow','Ертең',group.tomorrow.length],
      ['upcoming','Алдағы мерзімдер',next.length], ['overdue','Мерзімі өткен',group.overdue.length],
      ['not_submitted','Тапсырылмаған',snapshot.assignments.filter(item => item.submission_status === 'not_submitted').length]
    ];
    return `<div class="academic-summary">${summaries.map(([key,label,count]) =>
      `<button type="button" data-summary="${key}"><b>${count}</b><span>${label}</span></button>`).join('')}</div>
      <div class="academic-board">${panel('Жақын мерзімдер', list(next.slice(0,5), 'Алдағы мерзім жоқ.', now))}
      ${panel('Соңғы хабарландырулар', list(snapshot.announcements.slice(0,4), 'Әзірге хабарландыру жоқ.', now))}</div>`;
  }
  function courses(now) {
    const course = snapshot.courses.get(activeCourse);
    if (course) {
      const assignments = snapshot.assignments.filter(item => item.moodle_course_id === activeCourse);
      const announcements = snapshot.announcements.filter(item => item.moodle_course_id === activeCourse);
      return `<div class="academic-stack">
        ${panel(course.name, `<button type="button" class="outline-button" data-ac-course="">Барлық курс</button>
          <div>${moodleLink(course.url, course.name)}</div>`)}
        <div class="academic-board">${panel('Курс тапсырмалары', list(assignments, 'Бұл курста тапсырма жоқ.', now))}
        ${panel('Курс хабарландырулары', list(announcements, 'Бұл курста хабарландыру жоқ.', now))}</div></div>`;
    }
    if (!snapshot.courses.size) return panel('Курстар', empty('Moodle-да қолжетімді курс жоқ.'));
    return `<div class="academic-course-grid">${[...snapshot.courses.values()].map(item => {
      const next = snapshot.calendar.filter(event => event.moodle_course_id === item.moodle_course_id && isDeadline(event) && upcoming(event, now));
      return `<article class="content-panel academic-course">
        <h2>${escape(item.name)}</h2><p class="academic-meta">${escape(item.short_name)}</p>
        <p>Алдағы мерзімдер ${next.length}</p>
        <p class="academic-meta">${next.length ? escape(campusDate(next[0].time)) : 'Алдағы мерзім жоқ'}</p>
        <button type="button" class="outline-button" data-ac-course="${escape(item.moodle_course_id)}" aria-label="${escape(item.name)} курсын қарау">Курсты қарау</button>
        ${moodleLink(item.url, item.name)}</article>`;
    }).join('')}</div>`;
  }
  function assignments(now) {
    const options = (entries, selected) => entries.map(([id,label]) =>
      `<option value="${escape(id)}"${id === selected ? ' selected' : ''}>${escape(label)}</option>`).join('');
    const items = snapshot.assignments.filter(item =>
      (!filterCourse || filterCourse === item.moodle_course_id) &&
      (filterStatus === 'all' || (filterStatus === 'overdue' ? late(item, now) : filterStatus === item.submission_status)));
    return panel('Тапсырмалар', `<div class="academic-filters">
      <label>Курс<select id="academicCourseFilter">${options([['','Барлық курс'], ...[...snapshot.courses.values()].map(item => [item.moodle_course_id,item.name])], filterCourse)}</select></label>
      <label>Күйі<select id="academicStatusFilter">${options(Object.entries(assignmentLabels), filterStatus)}</select></label>
      </div>${list(items, 'Бұл сүзгі бойынша тапсырма жоқ.', now, true)}`);
  }
  function deadlines(now) {
    const groups = deadlineGroups(now);
    const names = focusGroup === 'upcoming' ? ['today','tomorrow','week','later'] : focusGroup ? [focusGroup] : Object.keys(groups);
    const sections = names.filter(name => groups[name].length || names.length === 1).map(name =>
      panel(deadlineLabels[name], list(groups[name], 'Бұл мерзімде тапсырма жоқ.', now, true)));
    const reset = focusGroup ? '<button type="button" class="outline-button" data-ac-reset>Барлық мерзім</button>' : '';
    return `<div class="academic-stack">${reset}${sections.join('') || panel('Мерзімдер', empty('Көрсетілетін мерзім жоқ.'))}</div>`;
  }
  function calendar(now) {
    const monthFirst = selectedDay.slice(0, 7) + '-01';
    const first = monday(calendarMode === 'month' ? monthFirst : selectedDay);
    const current = dayKey(now);
    const date = dayDate(monthFirst);
    date.setUTCMonth(date.getUTCMonth() + 1);
    const last = monday(moveDay(isoDay(date), -1));
    const count = calendarMode === 'week' ? 7 : Math.round((dayDate(last) - dayDate(first)) / (24 * hour)) + 7;
    const itemsOn = day => snapshot.calendar.filter(item => item.day <= day && item.lastDay >= day);
    const days = Array.from({length:count}, (_,index) => {
      const day = moveDay(first,index);
      const events = itemsOn(day).length;
      const label = calendarDate(day) + (events ? `, оқиға саны ${events}` : '');
      return `<button type="button" class="academic-day" data-ac-day="${day}" data-outside="${day.slice(0,7) !== selectedDay.slice(0,7)}"
        aria-label="${escape(label)}" aria-pressed="${day === selectedDay}" ${day === current ? 'aria-current="date"' : ''}>
        <span>${Number(day.slice(-2))}</span>${events ? `<small aria-hidden="true">${events}</small>` : ''}</button>`;
    }).join('');
    const label = calendarMode === 'month' ? calendarMonth(selectedDay)
      : `${calendarDate(first)} – ${calendarDate(moveDay(first,6))}`;
    const controls = `<div class="academic-calendar-controls"><div>
      <button type="button" class="outline-button" data-ac-mode="month" aria-pressed="${calendarMode === 'month'}">Ай</button>
      <button type="button" class="outline-button" data-ac-mode="week" aria-pressed="${calendarMode === 'week'}">Апта</button>
      </div><div>
      <button type="button" class="outline-button" data-ac-shift="-1" aria-label="Алдыңғы кезең">‹</button>
      <button type="button" class="outline-button" data-ac-shift="0">Бүгін</button>
      <button type="button" class="outline-button" data-ac-shift="1" aria-label="Келесі кезең">›</button>
      </div></div>`;
    const headings = ['Дс','Сс','Ср','Бс','Жм','Сб','Жс'].map(day => `<span class="academic-weekday" aria-hidden="true">${day}</span>`).join('');
    return `<div class="academic-board">
      ${panel(label, `${controls}<div class="academic-calendar-grid">${headings}${days}</div>`)}
      <div class="academic-stack">
      ${panel(calendarDate(selectedDay), list(itemsOn(selectedDay), 'Бұл күні оқиға жоқ.', now))}
      ${panel('Алдағы оқиғалар', list(snapshot.calendar.filter(item => upcoming(item, now)).slice(0,5), 'Алдағы оқиға жоқ.', now))}
      </div></div>`;
  }

  const views = {overview, courses, assignments, deadlines, calendar, announcements:now =>
    panel('Хабарландырулар', list(snapshot.announcements, 'Әзірге хабарландыру жоқ.', now))};

  function render() {
    const connected = snapshot?.status === 'connected';
    const shown = Boolean(snapshot?.last_synced_at) || Boolean(snapshot?.courses.size) || Boolean(snapshot?.calendar.length);
    tabs.hidden = !shown;
    sync.hidden = !connected;
    sync.disabled = busy;
    $('#academicSyncLabel').textContent = snapshot?.last_synced_at
      ? 'Соңғы синхрондау ' + campusDate(snapshot.last_synced_at) : '';
    for (const button of $$('[data-ac-tab]', tabs)) button.setAttribute('aria-pressed', String(button.dataset.acTab === view));
    if (snapshot?.status === 'disconnected' || (snapshot?.status === 'reconnect_required' && !shown)) {
      area.innerHTML = panel('Moodle аккаунтын қосу', `<p class="academic-meta">Оқу деректерін алу үшін SDU Moodle аккаунтын профильде қосыңыз.</p>
        <button type="button" class="outline-button academic-link" data-ac-profile>Жеке парақшадағы Moodle</button>`);
    } else if (snapshot?.status === 'connected' && !shown) {
      area.innerHTML = panel('Оқу деректері', empty('Курстар мен тапсырмаларды алу үшін алғашқы синхрондауды іске қосыңыз.'));
    } else if (shown) {
      const reconnect = snapshot.status === 'reconnect_required'
        ? `<div class="academic-status"><button type="button" class="outline-button" data-ac-profile>Moodle аккаунтын қайта қосу</button></div>` : '';
      area.innerHTML = reconnect + views[view](Date.now());
    } else if (busy) {
      area.innerHTML = '<div class="content-panel academic-skeleton" aria-hidden="true"><span></span><span></span><span></span></div>';
    } else {
      area.innerHTML = '<button type="button" class="outline-button" data-ac-retry>Қайта жүктеу</button>';
    }
  }
  function go(next, group = '') {
    view = next;
    focusGroup = group;
    if (next === 'courses') activeCourse = '';
    render();
  }
  async function load(refresh = false) {
    if (busy || !ME) return;
    const id = ++generation;
    busy = true;
    sync.disabled = true;
    area.setAttribute('aria-busy','true');
    status.textContent = refresh ? 'Синхрондалып жатыр…' : 'Оқу деректері жүктелуде…';
    if (!snapshot) render();
    try {
      if (refresh) {
        await api('/moodle/sync', {method:'POST'});
        document.dispatchEvent(new Event('birge:moodle-sync'));
      }
      const next = await api('/academic/overview');
      if (id !== generation) return;
      snapshot = prepare(next);
      status.textContent = next.status === 'reconnect_required' ? 'Moodle қосылымын жаңартыңыз. Соңғы деректер көрсетілді.'
        : refresh ? 'Оқу деректері жаңартылды.' : '';
    } catch {
      if (id !== generation) return;
      status.textContent = snapshot
        ? 'Жаңарту сәтсіз аяқталды. Соңғы сақталған деректер көрсетілді.'
        : 'Оқу деректерін жүктеу мүмкін болмады.';
    } finally {
      if (id === generation) {
        busy = false;
        area.setAttribute('aria-busy','false');
        render();
        revealRequestedActivity();
      }
    }
  }

  function showDetail(key) {
    const item = snapshot?.byKey.get(key);
    if (!item) return;
    dialogKey = key;
    dialogTitle.textContent = item.title;
    const when = item.time === null ? '' : campusDate(item.time);
    const second = item.time !== null && item.ends_at && Date.parse(item.ends_at) > item.time ? campusDate(item.ends_at) : '';
    const meta = [courseName(item), item.author, second ? `${when} – ${second}` : when].filter(Boolean).join(' · ');
    const details = item.description || item.content;
    dialogContent.innerHTML = `<p class="academic-meta">${escape(meta)}</p>${tags(item, Date.now())}
      ${details ? `<p class="academic-detail-text">${escape(details)}</p>` : ''}
      <div>${moodleLink(item.url, item.title)}</div>
      ${item.kind === 'announcement' && !item.read_at ? '<button type="button" class="outline-button" id="academicMarkRead">Оқылды деп белгілеу</button><p class="academic-status" id="academicReadStatus" role="status"></p>' : ''}`;
    if (!dialog.open) dialog.showModal();
    dialogTitle.focus();
  }
  function revealRequestedActivity() {
    if (!requestedActivity || !snapshot || busy || !page.classList.contains('active')) return;
    const key = requestedActivity;
    requestedActivity = '';
    if (snapshot.byKey.has(key)) showDetail(key);
    else status.textContent = 'Бұл оқу материалы енді қолжетімді емес.';
  }
  document.addEventListener('birge:academic-item', event => {
    requestedActivity = event.detail;
    if (!page.classList.contains('active')) navigate('academic');
    else revealRequestedActivity();
  });
  $('#academicDetailClose').onclick = () => dialog.close();
  dialog.addEventListener('close', () => {
    const buttons = $$('[data-ac-item]', area);
    if (page.classList.contains('active')) buttons.find(button => button.dataset.acItem === dialogKey)?.focus();
    dialogKey = '';
    dialogTitle.textContent = '';
    dialogContent.replaceChildren();
  });
  dialog.addEventListener('click', async event => {
    const button = event.target.closest('#academicMarkRead');
    const item = snapshot?.byKey.get(dialogKey);
    if (!button || !item || button.disabled) return;
    const account = ME?.id;
    button.disabled = true;
    try {
      await api('/academic/announcements/' + encodeURIComponent(item.moodle_discussion_id) + '/read', {method:'PUT'});
      if (account !== ME?.id || !snapshot) return;
      const current = snapshot.byKey.get(item.key);
      if (current) current.read_at = new Date().toISOString();
      render();
      if (dialog.open && dialogKey === item.key) showDetail(item.key);
    } catch {
      if (dialog.open && dialogKey === item.key) $('#academicReadStatus').textContent = 'Күйін сақтау мүмкін болмады.';
    } finally {
      button.disabled = false;
    }
  });

  page.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button || !page.contains(button)) return;
    const d = button.dataset;
    if (d.acTab) go(d.acTab);
    else if (d.summary === 'not_submitted') {
      filterStatus = 'not_submitted';
      filterCourse = '';
      go('assignments');
      $('#academicStatusFilter').focus();
    } else if (d.summary) {
      go('deadlines', d.summary);
      $('[data-ac-reset]', area)?.focus();
    } else if ('acCourse' in d) {
      activeCourse = d.acCourse;
      render();
      ($('[data-ac-course]', area) || $('[data-ac-tab="courses"]', tabs)).focus();
    } else if ('acReset' in d) {
      go('deadlines');
      $('[data-ac-tab="deadlines"]', tabs).focus();
    } else if (d.acItem) showDetail(d.acItem);
    else if ('acProfile' in d) navigate('profile');
    else if ('acRetry' in d) load();
    else if (d.acDay || d.acMode || d.acShift) {
      const key = Object.keys(d).find(name => ['acDay','acMode','acShift'].includes(name));
      if (d.acDay) selectedDay = d.acDay;
      if (d.acMode) calendarMode = d.acMode;
      if (d.acShift === '0') selectedDay = dayKey(Date.now());
      if (d.acShift && d.acShift !== '0') {
        if (calendarMode === 'week') selectedDay = moveDay(selectedDay, 7 * Number(d.acShift));
        else {
          const date = dayDate(selectedDay.slice(0,7) + '-01');
          date.setUTCMonth(date.getUTCMonth() + Number(d.acShift));
          selectedDay = isoDay(date);
        }
      }
      render();
      $$('button', area).find(next => next.dataset[key] === d[key])?.focus();
    }
  });
  area.addEventListener('change', event => {
    const {id,value} = event.target;
    if (id === 'academicCourseFilter') filterCourse = value;
    else if (id === 'academicStatusFilter') filterStatus = value;
    else return;
    render();
    document.getElementById(id)?.focus();
  });
  sync.addEventListener('click', () => load(true));
  document.addEventListener('birge:page', event => { if (event.detail === 'academic') load(); });
  document.addEventListener('birge:session', () => {
    generation++;
    snapshot = null;
    busy = false;
    view = 'overview';
    activeCourse = filterCourse = focusGroup = '';
    requestedActivity = '';
    filterStatus = 'all';
    selectedDay = dayKey(Date.now());
    calendarMode = 'month';
    area.setAttribute('aria-busy','false');
    area.replaceChildren();
    $('#academicSyncLabel').textContent = status.textContent = '';
    tabs.hidden = sync.hidden = true;
    if (dialog.open) dialog.close();
    dialogTitle.textContent = '';
    dialogContent.replaceChildren();
  });
})();
