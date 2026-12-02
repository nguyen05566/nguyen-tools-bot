#!/usr/bin/env python3
"""nguyen_tools_055_bot — GitHub Actions batch mode.

One run = fetch pending updates, answer them, save state.
State (offset + users) is committed back to the repo.
"""
import json
import os
import time
import urllib.parse

import requests

TOKEN = os.environ['BOT_TOKEN']
API = f'https://api.telegram.org/bot{TOKEN}'
STATE_FILE = 'state.json'
FREE_LIMIT = 15
PREMIUM_PRICE_STARS = 50
MONTH_SECONDS = 30 * 86400

LANG_MAP = {'vi': 'vi', 'en': 'en', 'zh': 'zh-CN', 'zh-CN': 'zh-CN', 'ja': 'ja', 'ko': 'ko',
            'fr': 'fr', 'de': 'de', 'ru': 'ru', 'th': 'th', 'es': 'es'}


def load_state():
    if os.path.exists(STATE_FILE):
        return json.load(open(STATE_FILE))
    return {'offset': 0, 'users': {}}


def save_state(st):
    json.dump(st, open(STATE_FILE, 'w'), ensure_ascii=False, indent=1)


def api(method, **payload):
    r = requests.post(f'{API}/{method}', json=payload, timeout=25)
    return r.json()


def get_updates(offset):
    r = requests.get(f'{API}/getUpdates', params={'offset': offset, 'timeout': 0}, timeout=25)
    return r.json().get('result', [])


def user_rec(st, uid):
    return st['users'].setdefault(str(uid), {'premium_until': 0, 'used': {}, 'paid_total': 0})


def is_premium(rec):
    return rec.get('premium_until', 0) > time.time()


def check_quota(rec):
    today = time.strftime('%Y-%m-%d')
    used = rec.setdefault('used', {})
    if used.get('day') != today:
        used['day'], used['count'] = today, 0
    used['count'] += 1
    return is_premium(rec) or used['count'] <= FREE_LIMIT


def quota_note(rec):
    if is_premium(rec):
        return 'PREMIUM ✅'
    left = max(0, FREE_LIMIT - rec['used']['count'])
    return f'còn {left}/{FREE_LIMIT} lượt hôm nay (/premium để mở gói)'


# ---------- tools ----------

def tool_translate(text, dest='vi'):
    dest = LANG_MAP.get(dest.lower(), dest.lower())
    try:
        r = requests.get('https://translate.googleapis.com/translate_a/single',
                         params={'client': 'gtx', 'sl': 'auto', 'tl': dest, 'dt': 't',
                                 'q': text[:3000]},
                         headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
        r.raise_for_status()
        return ''.join(p[0] for p in r.json()[0] if p and p[0])
    except Exception:
        pass
    r = requests.get('https://api.mymemory.translated.net/get',
                     params={'q': text[:450], 'langpair': f'autodetect|{dest}'},
                     headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
    r.raise_for_status()
    return r.json()['responseData']['translatedText']


def tool_price(symbol):
    r = requests.get('https://api.coingecko.com/api/v3/simple/price',
                     params={'ids': symbol, 'vs_currencies': 'usd',
                             'include_24hr_change': 'true'},
                     headers={'User-Agent': 'Mozilla/5.0'}, timeout=15)
    r.raise_for_status()
    data = r.json()
    if symbol not in data:
        return f'Không tìm thấy coin "{symbol}". Ví dụ id: the-open-network, bitcoin, ethereum'
    d = data[symbol]
    chg = d.get('usd_24h_change')
    arrow = '📈' if (chg or 0) >= 0 else '📉'
    return f"{symbol}: ${d.get('usd')} {arrow} {chg:.2f}%/24h" if chg is not None else f"{symbol}: ${d.get('usd')}"


# ---------- command handlers ----------

def send(chat_id, text):
    api('sendMessage', chat_id=chat_id, text=text)


def handle_message(msg, st):
    chat_id = msg['chat']['id']
    uid = msg['from']['id']
    rec = user_rec(st, uid)
    text = (msg.get('text') or '').strip()

    if text.startswith('/start'):
        prem = 'PREMIUM ✅ (không giới hạn)' if is_premium(rec) else f'FREE — {FREE_LIMIT} lượt/ngày'
        send(chat_id,
             '🛠 **Nguyen Tools Bot**\n\n'
             f'Tài khoản của bạn: {prem}\n\n'
             'Lệnh:\n'
             '• `/translate <ngôn ngữ> <văn bản>` — dịch (vd: `/translate en Xin chào`)\n'
             '• `/price <coin-id>` — giá coin (vd: `/price the-open-network`)\n'
             '• `/premium` — mở gói PREMIUM (trả bằng ⭐ Telegram Stars)\n'
             '• `/status` — kiểm tra hạn mức')
    elif text.startswith('/status'):
        import datetime
        if is_premium(rec):
            exp = datetime.datetime.fromtimestamp(rec['premium_until']).strftime('%d/%m/%Y')
            send(chat_id, f'PREMIUM ✅ — hết hạn {exp}\nĐã chi tiêu: {rec["paid_total"]} ⭐')
        else:
            used = rec.get('used', {})
            n = used.get('count', 0) if used.get('day') == time.strftime('%Y-%m-%d') else 0
            send(chat_id, f'FREE — đã dùng {n}/{FREE_LIMIT} lượt hôm nay.\n/premium để mở gói.')
    elif text.startswith('/premium'):
        api('sendInvoice', chat_id=chat_id,
            title='PREMIUM 1 tháng',
            description='Dịch + giá coin không giới hạn, hỗ trợ ưu tiên.',
            payload='premium_1m', currency='XTR',
            prices=[{'label': 'PREMIUM 1 tháng', 'amount': PREMIUM_PRICE_STARS}])
    elif text.startswith('/translate'):
        if not check_quota(rec):
            send(chat_id, '⛔ Hết lượt miễn phí hôm nay. /premium để mở gói.')
            return
        args = text.split(maxsplit=2)
        if len(args) < 2:
            send(chat_id, 'Cú pháp: /translate <ngôn ngữ> <văn bản>\nVd: /translate en Xin chào')
            return
        dest = args[1] if len(args) > 2 else 'vi'
        body = args[2] if len(args) > 2 else args[1]
        try:
            out = tool_translate(body, dest)
        except Exception as e:
            send(chat_id, f'Lỗi dịch: {e}')
            return
        send(chat_id, f'🌐 {out}\n\n_({quota_note(rec)})_')
    elif text.startswith('/price'):
        if not check_quota(rec):
            send(chat_id, '⛔ Hết lượt miễn phí hôm nay. /premium để mở gói.')
            return
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            send(chat_id, 'Cú pháp: /price <coin-id>\nVd: /price the-open-network')
            return
        try:
            send(chat_id, tool_price(parts[1].strip().lower()))
        except Exception as e:
            send(chat_id, f'Lỗi: {e}')


def handle_update(upd, st):
    if 'pre_checkout_query' in upd:
        q = upd['pre_checkout_query']
        api('answerPreCheckoutQuery', pre_checkout_query_id=q['id'], ok=True)
        return
    msg = upd.get('message')
    if not msg:
        return
    if 'successful_payment' in msg:
        rec = user_rec(st, msg['from']['id'])
        rec['premium_until'] = max(rec.get('premium_until', 0), time.time()) + MONTH_SECONDS
        rec['paid_total'] = rec.get('paid_total', 0) + PREMIUM_PRICE_STARS
        send(msg['chat']['id'],
             f'✅ Đã nhận {PREMIUM_PRICE_STARS} ⭐ — PREMIUM kích hoạt 30 ngày. Cảm ơn bạn!')
        return
    if msg.get('text'):
        handle_message(msg, st)


def main():
    st = load_state()
    updates = get_updates(st.get('offset', 0))
    changed = False
    for upd in sorted(updates, key=lambda u: u['update_id']):
        try:
            handle_update(upd, st)
        except Exception as e:
            print(f'ERR update {upd.get("update_id")}: {type(e).__name__} {e}')
        st['offset'] = max(st.get('offset', 0), upd['update_id'] + 1)
        changed = True
    save_state(st)
    print(f'processed={len(updates)} offset={st.get("offset")}')


if __name__ == '__main__':
    main()
