import os, re, time, hashlib, subprocess, sqlite3, asyncio, secrets, threading, uuid
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from flask import Flask, request, session, redirect, render_template, send_from_directory, abort, flash, g

os.makedirs('uploads', exist_ok=True)
if not os.path.exists('secret.key'):
    open('secret.key','w').write(secrets.token_hex(32))
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import config
PASSWORD = config.OWNER_PASSWORD or exit('config.py में OWNER_PASSWORD डालें')
import keys as keystore
app = Flask(__name__)
app.secret_key = open('secret.key').read()
app.config.update(MAX_CONTENT_LENGTH=2*1024**3, SESSION_COOKIE_SAMESITE='Lax', PERMANENT_SESSION_LIFETIME=31536000)
tg_lock = threading.Lock()
fails = []
DEFAULTS = dict(site_name='मेरे वीडियो', default_desc='', channel='', reel_max='120', private='0',
    primary='#ff5c33', secondary='#ffb020', background='#0f0f0f', button='#ff5c33', button_text='#ffffff', text='#f1f1f1')

def db():
    if 'db' not in g:
        g.db = sqlite3.connect('site.db', timeout=30); g.db.row_factory = sqlite3.Row
    return g.db
def q(sql, *a):
    cur = db().execute(sql, a); rows = cur.fetchall(); db().commit(); return rows
@app.teardown_appcontext
def close(_):
    if 'db' in g: g.db.close()
with sqlite3.connect('site.db') as c:
    c.executescript('''create table if not exists settings(k text primary key, v text);
    create table if not exists cats(id integer primary key, name text unique);
    create table if not exists videos(id integer primary key, title text, src text, source text unique,
      duration real, descr text, use_default int, cat int, featured int, created default current_timestamp);
    create table if not exists users(id text primary key, ip text, device text, visits int default 0,
      first default current_timestamp, last default current_timestamp);
    create table if not exists keys(id integer primary key, hash text unique, label text, role text, expires int, revoked int default 0);
    create table if not exists views(user text, video int, at default current_timestamp);''')

with sqlite3.connect('site.db') as c:
    cols = [r[1] for r in c.execute('pragma table_info(videos)')]
    if 'approved' not in cols: c.execute('alter table videos add column approved int default 1')
    if 'uploader' not in cols: c.execute('alter table videos add column uploader text')
    if config.RESET_OWNER: c.execute("delete from settings where k='owner_hash'")
    c.execute("insert or ignore into settings values('owner_hash',?)", (generate_password_hash(PASSWORD),))

keystore.init()

def S():
    return {**DEFAULTS, **{r['k']: r['v'] for r in q('select * from settings')}}

@app.before_request
def guard():
    if request.path == '/botapi': return
    session.permanent = True
    session.setdefault('csrf', secrets.token_hex(16))
    if request.path == '/upload' and (request.content_length or 0) > 200*1024**2: abort(413)
    if request.method == 'POST' and request.path != '/view' and request.form.get('csrf') != session['csrf']: abort(400)
    kid = session.get('kid')
    key = q('select * from keys where hash=? and revoked=0 and expires>?', kid, int(time.time())) if kid else []
    if kid and not key:
        session.pop('kid'); session.pop('role', None)
    if key:
        now = int(time.time()); gap = now - key[0]['last']
        q('update keys set used=used+?, last=? where hash=?', gap if 0 < gap < 300 else 0, now, kid)
        if key[0]['role'] != 'viewer': session['role'] = key[0]['role']
    role = session.get('role')
    if role and not kid and S().get(role+'_hash','')[-12:] != session.get('key'):
        session.pop('role'); role = None
    if S()['private'] == '1' and not role and not key and request.path not in ('/key','/admin/login'):
        return redirect('/key')
    if request.path.startswith('/admin') and request.path != '/admin/login':
        if not role: return redirect('/admin/login')
        if kid and request.path.rsplit('/',1)[-1] in ('mypass','adminpass','keys','newkey','revoke','tgcode','tgsign','tglogout'): abort(403)
        owner_only = ('settings','connect','fetch','import','alldesc','adminpass','keys','newkey','revoke','tgcode','tgsign','tglogout')
        if role != 'owner' and request.path.rsplit('/',1)[-1] in owner_only: abort(403)

def thumbfile(src): return 'uploads/' + os.path.basename(src) + '.jpg'

def make_thumb(src):
    try: subprocess.run(['ffmpeg','-y','-ss','0.5','-i',src.lstrip('/'),'-frames:v','1','-vf','scale=640:-2',thumbfile(src)], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired): pass

def ago(t):
    sec = (datetime.utcnow() - datetime.strptime(t, '%Y-%m-%d %H:%M:%S')).total_seconds()
    for n, name in [(31536000,'साल'),(2592000,'महीने'),(86400,'दिन'),(3600,'घंटे'),(60,'मिनट')]:
        if sec >= n: return f'{int(sec//n)} {name} पहले'
    return 'अभी'

app.jinja_env.globals.update(ago=ago, thumb=lambda src: '/media/' + os.path.basename(src) + '.jpg' if os.path.exists(thumbfile(src)) else None)

VIDEOS = """select v.*, (select count(*) from views where video=v.id) n,
  (select count(distinct user) from views where video=v.id and at > datetime('now','-7 days')) hot from videos v"""

def track():
    uid = session.setdefault('uid', uuid.uuid4().hex)
    q('insert or ignore into users(id) values(?)', uid)
    q('update users set ip=?, device=?, visits=visits+1, last=current_timestamp where id=?',
      request.remote_addr, request.user_agent.string[:150], uid)
    return uid

@app.route('/watch/<int:vid>')
def watch(vid):
    uid = track()
    v = q(f'select x.*, c.name cname from ({VIDEOS}) x left join cats c on c.id=x.cat where x.id=? and x.approved=1', vid)
    if not v: abort(404)
    q('insert into views(user,video) values(?,?)', uid, vid)
    more = q(f'{VIDEOS} where v.approved=1 and v.id!=? order by v.cat is ? desc, v.id desc limit 20', vid, v[0]['cat'])
    return render_template('watch.html', s=S(), v=v[0], more=more)

@app.route('/')
def home():
    track(); s = S(); tab = request.args.get('tab','all'); cat = request.args.get('cat', type=int)
    vids = q(f'{VIDEOS} where v.approved=1 order by v.id desc')
    if tab == 'trending': vids = sorted(vids, key=lambda v: (v['hot'], v['n']), reverse=True)
    limit = float(s['reel_max'])
    if tab == 'reels': vids = [v for v in vids if 0 < v['duration'] <= limit]
    if tab == 'long': vids = [v for v in vids if not 0 < v['duration'] <= limit]
    if cat: vids = [v for v in vids if v['cat'] == cat]
    return render_template('site.html', s=s, vids=vids, tab=tab, cat=cat, cats=q('select * from cats'))

@app.post('/view')
def view():
    if 'uid' in session:
        q('insert into views(user,video) values(?,?)', session['uid'], request.args.get('id', type=int))
    return '', 204

@app.route('/media/<path:name>')
def media(name): return send_from_directory('uploads', name)

@app.route('/upload', methods=['GET','POST'])
def upload():
    if request.method == 'POST':
        file = request.files.get('file'); title = request.form.get('title','').strip()[:100]
        ext = os.path.splitext(file.filename)[1].lower() if file else ''
        ip = request.remote_addr
        if ext not in ('.mp4','.webm','.mov') or not title: flash('Title और mp4, webm या mov file दें')
        elif q('select count(*) n from videos where approved=0 and uploader=?', ip)[0]['n'] >= 3 or q('select count(*) n from videos where approved=0')[0]['n'] >= 30:
            flash('अभी बहुत वीडियो approval के इंतज़ार में हैं, बाद में कोशिश करें')
        else:
            name = uuid.uuid4().hex + ext; file.save('uploads/'+name)
            q('insert into videos(title,src,duration,descr,use_default,featured,approved,uploader) values(?,?,?,?,0,0,0,?)',
              title, '/media/'+name, request.form.get('duration', 0, type=float), request.form.get('descr','')[:1000], ip)
            flash('वीडियो भेज दिया गया। Approval के बाद दिखेगा।')
        return redirect('/upload')
    return render_template('upload.html', s=S(), tab='upload')

@app.post('/botapi')
def botapi():
    secret = config.BOT_SECRET
    if len(secret) < 24 or not secrets.compare_digest(request.headers.get('X-Bot-Secret','').encode(), secret.encode()): abort(403)
    d = request.get_json()
    try:
        if d['cmd'] == 'new':
            if d['role'] not in ('viewer','admin','owner'): raise ValueError('गलत type')
            return {'key': keystore.new(d['label'], d['role'], keystore.seconds(d['time']))}
        if d['cmd'] == 'change': keystore.change(int(d['id']), keystore.seconds(d['time']))
        if d['cmd'] == 'delete': keystore.run('delete from keys where id=?', int(d['id']))
        rows = keystore.run('select * from keys order by id desc')
        return {'keys': [{'id': k['id'], 'info': keystore.info(k)} for k in rows],
                'stats': f"कुल keys: {len(rows)}\nकुल बार डाली गई: {sum(k['uses'] for k in rows)}\nकुल इस्तेमाल: {keystore.span(sum(k['used'] for k in rows))}"}
    except ValueError as e:
        return {'error': str(e)}

@app.route('/key', methods=['GET','POST'])
def use_key():
    if request.method == 'POST':
        h = hashlib.sha256(request.form['key'].strip().encode()).hexdigest()
        k = q('select * from keys where hash=? and revoked=0 and expires>?', h, int(time.time()))
        if k:
            session.pop('role', None); session['kid'] = h
            q('update keys set uses=uses+1, last=? where hash=?', int(time.time()), h)
            if k[0]['role'] != 'viewer': session['role'] = k[0]['role']; return redirect('/admin')
            return redirect('/')
        flash('Key गलत है, बंद कर दी गई है या उसका समय पूरा हो गया है')
    return render_template('key.html', s=S())

@app.route('/admin/keys')
def keys():
    now = time.time()
    rows = [dict(k, left=max(0, int((k['expires']-now)//60))) for k in q('select * from keys order by id desc')]
    return render_template('keys.html', s=S(), keys=rows)

@app.route('/admin/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        now = time.time(); fails[:] = [t for t in fails if now - t < 900]
        if len(fails) >= 5:
            flash('बहुत गलत कोशिशें, 15 मिनट बाद आएँ'); return redirect('/admin/login')
        for role in ('owner','admin'):
            if role == 'owner' and request.form.get('key','') != config.OWNER_KEY: continue
            h = S().get(role+'_hash')
            if h and check_password_hash(h, request.form['password']):
                session.pop('kid', None); session.update(role=role, key=h[-12:]); return redirect('/admin')
        fails.append(now); flash('Password या key गलत')
    return render_template('admin.html', s=S(), login=True)

def admin_page(found=()):
    owner = session.get('role') == 'owner' and not session.get('kid')
    return render_template('admin.html', s=S(), found=found, tg_name=tg_status() if owner else None, tg=tg_pending, cats=q('select * from cats'),
        vids=q('select * from videos order by id desc'),
        users=q('''select u.*, count(w.video) n, group_concat(distinct v.title) seen from users u
          left join views w on w.user=u.id left join videos v on v.id=w.video group by u.id order by last desc'''))
@app.route('/admin')
def admin(): return admin_page()

def tg_run(job):
    from telethon import TelegramClient
    if not config.API_ID or not config.API_HASH: raise RuntimeError('पहले config.py में API_ID और API_HASH डालें')
    async def run():
        c = TelegramClient('tg', int(config.API_ID), config.API_HASH)
        await c.connect()
        try: return await job(c)
        finally: await c.disconnect()
    with tg_lock: return asyncio.run(run())

def telegram(job):
    async def inner(c):
        if not await c.is_user_authorized(): raise RuntimeError('पहले नीचे फ़ोन नंबर से Telegram login करें')
        return await job(c, await c.get_entity(S()['channel']))
    return tg_run(inner)

# Telegram login: phone -> OTP -> (हो तो) 2-step password
tg_pending = {}

def tg_status():
    async def job(c):
        me = await c.get_me()
        return me and (me.first_name or me.phone)
    if not os.path.exists('tg.session'): return None
    try: return tg_run(job)
    except Exception: return None

def tg_code(phone):
    phone = re.sub(r'[^\d+]', '', phone)
    if re.fullmatch(r'\d{10}', phone): phone = '+91' + phone
    async def job(c): return (await c.send_code_request(phone)).phone_code_hash
    tg_pending.clear(); tg_pending.update(phone=phone, hash=tg_run(job))

def tg_sign(code, password):
    from telethon.errors import SessionPasswordNeededError
    if not tg_pending: raise ValueError('पहले फ़ोन नंबर डालकर OTP मँगाएँ')
    async def job(c):
        if tg_pending.get('need_password'):
            await c.sign_in(password=password)
        else:
            try: await c.sign_in(tg_pending['phone'], code, phone_code_hash=tg_pending['hash'])
            except SessionPasswordNeededError:
                tg_pending['need_password'] = True
                return False
        return True
    done = tg_run(job)
    if done: tg_pending.clear()
    return done

def save(k, v): q('insert or replace into settings values(?,?)', k, v)
def add(title, src, source, duration, f, n=''):
    q('insert or ignore into videos(title,src,source,duration,descr,use_default,cat,featured) values(?,?,?,?,?,?,?,?)',
      title, src, source, duration, f.get('descr'+n,''), f.get('mode'+n)=='default', f.get('cat'+n) or None, bool(f.get('featured'+n)))

@app.post('/admin/<action>')
def act(action):
    f = request.form
    try:
        if action in ('adminpass','mypass'):
            role = 'admin' if action == 'adminpass' else session['role']
            if len(f['password']) < 8: raise ValueError('password कम से कम 8 अक्षर का रखें')
            other = S().get(('owner' if role == 'admin' else 'admin')+'_hash')
            if other and check_password_hash(other, f['password']): raise ValueError('Owner और Admin का password अलग रखें')
            h = generate_password_hash(f['password']); save(role+'_hash', h)
            if role == session['role']: session['key'] = h[-12:]
            flash('Password बदल गया')
        elif action == 'tgcode':
            tg_code(f['phone']); flash('OTP आपके Telegram app में भेजा गया है')
        elif action == 'tgsign':
            if tg_sign(f.get('code','').replace(' ',''), f.get('password','')): flash('Telegram login हो गया')
            else: flash('अब अपना 2-step verification password डालें')
        elif action == 'tglogout':
            async def job(c): await c.log_out()
            tg_pending.clear(); tg_run(job); flash('Telegram logout हो गया')
        elif action == 'approve':
            for v in q('select src from videos where id=?', f['id']): make_thumb(v['src'])
            q('update videos set approved=1, created=current_timestamp where id=?', f['id'])
        elif action == 'newkey':
            minutes = int(f['amount']) * {'m':1,'h':60,'d':1440}[f['unit']]
            if not 0 < minutes <= 525600 or f['role'] not in ('viewer','admin'): raise ValueError('समय 1 साल तक रखें')
            key = secrets.token_urlsafe(12)
            q('insert into keys(hash,label,role,expires) values(?,?,?,?)', hashlib.sha256(key.encode()).hexdigest(),
              f['label'][:60], f['role'], int(time.time()) + minutes*60)
            flash('नई key (अभी copy करें, दोबारा नहीं दिखेगी): ' + key); return redirect('/admin/keys')
        elif action == 'revoke':
            q('update keys set revoked=1 where id=?', f['id']); return redirect('/admin/keys')
        elif action == 'settings':
            for k in DEFAULTS:
                if k in f: save(k, f[k].strip())
        elif action == 'alldesc':
            q('update videos set use_default=1'); flash('सभी वीडियो पर automatic description लग गया')
        elif action == 'connect':
            save('channel', f['channel'].strip())
            async def job(c, ch): return ch.title
            flash('Channel जुड़ गया: ' + telegram(job))
        elif action == 'fetch':
            from telethon.tl.types import InputMessagesFilterVideo
            async def job(c, ch):
                return [dict(id=m.id, title=(m.message or f'Video {m.id}').split('\n')[0][:90], sec=int(m.file.duration or 0),
                    mb=round(m.file.size/1e6,1)) async for m in c.iter_messages(ch, limit=max(1,min(int(f['count']),50)), filter=InputMessagesFilterVideo)]
            have = {r['source'] for r in q('select source from videos')}
            ch = S()['channel']
            return admin_page([v for v in telegram(job) if f"tg:{ch}:{v['id']}" not in have])
        elif action == 'import':
            ids = [int(i) for i in f.getlist('pick')]
            async def job(c, ch):
                for m in await c.get_messages(ch, ids=ids):
                    name = uuid.uuid4().hex + (m.file.ext or '.mp4')
                    await m.download_media(file='uploads/'+name)
                    try: await m.download_media(file=thumbfile(name), thumb=-1)
                    except Exception: pass
                    if not os.path.exists(thumbfile(name)): make_thumb('/media/'+name)
                    add(f[f'title{m.id}'], '/media/'+name, f"tg:{S()['channel']}:{m.id}", m.file.duration or 0, f, str(m.id))
            if ids: telegram(job); flash(f'{len(ids)} video publish हुए')
        elif action == 'add':
            file, src = request.files.get('file'), f.get('url','').strip()
            if file and file.filename:
                ext = os.path.splitext(file.filename)[1].lower()
                if ext not in ('.mp4','.webm','.mov'): raise ValueError('सिर्फ़ mp4, webm, mov')
                name = uuid.uuid4().hex + ext; file.save('uploads/'+name); src = '/media/'+name; make_thumb(src)
            elif not src.startswith(('http://','https://')): raise ValueError('file या सही video link दें')
            add(f['title'], src, None, float(f.get('duration') or 0), f)
        elif action == 'edit':
            q('update videos set title=?,descr=?,use_default=?,cat=?,featured=?,duration=? where id=?', f['title'], f['descr'],
              f['mode']=='default', f.get('cat') or None, bool(f.get('featured')), float(f['duration'] or 0), f['id'])
        elif action == 'delete':
            for v in q('select src from videos where id=?', f['id']):
                p = 'uploads/' + os.path.basename(v['src'])
                if v['src'].startswith('/media/'):
                    for x in (p, thumbfile(p)):
                        if os.path.exists(x): os.remove(x)
            q('delete from videos where id=?', f['id'])
        elif action == 'addcat': q('insert or ignore into cats(name) values(?)', f['name'].strip())
        elif action == 'delcat':
            q('update videos set cat=null where cat=?', f['id']); q('delete from cats where id=?', f['id'])
    except Exception as e: flash(f'Error: {e}')
    return redirect('/admin')

app.run(host='0.0.0.0', port=5000)
