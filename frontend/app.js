// Onward web app: one page, two roles. The page only decides which screen to show;
// the backend checks the role on every request. All text is set with textContent (no HTML injection).
(function () {
  'use strict';

  var cfg = window.ONWARD_CONFIG;
  var redirectUri = window.location.origin + '/';
  var $ = function (id) { return document.getElementById(id); };

  if (!cfg) { show('view-signed-out'); notify('Configuration missing: config.js was not generated.', true); return; }
  $('env').textContent = cfg.environment;

  // ---------- Sign-in with Cognito (authorization code + PKCE, tokens kept for this tab only) ----------
  function randomString(bytes) {
    var a = new Uint8Array(bytes); crypto.getRandomValues(a);
    return base64url(a);
  }
  function base64url(bytes) {
    var s = ''; for (var i = 0; i < bytes.length; i++) s += String.fromCharCode(bytes[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }
  async function startSignIn(signUp) {
    var verifier = randomString(48);
    var state = randomString(16);
    sessionStorage.setItem('pkce', JSON.stringify({ verifier: verifier, state: state }));
    var digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
    var params = new URLSearchParams({
      client_id: cfg.clientId, response_type: 'code', scope: 'openid email',
      redirect_uri: redirectUri, state: state,
      code_challenge_method: 'S256', code_challenge: base64url(new Uint8Array(digest))
    });
    window.location.assign('https://' + cfg.authDomain + (signUp ? '/signup?' : '/oauth2/authorize?') + params);
  }
  async function finishSignIn(code, state) {
    var saved = JSON.parse(sessionStorage.getItem('pkce') || '{}');
    sessionStorage.removeItem('pkce');
    window.history.replaceState({}, '', '/');
    if (!saved.state || saved.state !== state) throw new Error('Sign-in state did not match. Please try again.');
    var res = await fetch('https://' + cfg.authDomain + '/oauth2/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        grant_type: 'authorization_code', client_id: cfg.clientId,
        code: code, redirect_uri: redirectUri, code_verifier: saved.verifier
      })
    });
    if (!res.ok) throw new Error('Sign-in failed (' + res.status + ').');
    var t = await res.json();
    sessionStorage.setItem('tokens', JSON.stringify({
      access: t.access_token, id: t.id_token, expiresAt: Date.now() + t.expires_in * 1000
    }));
  }
  function tokens() {
    var t = JSON.parse(sessionStorage.getItem('tokens') || 'null');
    if (!t || Date.now() > t.expiresAt - 30000) { sessionStorage.removeItem('tokens'); return null; }
    return t;
  }
  function claims(jwt) {
    var part = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    return JSON.parse(decodeURIComponent(escape(atob(part))));
  }
  function signOut() {
    sessionStorage.clear();
    var params = new URLSearchParams({ client_id: cfg.clientId, logout_uri: redirectUri });
    window.location.assign('https://' + cfg.authDomain + '/logout?' + params);
  }

  // ---------- API ----------
  async function api(method, path, body) {
    var t = tokens();
    if (!t) { render(); throw new Error('Your session ended. Please sign in again.'); }
    var res = await fetch(cfg.apiUrl + path, {
      method: method,
      headers: { 'Authorization': 'Bearer ' + t.access, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined
    });
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(data.message || ('Request failed (' + res.status + ')'));
    return data;
  }

  // ---------- Screens ----------
  function show(id) {
    ['view-signed-out', 'view-customer', 'view-rider', 'view-no-role'].forEach(function (v) { $(v).hidden = v !== id; });
  }
  function notify(text, isError) {
    var n = $('notice'); n.textContent = text; n.hidden = !text; n.classList.toggle('error', !!isError);
  }
  function when(iso) { return iso ? new Date(iso).toLocaleString() : ''; }
  function cell(row, text) { var td = document.createElement('td'); td.textContent = text; row.appendChild(td); return td; }

  function render() {
    var t = tokens();
    $('signOut').hidden = !t;
    if (!t) { $('who').textContent = ''; show('view-signed-out'); return; }
    var id = claims(t.id);
    var groups = id['cognito:groups'] || [];
    $('who').textContent = id.email || '';
    if (groups.indexOf('riders') >= 0 && groups.indexOf('customers') < 0) { show('view-rider'); loadDeliveries(); }
    else if (groups.indexOf('customers') >= 0 && groups.indexOf('riders') < 0) { show('view-customer'); loadOrders(); }
    else show('view-no-role');
  }

  // Customer
  async function loadOrders() {
    try {
      var data = await api('GET', '/orders');
      var body = $('orders'); body.textContent = '';
      if (!data.orders.length) { var r = document.createElement('tr'); cell(r, 'No orders yet.').colSpan = 4; body.appendChild(r); }
      data.orders.forEach(function (o) {
        var r = document.createElement('tr');
        cell(r, o.description); cell(r, o.address); cell(r, when(o.placedAt));
        var s = cell(r, o.status === 'DELIVERED' ? 'Delivered ' + when(o.deliveredAt) : 'Waiting for delivery');
        s.className = o.status === 'DELIVERED' ? 'ok' : 'wait';
        body.appendChild(r);
      });
    } catch (e) { notify(e.message, true); }
  }
  $('orderForm').addEventListener('submit', async function (e) {
    e.preventDefault();
    var btn = e.submitter || this.querySelector('button'); btn.disabled = true;
    try {
      await api('POST', '/orders', { description: $('description').value, address: $('address').value });
      this.reset(); notify('Order placed. Riders are being told.');
      loadOrders();
    } catch (err) { notify(err.message, true); }
    btn.disabled = false;
  });
  $('refreshOrders').addEventListener('click', loadOrders);

  // Rider
  async function loadDeliveries() {
    try {
      var data = await api('GET', '/deliveries');
      var list = $('deliveries'); list.textContent = '';
      if (!data.deliveries.length) { var p = document.createElement('p'); p.className = 'muted'; p.textContent = 'No open orders right now.'; list.appendChild(p); }
      data.deliveries.forEach(function (d) {
        var card = $('delivery-card').content.firstElementChild.cloneNode(true);
        card.querySelector('.item').textContent = d.description;
        card.querySelector('.address').textContent = d.address;
        card.querySelector('.placed').textContent = 'Placed ' + when(d.placedAt) + ' · ' + d.orderId;
        var input = card.querySelector('input'); var btn = card.querySelector('button'); var state = card.querySelector('.state');
        btn.addEventListener('click', function () { complete(d.orderId, input, btn, state); });
        list.appendChild(card);
      });
    } catch (e) { notify(e.message, true); }
  }
  async function complete(orderId, input, btn, state) {
    var file = input.files && input.files[0];
    if (!file) { state.textContent = 'Choose or take a photo first.'; return; }
    btn.disabled = true;
    try {
      state.textContent = 'Preparing upload…';
      var form = await api('POST', '/deliveries/' + orderId + '/photo-upload', { contentType: file.type || 'image/jpeg' });
      // The photo goes straight from this browser to S3. It never passes through Onward's code.
      var fd = new FormData();
      Object.keys(form.fields).forEach(function (k) { fd.append(k, form.fields[k]); });
      fd.append('file', file);
      state.textContent = 'Uploading photo…';
      var up = await fetch(form.url, { method: 'POST', body: fd });
      if (!up.ok) throw new Error('Photo upload was refused (' + up.status + '). Is it an image under the size limit?');
      state.textContent = 'Completing delivery…';
      await api('POST', '/deliveries/' + orderId + '/complete', { photoKey: form.photoKey });
      notify('Delivery completed. The customer is being told.');
      loadDeliveries();
    } catch (e) { state.textContent = e.message; btn.disabled = false; }
  }
  $('refreshDeliveries').addEventListener('click', loadDeliveries);

  // ---------- Start ----------
  $('signIn').addEventListener('click', function () { startSignIn(false); });
  $('signUp').addEventListener('click', function () { startSignIn(true); });
  $('signOut').addEventListener('click', signOut);

  (async function start() {
    var q = new URLSearchParams(window.location.search);
    try {
      if (q.get('error')) { window.history.replaceState({}, '', '/'); throw new Error(q.get('error_description') || q.get('error')); }
      if (q.get('code')) await finishSignIn(q.get('code'), q.get('state'));
    } catch (e) { notify(e.message, true); }
    render();
  })();
})();
