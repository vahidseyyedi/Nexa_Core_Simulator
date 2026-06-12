/* script.js — ارتباط با hub از طریق postMessage */

const dot        = document.getElementById('dot');
const statusText = document.getElementById('status-text');
const val1       = document.getElementById('val1');
const val2       = document.getElementById('val2');
const log        = document.getElementById('log');
const cmdBtn     = document.getElementById('cmd-btn');

let lampOn = false;   // وضعیت فعلی چراغ
let lastPayloadKeys = [];  // کلیدهای آخرین payload

// ── دریافت پیام از hub (از طریق iframe postMessage) ──────────────
window.addEventListener('message', (e) => {
  const msg = e.data;

  // داده سنسور
  if (msg.type === 'sensor_data') {
    const payload = msg.payload;
    const keys = Object.keys(payload);
    lastPayloadKeys = keys;

    // مقدار اول و دوم payload رو نشون بده (هر اسمی که داشته باشن)
    if (keys[0] !== undefined) {
      val1.textContent = payload[keys[0]];
      document.getElementById('unit1').textContent = keys[0];
    }
    if (keys[1] !== undefined) {
      val2.textContent = payload[keys[1]];
      document.getElementById('unit2').textContent = keys[1];
    }

    // آپدیت وضعیت
    dot.classList.add('active');
    statusText.textContent = 'داده دریافت شد';

    // انیمیشن کارت‌ها
    document.querySelectorAll('.sensor-card').forEach(c => {
      c.classList.add('updated');
      setTimeout(() => c.classList.remove('updated'), 800);
    });

    // لاگ
    const ts = new Date().toLocaleTimeString('fa-IR');
    log.textContent = `[${ts}]  sensor_data → ${JSON.stringify(payload)}`;
  }

  // وضعیت اولیه رله‌ها (موقع لود پنل)
  if (msg.type === 'relay_states') {
    const states = msg.states || {};
    lampOn = !!states['lamp'];
    updateBtn();
    log.textContent = `relay_states دریافت شد: ${JSON.stringify(states)}`;
  }

  // تأیید دستور رله از سرور
  if (msg.type === 'relay_ack') {
    log.textContent = `✓ دستور اجرا شد: relay=${msg.relay}  status=${msg.status}`;
  }
});

// ── دکمه: ارسال دستور رله ────────────────────────────────────────
cmdBtn.addEventListener('click', () => {
  lampOn = !lampOn;
  updateBtn();

  // ارسال به hub (parent frame)
  window.parent.postMessage({
    type:   'relay_command',
    relay:  'lamp',
    status: lampOn,
  }, '*');

  const ts = new Date().toLocaleTimeString('fa-IR');
  log.textContent = `[${ts}]  relay_command ارسال شد → lamp=${lampOn}`;
});

// ── آپدیت ظاهر دکمه ─────────────────────────────────────────────
function updateBtn() {
  if (lampOn) {
    cmdBtn.textContent = '';
    cmdBtn.classList.add('on');
    // آیکون + متن
    cmdBtn.innerHTML = `
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
        <line x1="18.36" y1="6.64" x2="19.78" y2="5.22"/>
        <circle cx="12" cy="11" r="4"/>
        <line x1="12" y1="2" x2="12" y2="4"/>
        <line x1="12" y1="18" x2="12" y2="20"/>
        <line x1="4.22" y1="5.22" x2="5.64" y2="6.64"/>
        <line x1="2" y1="11" x2="4" y2="11"/>
        <line x1="20" y1="11" x2="22" y2="11"/>
        <line x1="5.64" y1="15.36" x2="4.22" y2="16.78"/>
        <line x1="18.36" y1="15.36" x2="19.78" y2="16.78"/>
      </svg>
      خاموش کردن چراغ`;
  } else {
    cmdBtn.classList.remove('on');
    cmdBtn.innerHTML = `
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
        <path d="M18 8h1a4 4 0 0 1 0 8h-1"/>
        <path d="M2 8h16v9a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4V8z"/>
        <line x1="6" y1="1" x2="6" y2="4"/>
        <line x1="10" y1="1" x2="10" y2="4"/>
        <line x1="14" y1="1" x2="14" y2="4"/>
      </svg>
      روشن کردن چراغ`;
  }
}
