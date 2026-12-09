(() => {
  const launcher = $('#barsLaunch');
  const chat = $('#barsChat');
  const auth = $('#authDialog');
  const form = $('#barsForm');
  const field = $('#barsMessage');
  const send = $('button[type="submit"]', form);
  const log = $('#barsLog');
  const wait = $('#barsWait');
  const intro = $('#barsIntro');
  const scroll = $('.bars-body', chat);
  const publicHosts = new Set(['sdu.edu.kz', 'life.sdu.edu.kz', 'moodle.sdu.edu.kz']);
  let history = [];
  let pending = null;
  let afterLogin = false;

  function open() {
    if (!ME) {
      afterLogin = true;
      openAuth();
    } else if (!chat.open) {
      chat.showModal();
      field.focus();
    }
  }

  function settings(action) {
    chat.close();
    if (action === 'sync') {
      navigate('academic');
      return;
    }
    navigate('profile');
    const heading = $('#moodleHeading');
    heading.tabIndex = -1;
    heading.focus({preventScroll: true});
    heading.scrollIntoView({block: 'start'});
  }

  function sourceLink(item) {
    try {
      const url = new URL(item.url);
      if (url.protocol !== 'https:' || !publicHosts.has(url.host) || url.username || url.password) return null;
      const link = document.createElement('a');
      link.href = url.href;
      link.target = '_blank';
      link.rel = 'noreferrer noopener';
      link.textContent = [item.source, item.title, item.date, item.place].filter(Boolean).join(' · ');
      return link;
    } catch {
      return null;
    }
  }

  function visitBottom() {
    scroll.scrollTop = scroll.scrollHeight;
  }

  function message(role, content, sources = [], action = null) {
    const container = document.createElement('div');
    container.className = 'bars-message';
    container.dataset.role = role;
    container.setAttribute('aria-label', role === 'user' ? 'Сіз' : 'SDU барысы');
    const paragraph = document.createElement('p');
    paragraph.textContent = content;
    container.append(paragraph);
    const links = sources.map(sourceLink).filter(Boolean);
    if (links.length) {
      const list = document.createElement('ul');
      list.className = 'bars-sources';
      for (const link of links) {
        const row = document.createElement('li');
        row.append(link);
        list.append(row);
      }
      container.append(list);
    }
    if (action === 'moodle' || action === 'sync') {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'text-button';
      button.textContent = action === 'moodle' ? 'Moodle баптаулары' : 'Оқу бөліміне өту';
      button.onclick = () => settings(action);
      container.append(button);
    }
    log.append(container);
    if (log.children.length > 40) log.firstElementChild.remove();
    intro.hidden = true;
    visitBottom();
  }

  function reset() {
    pending?.abort();
    pending = null;
    history = [];
    form.reset();
    log.replaceChildren();
    intro.hidden = false;
    wait.hidden = true;
    send.disabled = false;
    if (!ME && chat.open) chat.close();
  }

  launcher.onclick = open;
  $('#barsClose').onclick = () => chat.close();
  $('#barsMoodle').onclick = () => settings('moodle');
  auth.addEventListener('close', () => {
    const requested = afterLogin;
    afterLogin = false;
    if (requested && ME) open();
  });
  document.addEventListener('birge:session', reset);
  for (const button of $$('[data-bars-prompt]', chat)) {
    button.onclick = () => {
      if (pending) return;
      field.value = button.textContent;
      form.requestSubmit();
    };
  }
  field.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.onsubmit = async event => {
    event.preventDefault();
    const question = field.value.trim();
    if (!question || pending || !ME) return;
    const controller = new AbortController();
    pending = controller;
    const previous = history.slice(-6);
    history.push({role: 'user', content: question});
    message('user', question);
    field.value = '';
    send.disabled = true;
    wait.hidden = false;
    visitBottom();
    try {
      const result = await api('/api/chat', {method: 'POST', signal: controller.signal,
        body: JSON.stringify({message: question, history: previous, language: 'kk'})});
      if (pending !== controller) return;
      message('assistant', result.answer, result.sources, result.action);
      history.push({role: 'assistant', content: result.answer.slice(0, 1200)});
    } catch (error) {
      if (pending === controller) message('assistant', error.message);
    } finally {
      if (pending === controller) {
        history = history.slice(-6);
        pending = null;
        send.disabled = false;
        wait.hidden = true;
        visitBottom();
      }
    }
  };
})();
