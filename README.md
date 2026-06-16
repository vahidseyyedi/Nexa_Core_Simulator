![](./pic/nexacore-banner-simulator.svg)

# راهنمای یکپارچه‌سازی وندور — IoT Platform

> این مستند برای وندورهایی نوشته شده که می‌خواهند دستگاه‌های IoT خود را از طریق این پلتفرم به پنل وب‌شان متصل کنند.

---

## فهرست مطالب

- [معماری سیستم](#معماری-سیستم)
- [مراحل اتصال دستگاه](#مراحل-اتصال-دستگاه)
  - [مرحله ۱ — ثبت دستگاه (HTTP)](#مرحله-۱--ثبت-دستگاه-http)
  - [مرحله ۲ — انتظار برای Pairing (WebSocket)](#مرحله-۲--انتظار-برای-pairing-websocket)
  - [مرحله ۳ — ارسال داده (WebSocket فعال)](#مرحله-۳--ارسال-داده-websocket-فعال)
- [فرمت Payload — آزادی کامل](#فرمت-payload--آزادی-کامل)
- [اتصال پنل وب (VendorConsumer)](#اتصال-پنل-وب-vendorconsumer)
- [ارسال دستور از پنل به دستگاه](#ارسال-دستور-از-پنل-به-دستگاه)
- [پیام‌های WebSocket — مرجع کامل](#پیام‌های-websocket--مرجع-کامل)
- [اجرای سیمیلاتور](#اجرای-سیمیلاتور)
- [مثال کامل end-to-end](#مثال-کامل-end-to-end)

---

## معماری سیستم

```
┌─────────────────┐        HTTP/WS         ┌──────────────────────┐
│   IoT Device    │ ─────────────────────► │                      │
│  (دستگاه فیزیکی)│  /ws/device/?token=…   │   Backend Platform   │
└─────────────────┘                        │   (Django Channels)  │
                                           │                      │
┌─────────────────┐        WS              │  channel_layer       │
│   Vendor Panel  │ ◄────────────────────► │  (Redis / InMemory)  │
│   (پنل وندور)   │  /ws/vendor/?api_key=… │                      │
└─────────────────┘                        │                      │
                                           │                      │
┌─────────────────┐        WS              │                      │
│   User Panel    │ ◄────────────────────► │                      │
│  (پنل کاربر)    │ /ws/user/  (session)   │                      │
└─────────────────┘                        └──────────────────────┘
```

**سه Consumer مستقل روی بک‌اند:**

| Consumer | مسیر | احراز هویت | نقش |
|---|---|---|---|
| `DeviceConsumer` | `/ws/device/` | JWT Token | دستگاه IoT داده می‌فرستد |
| `VendorConsumer` | `/ws/vendor/` | API Key | پنل وندور داده می‌گیرد و دستور می‌دهد |
| `UserConsumer` | `/ws/user/` | Django Session | پنل کاربر نهایی |

داده بین این سه از طریق **channel_layer** (Redis) رد می‌شود — بدون کد اضافه.

---

## مراحل اتصال دستگاه

### مرحله ۱ — ثبت دستگاه (HTTP)

قبل از هر اتصال WebSocket، دستگاه باید یک‌بار ثبت شود:

```http
POST /api/v1/device/register/
Content-Type: application/json

{
  "serial":    "001BLK9150-3C54979E48EF",
  "unique_id": "U0019150-3C54979E48EF",
  "vendor_id": "001"
}
```

**پاسخ موفق (HTTP 201):**

```json
{
  "token":      "eyJhbGciOiJIUzI1NiIsInR5cCI6...",
  "auth_code":  "A3F9",
  "expires_at": "2025-06-10T15:30:00Z"
}
```

- **`token`** — JWT که برای اتصال WebSocket استفاده می‌شود (یک‌بار ثبت، چندین بار اتصال)
- **`auth_code`** — کد کوتاهی که کاربر باید در پنل خود وارد کند تا Pairing انجام شود

> **نکته:** توکن را ذخیره کنید. تا زمانی که منقضی نشده، نیازی به ثبت مجدد نیست.

---

### مرحله ۲ — انتظار برای Pairing (WebSocket)

بعد از ثبت، دستگاه به WebSocket وصل می‌شود و منتظر تأیید کاربر می‌ماند:

```
wss://your-server.com/ws/device/?token=<JWT>
```

پیام‌هایی که دستگاه دریافت می‌کند:

```json
{ "type": "waiting", "message": "waiting for user to pair" }
```
← سرور می‌گوید منتظر بمان، کاربر هنوز `auth_code` را وارد نکرده.

```json
{ "type": "paired", "message": "device paired, please reconnect" }
```
← کاربر کد را وارد کرد، باید قطع و دوباره وصل شوی. اتصال با کد `4000` بسته می‌شود.

---

### مرحله ۳ — ارسال داده (WebSocket فعال)

بعد از Pairing، دستگاه دوباره وصل می‌شود:

```
wss://your-server.com/ws/device/?token=<JWT>
```

پیام دریافتی:

```json
{ "type": "connected", "message": "device connected" }
```

حالا دستگاه می‌تواند داده ارسال کند.

---

## فرمت Payload — آزادی کامل

**مهم‌ترین ویژگی این پلتفرم:** فرمت payload کاملاً آزاد است.

دستگاه یک JSON ساده می‌فرستد. هر کلیدی که در این JSON باشد، **همان‌طور و بدون تغییر** به پنل وندور و پنل کاربر می‌رسد:

```python
# داده‌های دما و رطوبت
await ws.send(json.dumps({
    "temperature": 23.5,
    "humidity": 61.2
}))

# دستگاه صنعتی با چند سنسور
await ws.send(json.dumps({
    "pressure_bar": 4.21,
    "flow_rate": 120,
    "motor_rpm": 1450,
    "fault_code": 0
}))

# دستگاه امنیتی
await ws.send(json.dumps({
    "motion_detected": True,
    "door_open": False,
    "battery_pct": 87
}))
```

**هیچ schema ثابتی وجود ندارد.** پلتفرم داده را ذخیره و منتقل می‌کند؛ معنی کلیدها به توافق بین دستگاه و پنل شما بستگی دارد.

---

## اتصال پنل وب (VendorConsumer)

پنل وب وندور از طریق API Key احراز هویت می‌کند:

```javascript
const ws = new WebSocket(
  'wss://your-server.com/ws/vendor/?api_key=YOUR_VENDOR_API_KEY'
);

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);

  if (msg.type === 'connected') {
    console.log('پنل وصل شد:', msg.vendor);
  }

  if (msg.type === 'sensor_data') {
    const { device_id, payload, timestamp } = msg;

    // payload همان JSON است که دستگاه فرستاده
    // می‌توانید هر کلیدی که دستگاهتان می‌فرستد را بخوانید
    console.log('دستگاه:', device_id);
    console.log('داده:', payload);
    // مثال: payload.temperature, payload.humidity, ...
  }
};
```

**ساختار پیام `sensor_data` که پنل دریافت می‌کند:**

```json
{
  "type":      "sensor_data",
  "device_id": "U0019150-3C54979E48EF",
  "payload":   { ... هر چیزی که دستگاه فرستاده ... },
  "timestamp": "2025-06-10T12:34:56.789Z"
}
```

---

## ارسال دستور از پنل به دستگاه

پنل می‌تواند از طریق همان WebSocket دستور به دستگاه بفرستد:

```javascript
// ارسال دستور relay
ws.send(JSON.stringify({
  device_id: 'U0019150-3C54979E48EF',
  command: {
    relay_key: 'lamp',
    status:    true       // true = روشن، false = خاموش
  }
}));

// ارسال هر نوع دستور سفارشی
ws.send(JSON.stringify({
  device_id: 'U0019150-3C54979E48EF',
  command: {
    relay_key: 'cooling_unit',
    status:    false
  }
}));
```

دستگاه این پیام را دریافت می‌کند:

```json
{
  "type": "command",
  "command": {
    "relay_key": "lamp",
    "status":    true
  }
}
```

فیلد `command` همان شیءای است که از پنل فرستاده‌اید — بدون تغییر.

---

## پیام‌های WebSocket — مرجع کامل

### دستگاه ← سرور (DeviceConsumer)

| `type` | توضیح |
|---|---|
| `waiting` | هنوز Pairing نشده — منتظر ورود `auth_code` توسط کاربر باش |
| `paired` | Pairing انجام شد — قطع کن و دوباره وصل شو |
| `connected` | اتصال کامل و فعال |
| `command` | دستوری از پنل رسیده — فیلد `command` حاوی جزئیات است |

### پنل وندور ← سرور (VendorConsumer)

| `type` | توضیح |
|---|---|
| `connected` | پنل با موفقیت متصل شد |
| `sensor_data` | داده جدید از یکی از دستگاه‌های این وندور رسید |

### کدهای بستن WebSocket

| کد | معنا |
|---|---|
| `4000` | قطع طبیعی (بعد از Pairing — reconnect کن) |
| `4001` | توکن یا API Key ارائه نشده |
| `4003` | توکن/کلید نامعتبر یا منقضی |

---

## اجرای سیمیلاتور

برای تست بدون نیاز به دستگاه فیزیکی، از `device_vendor_simulator.py` استفاده کنید:

**نصب وابستگی‌ها:**

```bash
pip install websockets requests
```

**اجرا:**

```bash
python device_vendor_simulator.py \
  --host      http://localhost:8000 \
  --serial    001BLK9150-3C54979E48EF \
  --unique-id U0019150-3C54979E48EF \
  --vendor    001 \
  --interval  2
```

**پارامترها:**

| پارامتر | پیش‌فرض | توضیح |
|---|---|---|
| `--host` | `http://127.0.0.1:8000` | آدرس سرور |
| `--serial` | *اجباری* | سریال دستگاه |
| `--unique-id` | *اجباری* | شناسه یکتای دستگاه |
| `--vendor` | *اجباری* | شناسه وندور |
| `--interval` | `2.0` | فاصله ارسال داده (ثانیه) |
| `--https` | — | اجبار به HTTPS/WSS |
| `--reset` | — | پاک کردن توکن ذخیره‌شده و ثبت مجدد |
| `--token` | — | استفاده مستقیم از توکن (بدون ثبت) |
| `--retries` | `5` | تعداد تلاش‌های reconnect |

> سیمیلاتور توکن را در یک فایل محلی (`device_vendor_session_*.json`) ذخیره می‌کند. در اجرای بعدی نیازی به ثبت مجدد نیست.

---

## مثال کامل end-to-end

### سناریو: دستگاه دما/رطوبت + پنل وب

**۱. دستگاه (Python یا firmware):**

```python
# فقط کلیدهای مناسب دستگاه خودتان را بفرستید
payload = {
    "temp_c":    23.5,
    "humidity":  61,
    "co2_ppm":   412
}
await ws.send(json.dumps(payload))
```

**۲. پنل وب (JavaScript):**

```javascript
ws.onmessage = ({ data }) => {
  const msg = JSON.parse(data);

  if (msg.type === 'sensor_data') {
    // کلیدها باید با آنچه دستگاه می‌فرستد هماهنگ باشند
    const { temp_c, humidity, co2_ppm } = msg.payload;

    document.getElementById('temp').textContent     = `${temp_c} °C`;
    document.getElementById('humidity').textContent = `${humidity} %`;
    document.getElementById('co2').textContent      = `${co2_ppm} ppm`;
  }
};
```

**۳. ارسال دستور از پنل:**

```javascript
function setFan(state) {
  ws.send(JSON.stringify({
    device_id: DEVICE_ID,
    command: { relay_key: 'fan', status: state }
  }));
}
```

**۴. دریافت دستور در دستگاه:**

```python
async for raw in ws:
    msg = json.loads(raw)
    if msg['type'] == 'command':
        relay = msg['command']['relay_key']   # 'fan'
        status = msg['command']['status']      # True/False
        set_gpio(relay, status)
```

---

> **خلاصه:** پلتفرم فقط داده را منتقل و ذخیره می‌کند. فرمت payload قرارداد داخلی بین firmware دستگاه و پنل شماست — هر ساختاری که برای محصولتان مناسب است را بچینید.