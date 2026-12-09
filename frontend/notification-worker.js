self.addEventListener('push', event => {
  let tag;
  try {
    const value = event.data?.json()?.tag;
    if (typeof value === 'string' && /^[A-Za-z0-9_-]{8,32}$/.test(value)) tag = value;
  } catch {
    // Use the same generic message for an older or empty push payload.
  }
  event.waitUntil(self.registration.showNotification('BIRGE', {
    body:'Оқу бөлімінде жаңа хабарлама бар.',
    icon:'/static/images/logo.jpg',
    tag,
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({type:'window', includeUncontrolled:true});
    const open = tabs.find(client => {
      const url = new URL(client.url);
      return url.origin === self.location.origin && url.pathname.startsWith('/app/');
    });
    if (open) {
      open.postMessage({type:'birge:notifications'});
      await open.focus();
    } else {
      await self.clients.openWindow('/app/?notifications=1');
    }
  })());
});
