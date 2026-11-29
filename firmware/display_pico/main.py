"""Pico 2 W bathroom sign. Set Wi-Fi below, then copy to :main.py."""

import asyncio
import binascii
import gc
import json
import network
from machine import Pin
from time import ticks_diff, ticks_ms

WIFI_SSID = ""
WIFI_PASSWORD = ""
HTTP_PORT = 80
DEBOUNCE_MS = 50
RADAR_HOST = ""  # ESP32 IPv4 address, without http:// or a port.
RADAR_PORT = 8080
RADAR_POLL_MS = 2000
RADAR_TIMEOUT_MS = 2500

pedal = Pin(14, Pin.IN, Pin.PULL_UP)
red = Pin(15, Pin.OUT, value=0)
green = Pin(16, Pin.OUT, value=0)
state = "unknown"
radar_error = None
wlan = None
refresh_requested = asyncio.Event()
network_ready = asyncio.Event()
refresh_lock = asyncio.Lock()
refresh_revision = 0

PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#121419">
<title>厕所状态</title>
<style>
:root{color-scheme:dark;font:16px/1.5 system-ui,sans-serif;color:#f5f6f8;background:#121419}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(ellipse at 50% 0%,#242932 0%,#121419 75%);min-height:100vh}
main{width:min(100%,35rem);margin:auto;padding:clamp(2rem,8vh,5rem) 1.15rem 2rem}
header{display:flex;align-items:center;justify-content:space-between;gap:.75rem;margin-bottom:1.25rem}
h1,h2,p{margin:0}
h1{font-size:clamp(1.25rem,5vw,1.6rem);letter-spacing:.03em}
.connection{display:flex;align-items:center;gap:.45rem;padding:.32rem .65rem;border:1px solid #424954;border-radius:99px;background:#1a1d24;color:#c3cad6;font-size:.78rem;white-space:nowrap}
.connection:before,.action-dot{content:"";width:.5rem;height:.5rem;border-radius:50%;background:currentColor;flex:none}
.connection[data-online="true"]{color:#99e4bf}
.status{--signal:#f4d688;--surface:#26251f;position:relative;isolation:isolate;overflow:hidden;padding:clamp(1.25rem,5vw,2rem);min-height:13rem;display:flex;flex-direction:column;justify-content:center;border:1px solid #535459;border-radius:1.35rem;background:var(--surface)}
.status[data-state="vacant"]{--signal:#8ce7ba;--surface:#172c25;border-color:#375f50}
.status[data-state="occupied"]{--signal:#ffa6ae;--surface:#382228;border-color:#75444e}
.status[data-state="offline"]{--signal:#c3cad6;--surface:#21252d}
.status-copy{max-width:68%}
.label{color:#d2d8e1;font-size:.78rem;letter-spacing:.12em}
#state{font-size:clamp(2.15rem,8vw,3.5rem);line-height:1.15;margin:.35rem 0 .55rem;color:var(--signal)}
.signal{position:absolute;z-index:-1;top:50%;right:clamp(.75rem,4vw,2rem);transform:translateY(-50%);display:grid;place-items:center;width:clamp(4.25rem,20vw,7rem);aspect-ratio:1;border-radius:50%;border:1px solid currentColor;color:var(--signal);opacity:.78}
.signal:before,.signal:after{content:"";grid-area:1/1;border-radius:50%;aspect-ratio:1}
.signal:before{width:69%;border:1px solid currentColor;opacity:.55}
.signal:after{width:28%;background:currentColor;box-shadow:0 0 1.2rem currentColor}
.status-art{display:none;position:absolute;top:50%;right:clamp(.5rem,3vw,1.25rem);transform:translateY(-50%);width:clamp(6rem,32%,10rem);height:calc(100% - 1.25rem);object-fit:contain}
.status[data-state="vacant"] .status-art.vacant[data-ready],
.status[data-state="occupied"] .status-art.occupied[data-ready]{display:block}
.status[data-state="vacant"][data-vacant-art] .signal,
.status[data-state="occupied"][data-occupied-art] .signal{display:none}
.controls{margin-top:.85rem;padding:1rem 1rem .65rem;background:#1b1e25;border:1px solid #383e49;border-radius:1.1rem}
.controls h2{font-size:.96rem}
.hint,#note{font-size:.8rem;color:#bac2cf}
.hint{margin:.18rem 0 .85rem}
.actions{display:grid}
button{display:flex;align-items:center;justify-content:center;gap:.5rem;min-height:3rem;padding:.5rem .35rem;border:1px solid #535b68;border-radius:.72rem;background:#252a33;color:#f5f6f8;font:inherit;font-weight:650;cursor:pointer}
button:hover:not(:disabled){background:#343b46}
button:focus-visible{outline:2px solid #f5f6f8;outline-offset:3px}
button:disabled{color:#a6afbd;cursor:default}
button .action-dot{color:#8ce7ba}
#note{min-height:1.2em;margin-top:.45rem}
</style>
</head>
<body>
<main>
  <header>
    <h1>厕所状态</h1>
    <span id="connection" class="connection">连接中</span>
  </header>
  <section id="card" class="status" data-state="connecting" aria-live="polite">
    <div class="status-copy">
      <p class="label">当前状态</p>
      <h2 id="state">连接中</h2>
    </div>
    <span class="signal" aria-hidden="true"></span>
    <img class="status-art vacant" alt="" decoding="async"
         src="/vacant.png" onload="this.dataset.ready='';this.parentElement.dataset.vacantArt=''">
    <img class="status-art occupied" alt="" decoding="async"
         src="/occupied.png" onload="this.dataset.ready='';this.parentElement.dataset.occupiedArt=''">
  </section>
  <section class="controls">
    <h2>状态刷新</h2>
    <p class="hint">踩一下门口的开关也可以刷新。</p>
    <div class="actions">
      <button id="refresh" type="button"><span class="action-dot" aria-hidden="true"></span>刷新状态</button>
    </div>
    <p id="note" role="status"></p>
  </section>
</main>
<script>
const card = document.querySelector('#card');
const statusBox = document.querySelector('#state');
const connection = document.querySelector('#connection');
const note = document.querySelector('#note');
const refreshButton = document.querySelector('#refresh');
const states = {
  vacant: '空闲',
  occupied: '有人',
  unknown: '待确认',
  offline: '无法连接'
};
let refreshing = false;
let activeRequest;
let pollTimer;

function render(state) {
  const online = state !== 'offline';
  card.dataset.state = state;
  statusBox.textContent = states[state];
  connection.dataset.online = String(online);
  connection.textContent = online ? '局域网在线' : '连接中断';
}

async function requestStatus(force = false) {
  clearTimeout(pollTimer);
  if (activeRequest) activeRequest.abort();
  const controller = new AbortController();
  activeRequest = controller;
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const options = {cache: 'no-store', signal: controller.signal};
    if (force) options.method = 'POST';
    const response = await fetch(force ? '/api/refresh' : '/api/status', options);
    if (!response.ok) throw Error(response.status);
    const {state, radar_ok} = await response.json();
    if (!['vacant', 'occupied', 'unknown'].includes(state)) throw Error('Invalid state');
    if (activeRequest === controller) {
      render(state);
      note.textContent = radar_ok === false
        ? (state === 'unknown' ? '雷达暂不可用。' : '雷达暂不可用，显示上次状态。')
        : '';
    }
  } catch (error) {
    if (activeRequest === controller) {
      render('offline');
      if (force) note.textContent = '刷新失败，请重试。';
    }
  } finally {
    clearTimeout(timeout);
    if (activeRequest === controller) {
      activeRequest = null;
      refreshing = false;
      refreshButton.disabled = false;
      pollTimer = setTimeout(requestStatus, 2000);
    }
  }
}

refreshButton.addEventListener('click', () => {
  if (refreshing) return;
  refreshing = true;
  refreshButton.disabled = true;
  note.textContent = '正在刷新…';
  requestStatus(true);
});
requestStatus();
</script>
</body>
</html>""".encode("utf-8")


async def show_status_leds():
    blink_on = False
    while True:
        if wlan is not None and wlan.isconnected():
            blink_on = False
            if state == "vacant":
                red.off()
                green.on()
            else:
                green.off()
                red.value(state == "occupied")
        else:
            blink_on = not blink_on
            green.off()
            red.value(blink_on)
        await asyncio.sleep_ms(500)


async def watch_pedal():
    stable = last_reading = pedal.value()
    changed_at = ticks_ms()
    while True:
        reading = pedal.value()
        now = ticks_ms()
        if reading != last_reading:
            last_reading = reading
            changed_at = now
        elif reading != stable and ticks_diff(now, changed_at) >= DEBOUNCE_MS:
            stable = reading
            if stable == 0:
                refresh_requested.set()
        await asyncio.sleep_ms(10)


async def read_radar():
    reader, writer = await asyncio.open_connection(RADAR_HOST, RADAR_PORT)
    try:
        request = (
            "GET /api/presence HTTP/1.1\r\n"
            "Host: {}:{}\r\nConnection: close\r\n\r\n"
        ).format(RADAR_HOST, RADAR_PORT)
        writer.write(request.encode("ascii"))
        await writer.drain()
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = await reader.read(256)
            if not chunk or len(response) + len(chunk) > 1024:
                raise ValueError("Invalid radar HTTP headers")
            response += chunk
        headers, body = response.split(b"\r\n\r\n", 1)
        lines = headers.split(b"\r\n")
        status = lines[0].split()
        if len(status) < 2 or status[1] != b"200":
            code = status[1].decode() if len(status) >= 2 else "invalid"
            raise ValueError("Radar HTTP " + code)
        length = None
        for line in lines[1:]:
            key, _, value = line.partition(b":")
            if key.lower() == b"content-length":
                length = int(value.strip())
                break
        if length is None or not 0 < length <= 256:
            raise ValueError("Invalid radar Content-Length")
        if len(body) < length:
            body += await reader.readexactly(length - len(body))
        body = body[:length]
        data = json.loads(body.decode("utf-8"))
        if isinstance(data, dict):
            present = data.get("present")
            if present is True:
                return "occupied"
            if present is False:
                return "vacant"
        raise ValueError("Invalid radar state")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def refresh_status():
    global refresh_revision, state, radar_error
    revision = refresh_revision
    async with refresh_lock:
        # A radar read that already completed while we waited can serve both requests.
        if revision == refresh_revision:
            if RADAR_HOST and network_ready.is_set():
                try:
                    value = await asyncio.wait_for_ms(read_radar(), RADAR_TIMEOUT_MS)
                except (OSError, asyncio.TimeoutError, ValueError, EOFError) as error:
                    detail = "timeout" if isinstance(error, asyncio.TimeoutError) else str(error) or type(error).__name__
                    if detail != radar_error:
                        print("Radar read {}:{}:".format(RADAR_HOST, RADAR_PORT), detail)
                    radar_error = detail
                else:
                    if radar_error is not None:
                        print("Radar connection recovered")
                    radar_error = None
                    state = value
            refresh_revision += 1
        return state


async def poll_radar():
    while True:
        await network_ready.wait()
        refresh_requested.clear()
        await refresh_status()
        try:
            await asyncio.wait_for_ms(refresh_requested.wait(), RADAR_POLL_MS)
        except asyncio.TimeoutError:
            pass


async def read_request(reader):
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        chunk = await reader.read(256)
        if not chunk or len(buffer) + len(chunk) > 4096:
            raise ValueError("Invalid headers")
        buffer += chunk
    head, body = buffer.split(b"\r\n\r\n", 1)
    lines = head.split(b"\r\n")
    method, path, _ = lines[0].split()
    headers = {}
    for line in lines[1:]:
        key, value = line.split(b":", 1)
        headers[key.lower()] = value.strip()
    if headers.get(b"transfer-encoding"):
        raise ValueError("Unsupported transfer encoding")
    length = int(headers.get(b"content-length", b"0"))
    if not 0 <= length <= 128:
        raise ValueError("Invalid body length")
    if len(body) < length:
        body += await reader.readexactly(length - len(body))
    return method, path, headers, body[:length]


def json_response(status, payload):
    return status, "application/json", json.dumps(payload).encode("utf-8")


async def route(method, path, body):
    if method == b"GET" and path == b"/":
        return "200 OK", "text/html; charset=utf-8", PAGE
    if path == b"/api/status":
        if method != b"GET":
            return json_response("405 Method Not Allowed", {"error": "use_get"})
        return json_response("200 OK", {"state": state, "radar_ok": radar_error is None})
    if path == b"/api/refresh":
        if method != b"POST":
            return json_response("405 Method Not Allowed", {"error": "use_post"})
        if body:
            return json_response("400 Bad Request", {"error": "expected_empty_body"})
        value = await refresh_status()
        return json_response("200 OK", {"state": value, "radar_ok": radar_error is None})
    return json_response("404 Not Found", {"error": "not_found"})


# Embedded indexed PNGs keep deployment to one file.
ILLUSTRATIONS = {
    b"/vacant.png": (
        b"iVBORw0KGgoAAAANSUhEUgAAAOAAAADgCAMAAAAt85rTAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAGAUExURQAA"
        b"AAAAABA6KbX31qX31rX33gAxGb335r331hlKOghCKVKEa4S1lGN7Ib1znL1zGWMhnL0hnL0hGQApGcX35pRz3oR7YxkQGWut"
        b"lIxznHPmGSFC5nO1GSFCtSHmvSGtvZR7ISEQ3u9z3u9zWpQh3u8h3u8hWiEQWu9znO9zGZQhnO8hnO8hGSEQnLW1hObmhObm"
        b"KbXmhLXmKea1hOa1KbW1KYTejClaSjFCc3O1SiHmOiFz5nPmSjqleyFztSG1EBBCezpzWiHm7zrmeyGt74zevRCtexDmexlz"
        b"c3Pm5kJ7c3O15rX35mPejKXmzjp7GQAxKRB7GSHmCCG1QnO9vVqlhIwQWmMQGVqUjKX33hBrQmOE3mNj3r3e1jFzSu/e1sW1"
        b"1u+11ik6EIxCWmNCGb2M3r2MWmM63r063r06WmMQWpQQGb1j3r1jWmMQ3r0Q3r0QWpy91mNjnGvmvZzevVpCWpRCGQgxMTE6"
        b"Otb37973xSkQAJz3vbX3vQAQABApKVYR26wAAAABdFJOUwBA5thmAAAACXBIWXMAAA7DAAAOwwHHb6hkAAAlEUlEQVR4Xu19"
        b"zW7jPLJ2g1CJJqUdteCVhKssuOBG8AhcWIA5wNFNtICEgJPc+oenSMlOut+Z+RZj5z2ny4kjy063nlSxqlh/+vHjD/2hP/SH"
        b"/tAf+kN/6A/9oT/0C8XWtCK2UbSxjV/f/LuTijEuY2dt3/fWduMi4v8qjFGP/drknQaaei/arx/7u5LSfh2GgWh6Op+fz7Yn"
        b"GoZMq9NfP/k3pdgNAx2IuhcTP4wwQlg6HCgflPj60b8lqXbNhwMN63vUQgshjOmGAx2GSbx+/ezfklTrB6LDYQpeqVehlLdg"
        b"aJ68+p4yGmMbI56MMf+JKlTKLz3lgYaB3tb1fw5DxtGo+u4/+fX7EtS98p3t+6dTbzvvdBvV1w99Ia0OdnFdvzYDyZyJDmuY"
        b"vZunPH83gCrq5bxOlCV0vZRZ0moX1f5rXaH0muVqvVvc4r33i1OiC4eBhtl8/exDSQnh15RzpmZa1xAuDdT9MKzdv4Yo1Er4"
        b"JK3reur7fv2fya0DHQ75ewGMolsBLsxeaQMSrgvrQJSnszJ/LahavEGpHGg40JBlJhp6P0Cv2m9k6lXrgsy0dsq8YxHaU2/n"
        b"URnjn1KmYerEX64n9bLCKlSidCCaHE7Q+pe/c3eKcaZhCF00ugvTkDN8kWE4rOBdnwbKQbV/wUSh1gHIDs3hkMDJAx3cCo6u"
        b"38ZMtCrkPHXRqPOBBmpwrfxNmVb/rkI+DIfuL1aiFm9gF2OsP2jBIiRafv8bd6fWTwM9qXc1U2ZZa5gf1PCRDOp9PhDRWfyW"
        b"I6xkwDz+ZpDkmKnD+D20TOsPA52N8W+4KrCP4YEXDS53GGajLgPl/rfOpdLMrg0eOA+AcGb6b6Fl2pFks5hoSfI62r4goofE"
        b"x8MqYhgOOcTfIFRiwh+miGjDaxAiejgQNd/BWWt9kyf3LkIua698FYFjjDiBT/S5yU+/UaaK12CDX8FvgQZWMofDMD+ehXGh"
        b"fFHGFS5UiHzBOCL+wgGNbS+TtL+uQ6GxBqtwJlakB3CQ9ehvhfqOpLSa8uSMm4CjyCOvQCykTZWy9h/Im15SPgvFQZc2Rq2Z"
        b"naqYiWIhiqgWJUOH4cGrMLbwI5vFqKma6m0RloMCloEeGiAMAw1e2N52XQefUymtDdtB/m0WUsI3c5Dy4Wn8C+N5F4pqNnOW"
        b"47t6G4ocXhfhrmYYLYMkgjqhg+pyJuyI6DBN69rP8W3Ap7AAqzUcoEXzm3XmgQxUrSfviPpWBZmqMEJIed1VcNsrPh7e4kIH"
        b"Ws1ZwvAV75PyKrY1iH8Fh3RQa37rHhw9jF225i2vMXIEZWPZLpubPeSfRe/k8N4NlDvDrgv/RYiGEIvKZDNYBJ2WvnOjVlFH"
        b"81ce3n+bYien9pyTe59zVZQVHRZRoWoLq7yCl51ZiZLyuX4O7OrZDhY+AyG8bfUy00Gva287p8QjNKlWKY86Zdu6jXO77qzM"
        b"rGuQDVx1bIiUOtAQ3p+GDTxRAEOLyNaPHYZ+pdzHg8RifTurB3hs7VMO7UqXyAvoutq2pcccKxhvECN0NhMNXiWYAWbqsMYz"
        b"4hTF0y7shw6a9IglSjTkyd19MQqXyC3DML53xUJv2nP7sQGtfGShBYNkZ9ZMq7EVyeFwyNZYxH2v0k2U5ZMue0L8Wp7UvRGa"
        b"Lp/e1xyMImLBqoKIr+2g4Kt8LF4ANTQJT5Q7UTd+OD30Wtn1gPAGgGaiy6ziuXjgeGry3V02M0vnpezeLZuwnWG8Aq+P/Twf"
        b"Mq+zfQ9EF2NlUbZ45IN1Wvlutn1v584roeYp7/hooPXeAOMa2pBD67BIrgK6i2f9qtiukKE1tRtIjhrmbvN+hmF462fvnVLO"
        b"+bmfhqFs8gv+2a731qR68i5J//6UaW2GIn+7XN4clh+fkMseLHxrmffVf0WEiXJmCeWnzWQc6JAPXk+He++b9Cx6MFBOHmHp"
        b"z3i+vihH7ApAbZJaiLJXGdwvHCx4eB9RNA9rGzokGsjq5ZAndWcZFdGlfH63ya15dZUNO65bfHi6njkchiZbsw4UjF3fOGjD"
        b"LGOw26OsTcRKD1YLC6/13gBdtMNB6dSd8yH7tWjDHdsvPCwvmH3rYWjECJ9bqBelFg/d8rSuK4tp1aTsjB/e+lEre2Btem+A"
        b"Wl9k347ZB0lr8WX+Atf+gCQO6+J9z87oYMW6rsGeO+gWoYRSyi2L77qum7u5GxcVlX/i9Uj0dm8lYzyRa9fc+0NQlngZFUXz"
        b"+0f5IvI2ry6sxkp6M5bFEzFUIgT7e3ueuxHpCQ/Gwl3jIB0dcn9vZ621ctIw8mfnevYrfwH05RBfNHlK2c7ZOUrZLXUfVdUl"
        b"y+YwSADOSOAMsEBQPXK6d+RC6Cnb9znzxcm6/H73+PKSPPy0Mc/mQmTNVPbJrHwKsa4qwTX+fLEgl/t7ap4QgKDmF9+lPH45"
        b"UR+yXybys1zNOdMUC++L1qy/WLZNxQmFyj0kbCvuzL8fP6LNjVabm33z+PTijX9MN6eStN6NDSW3UEPesx0sEMuOtzjm+4IG"
        b"+5ou3ltAf/xoA4W2oy+AvjxukW0PxGEQczmbCw3nthmISgS17pY3A1+5SEPqhZnvnoSJ6kCd6Usk5j94vN2AZdbQavoMW/82"
        b"MYzio0GbVotfaDj0Dpmbu8cOW16Cl99zcGfd9dz09YM0qY6agxKmha3veB8Ba/82Fbk+TG9rsF63yqaU7L1FNM65USptgaZP"
        b"j3KB5fEL0v1Bi0sH8tpa3kNoLWI0BsUZQgittRbGmFb5Xub0j3T3VHbsh2BG1uRfL50x/XLilwfN8UKyE6hWkJKIpmkNoe/t"
        b"2bIf081nGyYpZQrey+7OAJVepX23DBDq/beQPgFrDtPnD1GPOH4wvnue7dNpvUyXJKXk6gwmmbOkFM6ufT/L8c5mUKhLPpt+"
        b"C3peQXw+8btH/UGIykhadYyQS6FfeKfrx+fxeT7b2Z7n53l0qjVRRSvHOyuZ6Ii6dqUvzucvaG4fb9vb5UeadCepUUK/6heB"
        b"ErUXIaJpjTCxbY1R69m0QgglROyP/s4cbD0lr5FPusKqaw+SCPm8xVtP3Wqf5pCcJxoWIZRW+lXhB+Dw04syPq8MTwvdno7+"
        b"zhw0HZTo1Ufbv95uAF3XZjES2x+hvkFeNUT+o6DSr2ChEkxKqDjmExj4Ctgh3duTMc95UstXHDePDet02CSzcnb/LFEnpiZ3"
        b"RmnxCkhaCWWUQ5xeCd12suezQui4JndnLWrO+fLhOZp2i6mwarcTRUyvZuPzn4JsuxLZVrxqcInZNx9ybnr1oZWYpYVFfAHe"
        b"adJ3dtVam9e2mMHPED9D/QT+0wNed480jI3bulMi9nnq7ZQPTggzSysEkAPg5c4S+iP2MpiOt/G/A4Cv61k87Sp0A94c6GRO"
        b"B+qjBpegTESXRuG96vMkhDnn2QCeEsKlcHeANgMgX+mvGKu2vDlzq1y25SifzBNRAAQDIEo57yeZgw40ijjn+aMwNy50ujfA"
        b"tpfhfeaNPB7livGzrLly9m1jYwWLTxUty68pvJ+I+qg+nF1B03TIiSiPXlrT9nKEFhVCtT4/3VnHXDn4mVW3bKqs3d+rIK+f"
        b"oGB6otB+LBwV5Y0SNr/SOtmL9pS7ahYFAH+9gv8ygYOmk7dwdhgVx4314xefP1t2hFYOvTA21yxa2Qjm5y7PERyMvAKFGPPz"
        b"vQFGm9dY1uCVO9sDwMo63GzEFWc5xYIKDsLbFh0i+Jwze1vho4ogvYgn6dtiEuMsz/cGKGyejMcavLl2NntXu95U3XmLvYLk"
        b"P0EB2EclzlPzFvq5c4tXi1M2n7Ro1+yrW2Ps3XdLSA5Owhd8uNgdxy8c285u/LvClL05yWMvhGi1gpsdzUiT7ScZIJhBwk2F"
        b"jLYn6e8OsJNJcbwempGvf+PWzqY35uh+8kZ/liM6tYGkjWzMX+CoCeH6ROEZmwu1Jlf9UhHS3TP0sZPk1MaQ8nSjU6Yr2s9b"
        b"iJunRP178WTY5XxlxzoaVXwXoSfidAUYHMjdeTOBAkPpxYV90Z0lNz9ujnbf5RNMaFHELHLX6ldsicDBwkyEZIRQqalQhbqk"
        b"u8e1W5fy/L4irr3h2GFcTd10s3kqb14dtYZkpydKXdkdYbdbXVJ43UqoZuKXOJwmfW9PRqs3aVEI8pVdfLBvd5l9N3z7BDah"
        b"zI181EK8biYd34WNLl3qS7ii92YgvG0KZoaIbruhjXE3cK9nrq+u7xJ29OTKpg+LsDByd7DXIqIvYknhzpslqFGbUe6yXWxR"
        b"KsVKvE07n64suzUUG0jdZZZD7AV5O8GM5KMXschgCleFl/39OWhm/PF/4c3+Estvl9Ov4PjPQauwcFvKiuNdvS74EKX58HQq"
        b"OkaZTt49rv3jR/TEdYM7r/AEnbK/3E5cmQnEzF1mJwXUkpxaLV4BTOtdOpltY+5b7OaFMrN8QJOdUG/DiSO/O18KrFueVqgw"
        b"hbc4yw+a40SDNeqlMm5TMnzcgm3lRDzLuwfuwcLTcIko+twueAsqVVxl0d1ong37hpW8ogP5tgrlhq4AfRFgW2Vnf3xE+0s7"
        b"07Coy375ONg0Cdu/W1BX03g9SMgukduFsnKxomzPcq6Y4Yre25GBjC5Dnt/DdRHefm1suu4mrs/1F9La9pLY1r3Ccdnls4JE"
        b"tL5iD+necW2Q0Ktcy6b+qi83L7SAucW+Y9zOkDWXRCHCT2NInzioo5UdtoOgS3N3Tw30YSVi0zeMubIHCxIRGbzcwENsq4XE"
        b"CRpdIurgfsLP3iFuEnuSvrjh8NTuXYfHJHzK1vRVRm82S/Wrgr0CvwYtOOemO0rkYd6LH8P7iR1hG44eR+x2P8CRKe04NEWP"
        b"uMz1uvnrJu9Svyo3K2Y8UTCBaGILqLBRQm6CRbK4M2JNrirYRZ4eAhC7etmZsmUqF39j6D9B/o2xkJ2YkuwBDYiQPauLUGPU"
        b"gxCXBC8Vdt4fnx6gRLkqHUnMLtdrrhB+ldUrJ29OkerKVkIJzZ7oVZVyPgkLryrW7iF2HgQ9P8Zmjzx9hvDLEQ42A0kBUe2k"
        b"2D9j1VkEFOzUsPPuMlWTbx4QU6sUPclQE/W/gLrd25bv8qqIK3UviejJgFuv0DOsS/m4AMYesEqtlY9wZECqDZJ8nHZjf7PU"
        b"KiJ815W5v42tYBM7SnKMLxyvQBIQYYtXdrlBZqGAk0gU3j+9uxO2FBcOcJfIe0VUkxIV1m4drsxFhcXKOrSmdplpnCasjw8v"
        b"wV6GuN4/prYRWIg+Fkq997PtV0grIr47ks/iuX0lUo4S2WLz6j6JObhRHJH+LIsz3b+Ucqd2SSkpR6Oe584p5b+I4g0jb98Z"
        b"OK/Ecc8apCiM2zko2jnPkfWNcGl6jBlkMnOmNSp1QTtnmgRHaTa+caLwFhmj23dKoW6Hqm/Gz9XKq/YszxyxQA/m3ZODN/Sh"
        b"JqLwbiVwEBu3G5ax61n4SHSZGs4eNYcU3p+OiRZTzd+Ok1dkiapZ2SFD/ypiJ//xICXKpD0YF/i65dP7jKIzNDl8kUzquaLe"
        b"dytaPZxLqaR2950EK092Y4orepJji1CNNvZhZpDJ6Y5OujQvJWeQhu5sHy5TLfssGCnEeVrX87zE0NAJwZjkefWV3dK29F44"
        b"VQ8Ohmb54CWop8dZCSbXqqWED2lSNvTz6JFeQA3obEOVy+y2HKBfiDSKmcHA4mDva7B4MmULsRKLKyJO4e5h7StpnrZoZlSW"
        b"N0NQVAoj04TOW6+0MBrFrtaqkPAnSITKyLgmIgUJLJbhqmoqA19ROMJAjUvy7tndSjpG7ZbR9pMHexIytrPtQ4PmTZRFojh7"
        b"fTp33kEV8lqkYJQzT0OivuDaImrVry4/tI4qBaVehPGXfPp1MsQdSMdWebtipcls9fwUJqL5o3NOqX9COPsA4eTZXJLId6Ug"
        b"g7zqxiAT/LDd/nHerGLjreGrFv6IQjV9TsdTe/8VqEQUo33juT/omybruNgz2kzUTL2dPYAq50csw3TMzrL1IFJoRk6JXAnL"
        b"815wE8zKR2wN21nO72KccprvXcPFk9M8+jNrwwNLnqRpDXalhAZ4NI5Rmi4BraoA6r1mO0LU6DUnyo1/j61AFUzxrSu4jZsv"
        b"QqXklhPln4u5t4KJUc2YgbY3qkD0UukA2JrNm6YBUD6Tpmm1c1wJ9evNJPy5t1ZH2/PaBKIP0X5sShQURSsCTSEdQyfurV9i"
        b"u9gJ+4bSrVLbi/DYD25e8ECDQyJJqpsmGIkQlY7mXa3yKLOUzSWgI3ksEl1YqZw/TymRDM/i3uwT0fWEZj6G8Lkl5Fobu3V+"
        b"XF0ZohWtx0tn1TJgEmB0bpztKUzpeITCrUNJQJeJcCI9dere8GLreoxsKgNDGFTBBSZBHAciGEGW37Q1j5VDNAf259l3iRLl"
        b"ZLWJbdQay/PZnp7CdEmUUHN/PKZ0CdYr8y/m6P1XSKEBBSObGBIuvHCSUKBE02UN4dSHPoR1rdtfALsylkhiAiA3kjR5LTpU"
        b"iDZ+oOaeOz+dR2fkopSO9x9fHGOHQTelibP2wqE/mi4oUILL0rZtG2NrYqu1810Pwwhf9JaRW6tyQ2sJhxajgNVnzItTDqM7"
        b"zQMMuxIqlMb2xMiYI1hNXsWo/tl19tSHNUzrZQ3rqYd10EKrrodmuS7HfX1Skn275atL3NCMk0xWqTsLZqEoOuJxL5WBcFHS"
        b"2vEo0bBOpV8FC4j1BV4dU1r72Wnt7YWF9euDiIvPdydN9cfjNLb6Ifha1aNRGA19RakM9DarqObQsAqETT9ZO5/neZ7Ptj+F"
        b"cKF0lDJNoVMvPpTN1M2jOTT57JeamRfC+AT2tY/ZNrRulRh1VmdrpWEIPqr5ApWZQv88OqVjq9vYYqAolmILYzbb0JA8ptUL"
        b"jGG8BccsDM4aBNLAQkuy4SD31//7HmT8VEZqlFkvRKtvfUhSNtDmwpg2lo0pltMLYmR8zdG0Qvn550XKqYuIZHyBSOrEQacX"
        b"oUKik0Ku7BEC2nqYdugG9smGyWu/ouWtU9zot0UdFDYE12oC6Big/FDjT8oXr96uTg8jTKRCF/WraEfUc7WI/t5fe5Ze61pv"
        b"DA4OViyrlKtVLU/81tCAvCso+wFO9hW98VKCfqJtnU1yVjw371abuj5gRzsnOflWC+EfMfYdCST0C1d/pVl0L2XotKkiWTNB"
        b"dScHrFvCj7latwlGWTm7XdWwNw6AkxDREp3AbuPvPvGnzjXdJoQ2h7xqn+Q0vhj9opHWU+KlDG5/wSacsYKVrziu9pvP6Gjc"
        b"5J9uhJTXYEjKWEpWc2l2eICKURr2oXa0I1B7xgYU2q54IFc2AUXNhJXST5bZ+i5DdONY7OG2Bt9UmNRCcuYeQdPffVQFl/Wy"
        b"71hcMwq6z8GZGter4ndjrIs41h8ca6kpdk4fRe0/WUM6qUSuy6eIP0/rjnev6UUS/i3VWBFigtpKq2Nh0sueUtj15g5uT2nu"
        b"7/BB6zG1Yn8Mnc/J+VQzZ/bn3d1rzLWFA8PD6ppDXp6RDilFj1fFgqWIM9f45oa2snc7eDUclik+N0f5LSXVIYOGX5HdIxiI"
        b"gXd1aDL1Lj+jhQqx5yuWEmrn9j/NSmYLTe+MK+dQjl3sxCahQTd00POFP2fs3Ts8qwmsE+0aksvJihdug1OIE0FZcliz1g5w"
        b"rK/wrKK7Vr6wcSzB4W3nn/LSDTRFywkKIS4PqFlGZqzMzAATL/50LSjjdfiCypZi8ZhBn4LweGbeFvD6BcXBnxjYrolO7Xoy"
        b"mtO59+4iB/HM0DoAhU6dR7dixVCsHOuHgrmi2+HzM1eHwDsVqnUHdkYrQCI1y2boNHEPZGvTvQdScYyiz2VeMjj4VINetxiu"
        b"r8sB5/X2UzeffBG+2Bp+YK80q4Q5Yp1cPiAYTbg/vh+qPW069ICKlsq9qjXrpfMTyyHKJW7ObR9nN6flzcSOL1Fow9BI+/5z"
        b"4o/cf1IFSC/9UKfWYII0d4IxEF6BpbCssKyWDrSRO1Ur4254qyAKlXclEodMd5OUk6yYP+zxEWUUauwweZBDMIdaHb9JXK2I"
        b"KMex5WitHxEUQxyCYZYlCoh+ql14lYNECk4NYUQly0S8PKSaUIdlM4MYKJmtKd0NfOmvGpxkcp1dExJmGXEZovU0O/FRnTRh"
        b"lp6n398oUHILUUMX4+WZa3qXh9SiaTEtobIQAZkmowi+SF/xLpFV8P10zGkNdn7uuufuGcnrlPNkufWv/eBQMVKf24OocQvS"
        b"FORimriuyZzvPomDSazWIZS2zcwm6rc1VURPqG6S6dQtfHuXD9xj6cNE3OXFTlIGZYTvZUkLFt3C/JsU+w/Jv5/Il1KfcPcx"
        b"B0ymzyqUzW4Zr0956iB7Ne8sOpKnTiEiw+41LD3voaIx2tsOBRX50+LDHymgzhc9E2bOttRku/T0CAb+aOe8qm3sconKkFxH"
        b"XSAKt8rT0rZawaEp1oA5+6JFNFF5SzlV0wDvrMrnbCxnTbv3Tv4sIZ2P5wcVE0ZHGXGGGqbntUhEb2cnjDCjnLA1hAOKKFo1"
        b"e6xBlT+vCZrlVrVsOSb0AhE9v4/HSUHDaGEe0L9aKAbiwXVw2LZUGWeRcIcrPyIKKsAEUGwFpveopbMrJ39rFHzjHedI5zhz"
        b"rUKzvD/L5Ph3lXB0eoAbA+LpxJ3j4YIspSW2zfmkw4qbWHq3KJ457Lzvzig2RDD4uugYGfugBBWlVp5TuCpzRiCtMB2dVw8C"
        b"yIV2+Vlz2qVcdkm8lJT1wDNBCYW9PNcOyYkSPL0VS/404h1K9ZLFk6dUJIW+T9bG6yO2goVEfMpN7kXX8AhzHj54c/HI/jFD"
        b"y2m83t+qT4WFRHZRc4J0yot/dwF98nX/8bGkB9YSolw65aZTtkS3Kwc3z6Se2QDdgqpnMAKdGqvU+ZATsmazQS/CiSNzzEHT"
        b"PyJYsRFiCRgTsi5qblC4VIa81jXJwleB3WQebh6J8hS8dj02E0Syd2BfemYHrW43HlnO+0OozvhDbiiHRXUr1lxh4rXm4Jqk"
        b"/vLFqfqnUeH3UGRAFJxR9nj86VA0UiIcqJV8QHPnlURYdcTff8jrrBwwDhgGurNoe+aXnJ1hxgEc0r/KB6TwE0n55N5jl2Sa"
        b"xYcWym0pm5QeEA+9kjnn5N/dCsuWmR++X5tSS7HjKpu8KpOoXeP7Dzq1nOGrQTZpsur9Zb7Io3Wc1egWDDMSwiDU+vU/vSeh"
        b"bSAFZ5YAi4B7C1rvcGtBvjUkjL4kWZ+BusG+AnUSvis1CLAgTej0u5onKU++LSNwTltMIz1kq3sloaY0Sdmrd9dPcJ3BubXv"
        b"vHpl484pa9A8dzwMXKll5NKDWjAzHIAu+j7J408fWy44MHOPam0lTP9gBvK8g5OfJJ0cKvCYa5RQCjpdcIfWDuO+F7dgP49p"
        b"oJjnk9ne8wcv/ajfjTuHo0wnL9pakS0mzCTmfcSj3NCdtD8mFeeLlBfsjLxdG3AH14/SHtxwBp5bhoByKTq/BX9ttZ0ypuWF"
        b"KKfZtS0CAqw75xqvj0E+P1LDgLQOsjdGjeGYU5hda8QyQ88ARqlert9bFRdN4cl2i27fhRt7HvD6jxG7Rg6/IJgTJ8tZ/dan"
        b"+9/H5Rf6mFNCaFY4ixuYTn3nSnlBd+77gNq5aWrepgvuSWvtPJbtfVT+HKaU5TGcUHaGuDdnSuFdW+m4r0xNj2fgjx+tnmTf"
        b"Ci1QwjyjuEKi/tMvKEfn+9C2gm8IXV7gri1lMm+W6XJ6dhqiWfrKOClVOnJ55zhjVP7X/+/+FGdoAg7Wx1a4cWbOZJmaSzj1"
        b"rD/n7jxb1P+sUwPBzccUfuJ2V63gPQMHigsLWXOOBp6oS3J5yE7+C2kVylgQnlKLmwYqNz7b0zqlUuzJFfal4ildpvWntSNu"
        b"f43ymfJbSEbtOI0/Fga2lk7/9hbZdyHhE3HLfglKYBx222JQGO70MT53z+fz/Nw9j+VmglHwfcwRyIBgbpUIHNnnkFSQHfva"
        b"LqXl8SsQpOKTTIoHYRb3sabdhTAxCsQLW44XtjFyBANFCEWdcKkFH+GbS2rQx8KcNadHtVb/SkYliSaGyotyUPIRnKzn7/qy"
        b"NjnyCe41ZiphKbxwCSoU0ezH2/grITmEySCVg/i5F5EIlMQwS7dGVebaxjZ8738YnnZn+f1ojw+YYvRXpFpL5K9Xip8ldw2o"
        b"JZm2ncdzreaqCcPaXI3gadvLSReTn9JjW8o+E5yqtCDkuYU/udGvtN7yonspDR4vm1AiALxJcYEL12U8HnngJC/F72ADd4rq"
        b"gpvKVKoQ6w+Y8FJlsQtn+SRYi78BV7C9aGXGJGeU8L0KEehRLWV/QVFNjLBefZlEWJEUQ7dXGe5/BqQR+WRZpGZp6MTbQR3V"
        b"lNzjYmm/pegmDtbvqEqdIQw5BomwQi2Rsm32GyMvWVL8NT78JING2aQQbXf8XhIKat1FTh4bVbaFN/1wSChtqPZO+JIArgzU"
        b"GCmSjtPWD2nm4yNK7/4NgYdpLFn4TTCZNoZV48gvS1lzeYm1abokA4rO+Xzsj99sCTK16qfE8AIGUNjIEAo8Lr94qQXbvE7r"
        b"ARiMAHJAVXa19z8fGyz8K2oFyn05Q1bZs22B9hO7CgX2UsgFBzvIo9Vm5yoc0m/IQbRnzUnyQNAbJrEYfpLZWq6N0kshPoyy"
        b"6Xjhrv/tD2DCsfuOHPzxQxkXSvr9Bl7x0bb6oCqXG2sN4oXpxMmk7RcwKO07rkEmo9GDZgtE7ka9QgXL2DJs/owRyk45BR7v"
        b"t7H8FUpGnr+ZGbySQFcIVYi83cPSgquGqy+tBowkGtWFlNNPL7D6imAXsx+ttN/IE/1KbQxINvT+hdl43R8VweRyUiPUiGAv"
        b"CmZgO9tzZ7hKnz/bzsf+23KwzNi+nC4yJ7T2gMplV0E1QrnRXqQ8BuuUMUWI15rSZQtpzsef3xlg9MdJRNfZEFY7Vn+l4ETe"
        b"ol+naT3No0MjZ9GbsUOTCyPFUzsix/v1n/0+1HqMwEas8EO9Lq9bfTNfv3PeOacj2kGveyUx2d16gtUuXb7Pfv5XMgywXHqJ"
        b"wxTdUQBskRkmRv9i/HGby18+4i7far/7lUyXMCqkwoB3VtX/RhVdRaNFe+aqmOsnHj4j5l/TFhorpbBX813tX1E5u1+D91d0"
        b"DxRiDwBpl+9q6ctgUb4jErhTfc7iZb/UvcQNZna+XUJxPXaM2y7D3v8eJ/8fJH5Ky54zQt3lgjc35QoNPNym3I21A2v/NrM8"
        b"vTw49fnXhLSvj/tAproEN5ib5O5nXrSxx66YQxAf+CPm4Xz9l78JxaVJfMu5K6Y6JZQP8LTF2Aq1p8SDYOvnsQZduij7XRG2"
        b"XZoKFnZObrTnRkBWY2x8cEnFOd8Qo3zE6uPzdwU4l3ST4GATb+MLYxAlxJ6ijLMtyxCrVE1sNm8GouuXf+iTfES/0n9C8YQ7"
        b"ztUu5H1pFYu3bXZv2CWEu+AmNddME7hqrDz+/J6mUIsLMmCsP6pSZFVS5LI28ZYGBDYbnBLcwbJE62jOMoX1IcOl/y0J10CJ"
        b"bgqmcuVLkmU3eOIFkzSvfgE2Fa+tsOk42sv3dLhx989q0TbNuUljSVFUVvJ7eDKdDPUzBbXRJ5m6NnyLFP2v1PIsvi3yuSHh"
        b"WMUWEr1GRZGKMB1mpJU4OAT4w62y8e+4QeTXf/tbEFJ7RR7R38Nqsiw+fnDsqfrgzLRXYZ7BQeY53mi7JC/KLMfjA3oG/xOK"
        b"4Tjz/RCB4hWhQVhuWMWNbWBn0TJMENHqyLwiBkzyH9hAHR/R9PkfELY6I2/U2V/ZhLEUYQMG94bU5clMhJIp6DARIch0NqZL"
        b"x29QBPQ7wm48OSSJqqLhJP0VZmXUbgpRJcVKpqiYjmTwxpyPaXz/+k9/D1Lay8t1aiYuuoR8S3K3LDwd8XaRSv3SosuF28xU"
        b"kMcnZdqT/LYbeqWskxhhXnhUUkf6tfRgfzWGvFHE1iHx7fYEKpo7w20FD61j/lfUuuS7U+nHfqnVBkC75wWrginvM14dUZJp"
        b"sPropAzGN52+qf5EtGKUF74rYK1bYm+U2cO3JK8sLAZid1QdKg5skpdRG3E+Huf2W7poTK09cnqp6EmsrLKhuKqXokCLZ1pU"
        b"TVRenZucrIqtCjKN3xjfjxjSRR6DN9vATI7EFAtexlhU617cGRbX1s3TMQUf2w/kef/5bcUTDGxPcn5OmU6disXaVxNReFgS"
        b"v3UNglA6e0qZwijaVp0kxv98/Ue/FYlA9t31ScpLPy4vaJWsrLxaQQ7+mo/aKjllmYLXxohuQlPd9/Q/dyrFWK2bUfqbpsBN"
        b"hBinjJZsE4vgYrrviBxFgyLSYMFss5yO8ruzjzeDKZ0wHBT1zROhdz7RNK2hPz3ZvrcnzP1bp8Ql60fMzXOoLjXOkgyL/ubs"
        b"A7U+5clDNI1QfpxP4dIkzDHkkY218DdNl58nLvyNH60wwtnE066+/mPfkVTruUeHcyzIISGjtKDy9/x8Pj9jXi9kFvNGYxtF"
        b"a4TqAtuI72wcPhHmNmY5cfKzZX0itqJ7Ht5Y5ksb0YLHy7lvpJxm9d2Vyy3FVs0hQTmeO57bb4wwH5G/0DNh0GCGKcU92gtk"
        b"sqP+23CvEoakYbgoVMy0orng3M3d2HVdh/miPUrysRxTc5q9in83eEwtultm+3O9oCCBqUzw58N0CcHOo9e6jX9HdIXa1pRR"
        b"qePz+XnmLjs7z+fnkfsLeKDq11/5O1Js37nHh9slSpNPa/5XIPtDf+gP/aH/m/T/AOM1fqCXr/ycAAAAAElFTkSuQmCC"
    ),
    b"/occupied.png": (
        b"iVBORw0KGgoAAAANSUhEUgAAAOAAAADgCAMAAAAt85rTAAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAGAUExURQAA"
        b"AAAAAFohMVopMf/Fxe+lrffFzmspOkoQGUohKeaUnHtCSoxKUpRaY/fe3sWEjPe1xWtCQsWUpYQpQve1vbXetXuUtXPeteYh"
        b"hGvec94QCNZSQpSUIXsZ5tZSEHsZtdaUENa9c0oQKeaMe2uUc4xSIdbeQpzeIb2U3rXe5nuU5nPe5r17e3ta5ntatVoZIbVr"
        b"e70he5zec5yUc4wZGWuUIdaUOtbvc95ae+8Q1msZe5Qhe3NaezrmGRDmWhBzWhB73hB7nBBzGRCtGRCtWhBC3hBCnBC13hC1"
        b"nDoQ1joIGRAQe61ja++U1pxjc2MpMRA6GRA6WhDm3uZSvRDmnAjmGULmWkJzWkJ73kJ7nEJzGUKtGUKtWkJC3kJCnEK13kK1"
        b"nEIIcwgI1mNKGe/eEGveOsXeEGveEEI6GSEAAL0Zve8ZQsUZQhAIKUI6WkLm3uZS70LmnL1S5u/erb0Z77VStffF1mMQQu+1"
        b"3u/FxWMpGe/FrWMhMWMIMQAQAAAACDLQ9zUAAAABdFJOUwBA5thmAAAACXBIWXMAAA7DAAAOwwHHb6hkAAAsLklEQVR4Xu19"
        b"y27jSJcmO3gCVNyTVOxm1TT+HYEIwJtczBMIBDmPUbmZTQECmHL3sw++E0Ha6XJWVVdZmf4xdaxM2xJl8fDcr2yaf+Af+Af+"
        b"gX/gH/jRkMRqjLXOOWfNuR1fv/5vDamzbgo6aC2llFoPOkyz6V4fhiOf1vT6uY8OwswhaCmjfPGkj1KH2X598VTTJIPLMNmn"
        b"b5792JBWFzTj1nX9+XwQreuemibq4F4g02UQOFuzPj/3weF0xjk3zblfz31nVmOMrS91fXduGqm1qyyZLKN3Vi//wMeGcc1B"
        b"xuZr178pbk1/ZhTDGb8oxm/H9t8CkpNMvc68fuWA/mzAqEDLQPu4fyPdejkHoNe9TbwDgL2WU7dqqf+t6AfyNRC+1y+8BgP6"
        b"RpulltO/EX5ruAG/7zPnM9hz0zgIoP59Wn8oMDLyt9fPvwnONE9ZSgn9moy11v659/08uFj56fVzvwfGnLWUs2tWO2kt9cPb"
        b"Ts6HgYuLTL8/D8ZFqW22QUoZZvPsDnxMsKxeAN0fnOrOimaChbcPMBTnD28pbPU5n7qu78zva9GebXxjtJSrkVHmfwMv9Fz5"
        b"c+1+n3oF2EgAwQAxdO7je6Frxe8PmPMAPs5J6aaorY3hT77tp0HSVb/86RPtTLM6qa2U9uzmOH1sJj3l/6H+ZC4Vc8xThJ92"
        b"ntkaflww9DKo/X1QKRWFadZZZv3ApOucLnrnY0IRQMR5FbrupdZ4+QuSGM6sCe7n11kGWU2GyR/YIx1ZALuXlqH/Rpc+/5Lc"
        b"g5Za62k2YjRzlFnUV2xwz2/4YDCzBXzlSHbrC7qtO4aIjh601lo+fO6frIPHXWB2H1aTnouH/Rt4yZk7Dc+MXUFRT+d5Ph/a"
        b"080flISX8DZ+TfOShtV+GKAG+kkNB03rB3PQ0M4fU8/Ym3791A5Mw0qilc++A1pIUpQvraU9V7+tmeyHJGHSMZef3rj+L1UN"
        b"y+FXO3+eHv7X9Hn+PM92fpDQoqZSMX9IIXQxFATfjFZBwv20GduUvp5GpU6nNn2dz1Y/IAXsShyoXyZLPwokXX2Q7+TQgOFO"
        b"2kOXFmgf5Dk9nfkCIJHYNNMHJKGLuSD4Nn5FDHdl8435b8Qs53VuGyYf24sPmF5LWhfMXrgx3wJU6aFOmUuPI83Dw1mbrwVD"
        b"/u/he3/lp4GLVfV9n7kgV/zqTst+x/e/HmT38LA2DSsZ/Bc/mh49CPg7eVAmIWMI+jFu55VxTJ+lmeWMaAJvRxagpPM/Dtid"
        b"gN/Hr5Cv2IsXMognTrOcz1oDe1wmd4YiffnOnw6nIOsV/z6HVvJVV/xbRWr0w5PW81Mloe2aZvpGD/1sOEtXVOjvJypY+Krg"
        b"detLMj7opwepD1Niug9Gwjl2E//wu/hVc38Qr+tQE+XnH+R51iyFzKS2b2Q+ffvenwlPIdfr/QeqAQLXvaRdfzbIq6nP2s1a"
        b"Q5EWO3rumvAdg/ozwEpTEPwmbHgLoD675vwCRRa6NMvPvdba7vZ97j8Uj+ZoAv/wexx6GAhg1Jm179ZzZ4pWTVY/IEKc9rC+"
        b"MU80v3z3T4UnXb20P0YQ2LEeNaYrJfvCk+ZBdw9S7wU007iu+TiBvdUWV/t8iOCbZ1bYly3F8RzcMu5KOGttPuujIeHcN6Z5"
        b"+DA8miVz6L+OU/9W1dTfqvKEmjlqLgZMa+3qzIO2s3yQn2uLhWlsJz8KgqcQmAhIoZVn2Bocr+/6pHz/13PAAafT9GHzN/P1"
        b"s87/QgajHgwelR9FCI22iHSfOfTZrWY4ECw8em6azgI70C+v0lP0Q5r0Qyd1zf4y7mYopvXng5MG17p/gYp56ZTuz9aqLchm"
        b"GlYvTV6z93l13s3y4b8eHkxbr5E1jZk/CoJZG2SbzjUGqgg+y2HJMh0/4MXCo85ks/lp8fMmO62dOM97H5TrG+OK6fnpoEIx"
        b"EqBMYU0DTM4QNobDqPfnXZGenZucMdnNPvaT95HMg/x8fpDzbgjX5vxRKHjW7MYAKfAgOBXs9+x2rwe31mpn06SgjXHhZgev"
        b"+9UM5N2DfhBaP9RyDC6X+yBKxkqDSw00cP7npvnKocVhE7tu1/d24Ii9axrrt+Dm4DQ9Dj5MN59n+DLyoVCww0FH295PhrlY"
        b"we5cXJS1aUYun1Rb8K+mO9pevupHaEnTNHajWxim+bYt0kOPzrPW56Br7cwwH3+Q3GHWfKXX2lHQIbiYTgeCZ5RT9mOdX0rU"
        b"vg4UPQUX/WNrXSRCMNF/ltqxpe9wzAeJJlINlSCC7EbDNx0Qm+/mvHFHxa+L3hXemz0RxbwRhTWZzZvPUlun9Wcc6jq4oh8E"
        b"wV47Tmj3lYKQwYHYgS4HnBsbDw/AeXJPjUMShzYiYOmzUtqbhwc9W6kf2h3B6YMgaIsfwxRktEzTSQ+iVqxM08d8GPvoKYO2"
        b"5kbAcCMic3FepwepkXjieMIg0P8owYSTlg0ylCj7oKb5Onioy38VEpxNJ2mXwm725Afjmi5U/Pyg+s3n8UHrz/9CzPvEDvja"
        b"5A+S3J6lHfAdjgwwWk1zHjy9MBTnbvA3/IznzI28R7A++Yqh64m2xWStHzqtNfIy6I+qedafD7mmFsBQwGI9N+f/9AQVsWuZ"
        b"fvA0WHYwoUiJNts0CwG9jfygPYXH5bOWD51mX2Y2a0Mfprk5DzUdU/3Qrm9MuFJEwFAxtJOPsl+bBslhG4j83DRLoR9rms2Q"
        b"c5A/1HsThx3zkbT52TCF4lHtobpZmy74Xz1Idq71Juf6fgmuySE4Z7T3wTVOMwGJbt4vwcMO6vNn8Olk5+67JZwfDwEI2sqi"
        b"8FHOrrE5T8EuOwnnNQzkSTrrZJTD4+KWpVkG2IiNKGrjvJ/nB63/lYFljDHYy+vP+WkQdGZpg43ogWBrgguPi4NDWt3JXns9"
        b"DdsgtzA89pf/cLfsH1nLbORtOztiV02CgroLMngKH4ZFmYLVCLIh7Jxz5L33NwvmxDFu8cMwDI9L/8uX/zCPvd8WHzIx3JSR"
        b"lihbrbUBn5ogk9EUjxzpT4YQMrMi2wj8a4fs5LZJPUg3LRNjOA+3X/77y/h//vtLP/lNe79IvbAW9SH10d58sPJBWisftMtR"
        b"jGqO/oMQ8WGaWPZY3vCDGn5dhm0Y9G3zeR4GF0LQYRuG5XG5XNwy3OJG03BbfgWG3olOuugnNM7MVmv5rzykNikjr9lY8/TT"
        b"6RjyVJxQiBt4dF2C+j9935v/2/8C9OJjcI9L8P76eHmyrh8kkQ+BlqJETWj1In2wWj/MVj6cu9ug2laMwWd9jTLMVvxcjeNC"
        b"CRw4bje56eywtP0v//eXL5d+8DftaRtu8ga3OizTcNs8QohAObKjZrZVLtoHox/k569noYarS23brpKsHWT0RHrufiYdrWbt"
        b"yblAqE3bWr9t26O69Isu7vQBeIHiBgp6WHrys/NmmAJTUE9d6JP2VrWtshRXpZKZQySKwfw8Ku4UZC3TGNesyoBqq3F2qAED"
        b"G4RnVDcfwq/5tm1EvfYmhMEHONqfjT+3w60TbZuyn5RohVDjmuVGEeXfnwMuFAoW39qswSGCpW0bwo31SMEN6BU0N6Jfh8Ev"
        b"kMWhJ2+m8J9+OGv5YBy160237doqTcypok3jRRkdaTh/ef3RPwacrsH72SKSNXZaV2W9j9vGQe2rRyHkEHwGAdfJA8HBa2W7"
        b"Lv8qlaUMyhmKQrTtmtTqcp6XWyT5k9jUDc3KDotZ2ejNQyfaxCmJgs7+OOiHECL45UY+tJG8m0IgCo86ej+ohYxoW5Wvk2pF"
        b"K9ockdsgipHiz8HQPbBHZiGFMzCVzFvFl97oJRkrlxL5h4Hytm1t8JFgKIn8lSj6rOTAeEmySkDV0OBMhyRqpHikPn4o2IER"
        b"RK7XTPasm0matk19jYVy9pVsh6IBBSe/bN6uOGKZwkB0g9/trfEOVtBQhPg52mxSSYmkkgkxxp/h3NgA1VnCdWmEmXIOXbuK"
        b"4MFZhGh3F74DSR+GW/ZBSbzmoEVpwHE3oYdTCw6laRQq+ymplkGsImWi8BMMoh1KOQwYaiOUvS2rgaUuaaVHx98P4hUWDXrL"
        b"t+R8JPI2BA2U6bYN5vYV2Ai9OZUsBSXAr/hq23Z0RO7Hq1I7FRYFgkP/NS00q9SubZrgspDXEiRDouJZ3fwabnB3+Elyerlt"
        b"FLQftnzrVNuuwpAUoqMgWJNWCrZtmugnMGkX2NE+l/QvGMmpte1aoZh0EWhuIcBl2ykY/bJJVV4nb+RyI3q8+TAECYzAoUGJ"
        b"QF2CIawUXFuhhKbph+dqRG6sCTW2NUAwp7Y1RihzLbbCB/cYHuG57HSkvD2O+sroRivdRrTEbV78wgRsJbmLrT5p2z4x/UTb"
        b"CnbgXp/A3cFFd55Y0TTaPqm8ZdEKZ0QrbDF6wcWr90u/zAt8Zzw1e5cLg243JzMSbVvsA/VARBmKXZKw9BWx+hBCBZp+uDF0"
        b"ckaBzDZNDnYFBZUQDrRA0YFQwvUyL4P0fuoDzIF3jjh9yOgvQ0BaEccFJda2Ffk6jI7gczNnMnpP/L+yJH+4U2ofkKqGIVwm"
        b"16aFAog3sTCl5Ta4X+PjMnhPw7xMgwk+2lO4OS5MUPROP2ryLpMlsgn4KUnzaZC7BoXCgorBQwh9/eFlwxSiMbo5z00zZ5Hc"
        b"dUhra4Yntl9JWC8n6f1tctNt896bpVcihtS7G1sPpxdP2xofJ69h49nKmzWyBIJHix2EvVepHbMP4+U0nk7jKaUxJYXHOOKZ"
        b"05c7ce8c81O19mFNjmTbtp024La2TRwA6sclQMXcwvzo2tR7p4RqHeIJOGr+0Q2WCE4M69CYMnWiFeDPFX8ntW4askUqI8p+"
        b"nqYphBCGMGh8BfyRkHN21qzp/bE0MqwzlbS1wRmYtW21VW3XdmoCJw7wrD0Nbgnw05Qjk1S3GbPdZmkRKLhVI34ASmKgoGJQ"
        b"h3ZpRXKSrhRp6FXSZCPRla7g8aqm6xdYPur8/jmOTLMJyIPa4FIXo8tKhSA60AO+9oZogMKSb8RWMQUJFRSl6nJwk9/M5Nx1"
        b"g3kBV0ZyXXQImopuESLQJmfjNEk3Tj7DPQ9hYsgh7/TUOkaOPd597GKVepxRRrN5+NrJOEt7yduIU/vf1Rgg7eCBnZfx1m2I"
        b"+ZSMrXFD9oMdvBl8LF6McERdjjDyRXWmXm7RKaXG5CI5Q1qNSo0nNY6XUY3qokaIZMIbjHETkHzvlKORcx+sa7KNNgXKgcwa"
        b"jcru5HbvjDjZhELZJp03SLsEbx4HNwR389kQBZZAoeCPDZJZk3/v4ybXMUGnKhPJxfg7pVGR1GoDXeV7Y+gah3D3POjWkW41"
        b"TTE7P5wQ+B5xPCLcXvolSAiYcn52w2O4XX1sNVEvRNu1rZBbWOM0Qr+AfoZoUjWmSMnEKFG5+j04pRwpvL+5LA6bD0KTSeFK"
        b"t3hbVf712cWm7daeBn/rN8enbmlYI1xUvxiiIbFFEF2kfIZCXaFFlYlXOA57SDF2MdIf9quPlmh+f6d1neJkphgCTeLJZopn"
        b"lQYfn4N6H8Y0SOWig5ETPdE6cBCFb6aoGATxztGZdcwqTGTHqLJr2yY1Rwp/hGAzBtJ32O5lZWNOc6RP5BqIomrTsOsYDp3g"
        b"vym1TUMGzwmNCB5PWyINlwVithCZjHieOVRueWTy7UFhGkMc/lhJniNX0d8Z1tC4tbGTjlNypCFoyGg/8yjcy5T9GpDzbEWg"
        b"kGBBEor6eKZd2zVQ7ALQhXOtryx/FTn+ps4kj97174IKlN/bGkLXaO5DXs+2i2SUgE3bIlwZ5Olp68GG23CaWGMi+FHZ+8VE"
        b"BLgIikRvJoqt5NdXFSioVLBLFcvUrvFPqMhLvkt6Iy2+zhzNSKpAUb4I5NnXVNbbyyyFWFfRRrKtp18Ce2kreHKBNe9iVmJl"
        b"r08U28FeXzUcK8/7/gF8mSm8v5ZpmnWOzBmCE9NIG4F0L0RQqCm2ZxfZU1Vhk6dh6ijGFl4aeNLITbYRMir6GHt8P8LBKoUy"
        b"/hGCpzGF6z0o2DRtvmHpjSE94lyKCO5EXFPbJietdGT4tB1tZm0DcTa7fWqV2cxGoSM4amkgB/7cI8Kdgq0mM7bGmHO/Ip44"
        b"Jry/XC6XUxJiNRZln3slN0w2TeM4MS16SB9CXE7ODMhFtapdNltIJET0QXWRti6BQdtxiuYT6Q6xUnIUEox9RaxSkBE3WUaA"
        b"lMGZVvSGwTk3T2GQEg4pcb/cveAyXd3IvsqLdPZWzlVZl6FFmEczRfieE9CFYafcEYWerBDdFhExcT4mWU7NlOhQDdGSJyCI"
        b"vxuD6QY488XT5h+ISNs7EZBBhKuFCAZGDp+HDClXi5Axa80US4wOZauJyxGI+hyZDnUkckpN15lVKTi9D8ycNbf2QG7Jzjo3"
        b"oXaIaGy1jB+HEjFGPTkj/tiU/A1QmoVMSM4VFgqWjKCYiNw0sRCChIOEmz2W9JLQcTxH0j250USN8LCYvuxA8KcaPQ1kTyeE"
        b"E0kIO0XQzHaD1jqEKTuzrqLPx/aW+8AYWImKW9Uw0DFQiOBJiiJMZ2LytMku0yc+Fsj3Wx77SLIjh78Abw0EFKvsEzIgRdMg"
        b"5H3+pLGbQLisoMDSeGLGvF4l+k7vB3x6rUBtpViIzc/QqsJR/JQVhTYGILWyb80uz7oC+x4IxlbmlXShOGuVgDfDjDCO8lv9"
        b"wV0135r1SPq+FGwcHFGBk92NYA+ND6US2/NVjxNyLiCpI1oY91YIKYV4ipE6PYUrExCCqgwZqNPdXxOv3cxRTBTp5aYkeXcE"
        b"LeoKqd0ZdKNYtP0aKY+OwujAgdAYA0HfMLEsUlGtjoRKmUyCrYpok4QHxLEFjkt9/E1AKDJFWp7VZqRwZwS7SEhRy51+VQSF"
        b"MKG9wANDZQUEPEdCBpXToQGUguZdlsiGkumKmi/7o9WhUTYSuvq/gRGs8cy4kvRd3JhnKEKoUPMrgYQv0UKrFPhUtkKzoUBw"
        b"ZPdwNiKGQI1sMjGeOe+7IqLnBBv72UWlwjV/4wPjM1tGCneIBr8BRzoJCNjuh+YSDoAkE8WeebQVSrP5gK5U9gqqJfOJMr+b"
        b"VSiOQCgMg1F8NjWRfCPWE5po3gOkVzrnHrBGMiIhnK2h4MBEYCIGIqNYTUIN5bG6YYF6TtVo6oYr54BFu6bsM9IzBZA1bWPM"
        b"n357/icTnytP8u4yCGctqJYNYaEgCkdFaYyIjtI4kVHgxz7BfEM5FldgdNrEyGWmtRUmxhbJGtE+oYzGORv5JN8ookEMp8qY"
        b"8U6hxEuwEbphz1hs0btUCw0p0Kc8CnsNSoUSdSCQgGUplOoXdrOhMddYikyltsT0dzSk8Bs9ykxzNCnI+wSD38BTJM06pLra"
        b"fihRq2BvDWZexlUgpVROHzq0sKVQmo0gjEggbuhi9ixCmSbKl3wMYrwAsEPNt/0AJcNCv5wghDuXso6A/znRJ80Ji4xKZynD"
        b"ixUcyuoG1aUza8yUoYI4G4WLwwwOP2Z8E8FmPex7/AFl0hQIddobBxM1nme12I7o9e2USHLIpJk2K9DlRBRedyTR5bQqu3Fi"
        b"Z7eATGkIpXobwTFTVa/y+htL+e4gZEQrwWEJiYaOtaRIjuhTp1q1TNMud6ivWFan0LJsL+Cy0DIyfddKw3ZV7qqVKtNfv4Hz"
        b"bh5+BAVbGcWEWvVuJ8g7zdZeCJct24AuXl2hWiv0xswKgdMlkBD6Cl3DyhNHcVJKBMpjkm+XJwRSjvhBfuOZ3gc4npPSoten"
        b"kNDPIA3TaCzcWEUQeBk4rwVVE1FagoIpAcVBQby4xmiYnV9/HgBqhnkU1vX1i+8NNg5CnaW9EXKijOKt1zSsHMSWMAHF4KJX"
        b"RAk/gDX6DKBAc/FfEedWPYo2UkuyPQ3fq9Of45VJJ++P4JcJ1FLODZV+eJhx8HoPe6BOrwj0oDxEQKaMnTE2dFyisOMzbz7V"
        b"fMxEQRn6Xua31cQDiH+iPvN3QWiyCHdWtMOwKkXt+jROJHuO36ERA+L6EqrDKFZXNV+DQBw8Q8GUHq7yKJ5pPoXvZgR3PRpp"
        b"fpOH3xE6aHN2PPytJp0Q9aoxk0Qll40D3JRDBPlJtvh+VqukCS7OEzMwF9IYUUOfup6+z4Bo1ysUvLcWNVGydEHXH1Gvzyqp"
        b"vElEBqCILGYO0ui5kZkpiEgr+AF+NdvN4qbV40hCVb7hihZAcfHCFLw3i7oSxQn424V+jGObFMwclwKRmq9KNIVSXWIzOUTU"
        b"FvkKlECqUJANTKBgr1P4rhVYNXuhkdy9EbTXUAqaYygCyDyKdl5wJhrZEM3HtahOJTlFw3KWAiGeKm1ATMBDCsVTvE6ZxPm7"
        b"0QLi3g6ezN0RRHmwqMqFs9s1eYj2EeWKV4au0Kdy4mscdhyQuCZyiAH3XlGm4RNojTG1ySpkLd6uwY8TobE7Pse+94Iz2I8D"
        b"AlsdGTYUnFZKkgu4wkTJZT+0F0LHFEWZQowZPRUlU18DJaGsgW2kqRNCjCZe38y6XBzXJOL9R4DVwP4WLv6zHSxZdnXJJe/N"
        b"ioj1ShmWYKFDs6gey0wIo8dPCxFCi37YWFzy0URa3upuRoX/hyDYQN+BhKsJ3N1UH95FbR0tqn365SxLsATlyF0JxUpskMzK"
        b"sRxICSWMhM/TxfipFLfbU3ibhGdWo/L+Sqb5qq8zj7CEx0ME4ZBOjq4x5pMQopMRMa5AC2axFyygcc8SHsbBDl4qhB8+S06D"
        b"C+56fotIQHAEBe8tg7CEUJYqSx71rEEhxrGsjlFmOC7s7XAmkOtLzKzgrhr6M3KitTr6gB9SiL2Wxa4oTfNbLNpGIB7J3p2C"
        b"zThdJey8rlqmMqkPF2ElkTRKBZj3lfVKV0LFLnJtH+44D4SsFmOG0UEoxRoDMlPFQdrejphWuYUEBO9PwUZpny9Ir3B9Yk/O"
        b"RG+SEna7RoscPtvBceJaZ2rXYZPntV3Xte3RV8f1vxhYJuF/W6X5SLXCVX39gYBW08AI3p+C7K4FZOjlIYFFkcIWriHGdY36"
        b"CR65Qj1U8ewO16WlRIWaLwrppR9LdU2FKNSAhGLq5RvJbQYhN62aGH8EBZGW2WSbVPAoLB+q1JuEDmXt8wkzFsjC5LiCKIxc"
        b"RPhYUNVh6SF8xVQomdWoo1HCRYry7W3Cabhq0UT6IYNqXzKhB1RlBBSlF4izT+yloqXm8sTJXpFy7FQg6bp1XXE7VBmjdEII"
        b"paoL/oS6jVRwVM2qiYKM32XRQsG3NNB7A4I3sKM5zHz9BkdznGix1s5CqaRsNFC6xZtJoxJWU8xt7TIsgDo2HFWnN+0uyMe9"
        b"/jxAGooMvpmUem9w14ELy3VGqSpSjEqAhDra6GNAI3m/2hVZhgMZIYSTyAAU54Zj4bRw6xC5aREjusDe1KKgYGpeltLuBx3C"
        b"PdQ1rT7y21WdGnTPx9UNUCXoCMlui2mXNkBSbUaDV9EvDKWGeHXIWMGevIlDKlr0RyB4wQzgU6u6bRp27EBCFAsnRPaTSqm1"
        b"eQo6SiPJdQZo8SQBU1HZeB3WKoQFEA0v4Iq2/W2Zl6HlwtIPQXCNPPrQBp/3MZ4qgmigVJhh5XkPJkiGWYgyOFEHzhibVntZ"
        b"CqfHU9yFWlzyN/MWLUe8kX7AMGyJ6dNAOpW8zG4nQELDE4KVLAJ5jQgDQaRL2aVAQu09pxIUl2Ax0JJQJ0ZR/q3W+i5u0+WH"
        b"UPALj9lx/+6lP7pJdiIOiAUrINu5RZfWzqHBOaBlr1IM+pWGvT7B3YiIwlIXYtT01pwW0v1A8P4URGu6QMs1uny44+lQMxv5"
        b"GyKJXbqEMs66YRvcauF5lsiiVCOSkRTntuZ3kKeyYzdtRBnmPv/G2sFZb5ofMWUIBJWQ3Genpl19HjTsJp8ZOQR7LsjoPXm/"
        b"2TF84u7YQ3eyNpWuODRwd3pM1g8moUa830LgGSzhVhU/goIjmqad5/re3vh7eGubt85LlYRa3TRgrAkBFUxGTgt94ro9UqKc"
        b"U1NGb/BykhJjJm0oTogYuSP6tSa9OM7J/AgKNm6LvUTAB2DP+VnLkM9ChrV3QwR2e7jBheBkMRnxotNeKOVgSQfX9XELvevQ"
        b"hYcJN479voFTptj/GAo2T5Ikpj247jz4vR1hw5zYbTC9m7aNSfesXBl1CR+AUy9cVSpsrEyQ3CtJZuQxipLo+I0xxLyEaJo/"
        b"07b+9wGU4Pz7yh1p7GeTp9swOZeHDbNMJan/grJoDJaY34EKfm5mht/dGqfRolUpq5RhlL8lVdJXVOfj7UcgeHL0SQvWFyLd"
        b"gNymw6NbpgGDoIUjK1bfoLgNJ1wbpKGYggUlJAunkgoHdskEIrlEGnBDqgPWGFGYiW8YkDvAZSYaCj8p64cwL0uA0JX1Ii8M"
        b"x1G+2AX0whiqrjQ3VSPIQz+jECq1ZtF0pdCd3Lddhsg5cfHlxyDYjA48xePhrcsBI7zfoxo2rB1PkcFY3id4acCw8CncHa2U"
        b"WrGYhEhnI5JAU9FLMXRFsUb5DV3vBzhPTDC1y0a/+o32Qszx3wv35iAkbV6mcYYG2V1QsGirY1yfHKY8h+w6gVi4TU/ftIZe"
        b"EGL/QAqio4uivTjMJ+/YvEFB/qFWaAqTWjXC/0brPjdwIfFBdHZEcrIrPHRulq3tisfHpYGb1GL8TsbmDiD0vvPgJQYHL37j"
        b"oL7Ad1DphPbuXIcKkTq9ZhMnKxB9sGZl9SPEy7Yt1E1T08gfR0HMhiLnVA35S0xeoHigduBLiN4d7Az3K3DCe0imKzmaqnYK"
        b"CacXsT0K++hBeNE6elf4Mj6ZseL3DeHKWHidDq8D4hUwT+i3zWAdF3TpgAIUFCiKE+DLPdZg2gq0FR3WHiIIuyh/CIt+PbsQ"
        b"pOUR0G+Qw0pYPYTHPC+LW9wyhzBgxxpWld3kEMLibMthezrLSLJVmL6O62V3wcv/BjkpZESeEVThyn2iMb5ZmHlPGE3Wka6Q"
        b"v+JoHshttwF4ASu+zWnALlKztn1vsF+gbfs5aC0f4VwrhY3qsXMxRmODabHsoTCnaO1geXayK6YPgJZ35EPv3nQ/miHSlXQ4"
        b"dqoUFvW34HrjJglGjJhiltyCQSSD7dSoUpt+Eb0LMCdxmGyPaTwGa+iKo0DaQkFl4rAmrvTvFERlCt8j6bfSGe8GKyyxzKYd"
        b"kYx5dlOiE2NfVhXibhPd+rSunbFuGrDIYdOuL9mJNAo7wdGkKHXJ57uxxcTZlWTuGUUc1sXNKlT6K4KwSeyDwsl/dU7vCBes"
        b"mtCmVYmHz4pSZBq2lxU9lsFiDwvGIuBgYpeISibDh4uhlgnFOLZ2wpjchghCmvErXDQT4nbFQbX/3qCKZA+He+fQ+1IQVXIs"
        b"ZmD/8xsTYFBZp2lVcG2eAXqRvWf2L7WtxQgxKnVepiClzMjSlKhJIDJEuYmtYLJExh3RrY2fijTes+n+gonxnjPSpqB2K/Gs"
        b"DxdDpDsMjR+olXivIMkRQrwiG7ErS4HIFgWKahlAb2GH6KNlLcsjBscs62naS073bLpH+0M5l9Jxz8BqFCMEoe5swAHc/snO"
        b"SJkxY1wMRsmYUXdlKfiF6rgwUgm7yMtGshGN02VqmFOitYftji3bCONLCJhqm2H98rNCLFpOuXRy7WMGh2XD2Y9mYg9NlWav"
        b"F9R+iaKL2/AVZpCj+poDdfSp/vRndiX8NYArgWo7z18fph0EjLwrDcy3lgamnYAv/qtydg501aXSdGB/4FdorgTYEQ73qPf8"
        b"Swqkqwd6v25KbJ5APRa77V6gh3XhPUWurtfWkJd0PPAorI1kxEa5NFO+uATlwUkaOG8btwgnF+stbc8bUr4MdyvRnwLJ6iLe"
        b"fOm2rxjeRn3lsYidJKXJdcdvR2GnIpK6te7y4hLsE3b8NWKbAI6VJKFkUG09Jnvkm6W1vw/IY5d+gfDcN8IoGp4hq5jU/uvS"
        b"qoVqSyFO1TkFRV5psVeWXj5qfIgIf0AtfJyJq9ncn1FOg+L5PmbwAsFAE48wh3ZhLP0wDjwCygJYKMK92+ipdCyZzwjsYoak"
        b"6lExLPPJdUq5HNKqM0IOJBntmFQ3BVPMhZvOd9KhXZlWXZEG/TbIMyvxGG45Q26iLwTE0BnvDOAHN6DvA0BJLXFhGr4Q1frY"
        b"tS+zAXZcLc4505suiXXt7oQe+7rso2ATDooolUejD6fpWlqZGArblUkt5JJ4PrA+zXxa6i5CrcP8zNTM2Cy4B7L8hZUl5cYA"
        b"McrBijuJH2cnsN+Bq+nPqzb5q1VSlqFrzMjVhHVZCYeSn6y+ZbkAhTr8a0rYxFpyh88kPBi1XKyUKSAH96lsCih3proLGGw0"
        b"wOeq4AN2GFdH28+q43aLcuollXsoGpEMNFNBcV+0eby603sfDTlwBafzNcOM74Bb3MI1B4p3W/HwZbpiphOfL/2j9DdshgWS"
        b"N1QRSnt9Ra7So56t0hs3/u441Qb7vcz7rHX3N5X37R17vHUGvZZnh3b177Zz/20Qug7utOtGyPk9IjuGBspRTbTWZaGFOwuv"
        b"FvxetMOWF3bLUL4Vq8DuD/5AVTj85vI3lKsejEgo9ZekxT0AOyU5ilHOx2XzOnuSuKmESULXBm4Wp739vCLbKhGjwJxrQRmU"
        b"4Ub0XdAK0seAD+iJl3Ztq9wRO2AY6jcVtfeCL5mnjjmG8bcFq7Tp18FdsSJAbHWOU7QVPZ7VOfSgq5stylnvsy6FHyta9YnD"
        b"jhRgCubnFnwuLd7JDU0DMxqKgdKHR09uIG4gGZQwpYu+mrTDSStuZYt9zCgEF7y4S5sP5INYIBmr3TPgK7CPlpSwZXdh4Ovf"
        b"rfTJa7iYZ9qbz4E8ELS44dAoDJYB4MR6jiLKmZUT53NE/xIMaOVRfg1H7ThUS/HMnuXpckWSvO79yyua+O6lY7gJnT+1J3KS"
        b"yG4+ro9YmKYcdRwjdguru+eTrxRU1utSty0Il5fwDZegELMw9M6YhcHxU4Lsl1MQA9Jvd9IxF8y9FTkT0btt2wxvjoGOQTso"
        b"v9Ln2uRT2K2MEgKTJxl5p1ylbF09fegSPqbEkeUd1U/A/2ra91agxxbj3a9P7X0AO1BqtyC6kTYfjKcBqxq7VoW6G6ab1GHh"
        b"j+0p+KYmDMMc5DvEk3/h0Hiv9O5ULz+VmwZwGHiykm6kVXcnBE38xBtjoNasdzc/uF/9cJp87JPS6GIGBbGBpOPlOEynom3Q"
        b"8subtfHug/1q9LRfgkK+XY1WlcPt3pw1vKwZbSgBTaWvT+1dAEZihECgfUnEaaCbvfpwWnzshZC8LbQV3VCZrchguR6Mg5B7"
        b"90/9x6qksOTOsIWah8JhKitHn+bLxcy8iytfHJn7IJjCxs29GRsrlNswiSnp1hru+ZRlOUzbSlhBrP7tDmoVVYoOnz0ersZ+"
        b"x3a36c/yyI9CP4eGEwPqRdJdCnfrAOoIG0HFyhX5tG7L5vPkY9fe0EuAjcR8VhL415ODjjhmH7H93ZSGjEK2in0hYGHMQzhr"
        b"90wrWqezRTMR0HNIdMd7OWpYeyva1gycgFBLGPzgyNvT4N1oSmsoxgR5YAvNE5WCu8nj4VxV2LC+WlBgdAsFqxDuvJ2U6hy6"
        b"3NAEhjgwRPmctnhnGMtSDTXvk7hu+dW76N0p++Viad8BIHndQ6XTTkBWNCpf5T5yttuDgiRgd0urzIqUlOjdpMsqPDmZryiW"
        b"Sn23oSzB2SahkH7gy3tao58mH8b+ZpTDMAfOS2leNlYfR5KF6YGue94sU3zrckAN5Pf4ipP3KaXeuADksLpUZ5vG6r3IGGte"
        b"5r3BFjcmMQvidDEsoZ0f2oQdTggWGMOhzI4Vu1bPm4dYeWK5JGeAyr73YEcMZSiVkJ3qLTcTlRSFDIsR6llt3m2dWnVjVFen"
        b"ybjScPNG3lAiOwXMQWJIVQVZ94jW9N+zqyLUtNUm54JjIRewgoJae+NcDtylX5DTIdtV7bQrcLeaBKrIsIKOWP3zGSrnjSnr"
        b"/vQAusFvzBE2oiqKg4KMMpbmYYXAbhKSSi2wcjmE4XmUCWmJMGXTYSHG6/O42+CnjbzHQC1Y0LTzlrA1NZ0kJA9IYE5wF8KK"
        b"5GEosPCOA3tWkmj94ib1CqgPI2nGyxmFGNVbDhkq+XdB8DJdOaDFeNiLja7HnGoZui7rNbGIeqfgoUo5gOcupWICEuZeOGHF"
        b"02h6wNZJdwbjj2P6rpjdrfcAjnaZyqwrNiuKRZjaklLDL8rWpa/Fvn1DQTgzkbPfbYu94pg9y7OzBtvhE5b2/4YjX0P8zhaW"
        b"vw1Vh7ZthJLcQ5kjmkU8XyWu54V/NZ4o+r+QDxRktw6MwB6JRV17xC1BXn/cd0HG+6QMK4e22FfIpNrNciGiKCPWnDTqIKwV"
        b"2UpAVipFe5YW/dRJkmiBef05fwSS7lRUwuoGbm3kvVPFCtQEClMwP2+eWnnumoPd4lLu8QKjH67gBCwcbf8KJe7WelAm5lFO"
        b"Lsumqktc8oCsOs9VGltsTCs5/BfO8x7+QAiNUnKT659nyxcQP93HSFywRqpigr3YRwxQTEGbhn2zCAbFd1NQpa+aeiY43y3j"
        b"FCj2f8mflN/dE/Q3AfeTZQ9UTaX8Wbsmji0iOhaRK5V7xLx7tF7M4U5BkSSXUf5i+fluS1NduVtnHV6skXZxSMpPPKdbUOKF"
        b"N1WDVr+aDyv5edSF//o+rXu5MV8WdBdAve+LDarA8dk/YT4F6ycKzpiI4Jms8mAKFknFtUB8TsNfJIO8V8oXQhOcQe9jGWkt"
        b"aqauEeG8ZeDNVMyw8Fr3gAIELhSs/je29/5lTR/jnRxtjCpw5DItsaxi3kVq50reDVTlEQOaJeBgnBjVooHwGOVf1/Twpl4/"
        b"9z6gLG6wintZxfi0l8EYB+4lHBefL8ddW1S4SsyVI7or3s/zxUC08ZcXgL+19/fdQHXWcUhDAXPG5barOHvcXtZqGhy2+QAh"
        b"gUZzBEA5O2NakYQS+y15RMLg6tuz1X8MWFP2+rn3hFNKT2fMwLHnnxHD6TKUW+4dEOVkDW/PKb/XoHWYsjWmRxaq79FP+XpH"
        b"+J+FiFsEvX7y3UEENDK/jOE43EGyCxxc7idQNlaUu5SVbsR6TEkg5b/Gon9DeP8nkM5uCloOUg4D3znA2XKrC1uSREUb2X5t"
        b"O7Qy58LX9VoQRnbu1+PyTnDBXAoMXkqnywuP5DS2xrllcXZ91gWXMbXrGWkJlxfnzPndb6v3o+Hym6Hpf+Af+Af+f4T/BwVo"
        b"csBM5sXQAAAAAElFTkSuQmCC"
    ),
}


async def serve_client(reader, writer):
    try:
        try:
            method, path, _, payload = await asyncio.wait_for_ms(read_request(reader), 2000)
            if method == b"GET" and path in ILLUSTRATIONS:
                status, content_type = "200 OK", "image/png"
                body = binascii.a2b_base64(ILLUSTRATIONS[path])
            else:
                status, content_type, body = await route(method, path, payload)
        except (ValueError, EOFError):
            status, content_type, body = json_response("400 Bad Request", {"error": "invalid_request"})
        header = (
            "HTTP/1.1 {}\r\nContent-Type: {}\r\nContent-Length: {}\r\n"
            "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
        ).format(status, content_type, len(body))
        writer.write(header.encode("ascii"))
        writer.write(body)
        await asyncio.wait_for_ms(writer.drain(), 2000)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        writer.close()
        await writer.wait_closed()


async def serve_wifi():
    global wlan
    while True:
        stage = "Wi-Fi setup"
        try:
            if wlan is None:
                gc.collect()
                wlan = network.WLAN(network.WLAN.IF_STA)
            if not wlan.active():
                wlan.active(True)
            if not wlan.isconnected():
                stage = "Wi-Fi connect"
                wlan.connect(WIFI_SSID, WIFI_PASSWORD)
                for _ in range(30):
                    if wlan.isconnected() or wlan.status() < 0:
                        break
                    await asyncio.sleep_ms(500)
                if not wlan.isconnected():
                    status = wlan.status()
                    print("Wi-Fi not connected. WLAN status:", status)
                    if status in (1, 2):  # RP2: joining or waiting for an IP.
                        stage = "Wi-Fi disconnect after timeout"
                        wlan.disconnect()
            if wlan.isconnected():
                stage = "HTTP listen"
                gc.collect()
                server = await asyncio.start_server(serve_client, "0.0.0.0", HTTP_PORT)
                try:
                    stage = "HTTP active"
                    print("http://{}:{}/".format(wlan.ifconfig()[0], HTTP_PORT))
                    network_ready.set()
                    while wlan.isconnected():
                        await asyncio.sleep_ms(1000)
                finally:
                    network_ready.clear()
                    stage = "HTTP close"
                    server.close()
                    await server.wait_closed()
        except OSError as error:
            gc.collect()
            print(stage + ":", error, "free heap:", gc.mem_free())
        await asyncio.sleep_ms(3000)


async def main():
    asyncio.create_task(show_status_leds())
    if RADAR_HOST:
        asyncio.create_task(poll_radar())
    else:
        print("Set RADAR_HOST to the ESP32 IPv4 address.")
    if WIFI_SSID:
        asyncio.create_task(serve_wifi())
    else:
        print("Wi-Fi skipped. Set WIFI_SSID in main.py to enable it.")
    await watch_pedal()


if __name__ == "__main__":
    asyncio.run(main())
