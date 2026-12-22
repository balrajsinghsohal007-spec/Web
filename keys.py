import sqlite3, time, secrets, hashlib, re
UNIT = {'m':60, 'h':3600, 'd':86400}
def run(sql, *a):
    c = sqlite3.connect('site.db', timeout=30); c.row_factory = sqlite3.Row
    try:
        with c: return c.execute(sql, a).fetchall()
    finally: c.close()
def init():
    run('create table if not exists keys(id integer primary key, hash text unique, label text, role text, expires int, revoked int default 0)')
    have = [r['name'] for r in run('pragma table_info(keys)')]
    for col in ('uses','used','last'):
        if col not in have: run(f'alter table keys add column {col} int default 0')
def seconds(text):
    m = re.fullmatch(r'([+-]?\d{1,6})([mhd])', text.strip().lower())
    if not m or abs(int(m[1])*UNIT[m[2]]) > 366*86400: raise ValueError('समय ऐसे लिखें: 30m, 12h या 7d')
    return int(m[1])*UNIT[m[2]]
def new(label, role, secs):
    if secs <= 0: raise ValueError('समय 0 से ज़्यादा रखें')
    key = secrets.token_urlsafe(12)
    run('insert into keys(hash,label,role,expires) values(?,?,?,?)', hashlib.sha256(key.encode()).hexdigest(), label[:60], role, int(time.time())+secs)
    return key
def change(kid, secs):
    now = int(time.time())
    if secs > 0: run('update keys set expires=max(expires,?)+? where id=?', now, secs, kid)
    else: run('update keys set expires=expires+? where id=?', secs, kid)
def span(s): return f'{s//86400}d {s%86400//3600}h {s%3600//60}m'
def info(k):
    left = max(0, k['expires']-int(time.time()))
    state = 'बंद' if k['revoked'] else 'ख़त्म' if not left else 'बचा: '+span(left)
    return f"#{k['id']} {k['label']} ({k['role']})\n{state}\nKey {k['uses']} बार डाली गई\nकुल इस्तेमाल: {span(k['used'])}"
