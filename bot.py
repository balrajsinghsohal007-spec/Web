# Termux key bot: कोई extra package नहीं चाहिए
import json, time, urllib.request

# ---- यहाँ भरें ----
TOKEN = ""        # BotFather वाला token
SITE = "http://localhost:5000"   # या आपका https:// link
OWNER = 0         # पहली बार 0 रहने दें, /start भेजने पर ID मिलेगी
SECRET = "54RXxI7d9tnOS7XY10WokNwwIhOlZIhHvW9bP7pintA"  # config.py के BOT_SECRET जैसा
# -------------------
SITE = SITE.rstrip('/')
if not TOKEN: exit('bot.py में TOKEN डालें')
if not SITE.startswith(('https://','http://localhost:','http://127.0.0.1:')): exit('SITE_URL https:// से शुरू होना चाहिए')
ROLES = {'👤 User Key':'viewer', '🛠 Admin Key':'admin', '👑 Owner Key':'owner'}
MENU = {'resize_keyboard': True, 'keyboard': [['👤 User Key','🛠 Admin Key'], ['👑 Owner Key','📋 All Keys'], ['🗑 Delete Key','📊 Stats']]}
waiting = {}

def post(url, data, headers={}):
    req = urllib.request.Request(url, json.dumps(data).encode(), {'Content-Type':'application/json', **headers})
    with urllib.request.urlopen(req, timeout=70) as r: return json.load(r)
def tg(method, **data): return post(f'https://api.telegram.org/bot{TOKEN}/{method}', data)
def api(**data): return post(SITE+'/botapi', data, {'X-Bot-Secret': SECRET})
def controls(i):
    return {'inline_keyboard': [[{'text':t, 'callback_data':f'{t}:{i}'} for t in row] for row in (('+1h','+1d','+7d'), ('-1h','-1d','-7d'))]
            + [[{'text':'🗑 Delete', 'callback_data':f'del:{i}'}]]}

def message(m):
    chat, text = m['chat']['id'], m.get('text','').strip()
    def say(t, markup=None): tg('sendMessage', chat_id=chat, text=t, **({'reply_markup': markup} if markup else {}))
    if m['chat']['type'] != 'private': return
    if m['from']['id'] != OWNER: return say(f"यह private bot है। आपकी Telegram ID: {m['from']['id']}")
    if text == '/start': waiting.clear(); return say('Welcome Owner 👑', MENU)
    if text in ROLES: waiting['do'] = ROLES[text]; return say('नाम और समय लिखें, जैसे: Ravi 30d')
    if text == '🗑 Delete Key': waiting['do'] = 'delete'; return say('Key का number लिखें, जैसे: 3')
    if text == '📊 Stats': waiting.clear(); return say(api(cmd='list')['stats'])
    if text == '📋 All Keys':
        waiting.clear(); rows = api(cmd='list')['keys']
        for k in rows[:30]: say(k['info'], controls(k['id']))
        return None if rows else say('अभी कोई key नहीं है।')
    do = waiting.get('do')
    if not do: return say('नीचे से कोई button चुनें।', MENU)
    if do == 'delete':
        if not text.lstrip('#').isdigit(): return say('सिर्फ़ number लिखें')
        api(cmd='delete', id=text.lstrip('#')); waiting.clear(); return say('Delete हो गई (अगर वह number था)।')
    if ' ' not in text: return say('ऐसे लिखें: Ravi 30d')
    label, t = text.rsplit(' ', 1)
    r = api(cmd='new', role=do, label=label, time=t)
    if 'error' in r: return say(r['error'])
    waiting.clear(); say(f"Key (अभी copy करें):\n{r['key']}\n\nसमय: {t}\nयहाँ डालें: {SITE}/key")

def click(c):
    if c['from']['id'] != OWNER: return
    action, i = c['data'].split(':'); m = c['message']
    r = api(cmd='delete', id=i) if action == 'del' else api(cmd='change', id=i, time=action)
    info = next((k['info'] for k in r['keys'] if str(k['id']) == i), None)
    tg('answerCallbackQuery', callback_query_id=c['id'], text='हो गया')
    tg('editMessageText', chat_id=m['chat']['id'], message_id=m['message_id'], text=info or f'#{i} delete हो गई', **({'reply_markup': controls(i)} if info else {}))

def main():
    old = tg('getUpdates', offset=-1)['result']
    offset = old[-1]['update_id']+1 if old else 0
    print('Bot चालू है। बंद करने के लिए Ctrl+C')
    while True:
        try:
            for u in tg('getUpdates', offset=offset, timeout=50)['result']:
                offset = u['update_id']+1
                if 'message' in u: message(u['message'])
                elif 'callback_query' in u: click(u['callback_query'])
        except KeyboardInterrupt: break
        except Exception as e:
            print('Error:', type(e).__name__); time.sleep(3)

if __name__ == '__main__': main()
