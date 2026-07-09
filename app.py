"""
娓婃路鐚?- AI鏅鸿兘鏁版嵁閲囬泦 Agent
Flask + 閫氫箟鍗冮棶 + 蹇呭簲鎼滅储
"""
import os
import json
import sqlite3
import requests
from datetime import datetime
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, send_from_directory
from bs4 import BeautifulSoup
import dashscope
from dashscope import Generation

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-key-change-in-prod')

# ===== 閰嶇疆 =====
QWEN_API_KEY = os.environ.get('QWEN_API_KEY', 'your-qwen-key')
BING_SEARCH_KEY = os.environ.get('BING_SEARCH_KEY', '')

# ===== 鏁版嵁搴?=====
DB_PATH = 'data/zhicaiyun.db'

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    os.makedirs('data', exist_ok=True)
    with get_db() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT,
            membership TEXT DEFAULT "free",
            points INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            mode TEXT,
            query TEXT,
            result TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')
        db.execute('''CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            mode TEXT,
            role TEXT,
            content TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )''')

# ===== 璺敱 =====
@app.route('/')
def index():
    return render_template('home.html')

@app.route('/zhicaiyun')
def workbench():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('zhicaiyun.html')

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    with get_db() as db:
        user = db.execute('SELECT * FROM users WHERE username=? AND password=?',
                         (data.get('username'), data.get('password'))).fetchone()
        if user:
            session['user_id'] = user['id']
            return jsonify({'ok': True, 'user': dict(user)})
    return jsonify({'ok': False, 'msg': '鐢ㄦ埛鍚嶆垨瀵嗙爜閿欒'}), 401

@app.route('/api/agent', methods=['POST'])
def api_agent():
    """AI Agent 鑷富鍐崇瓥鍏ュ彛"""
    data = request.get_json()
    user_query = data.get('query', '').strip()
    if not user_query:
        return jsonify({'ok': False, 'msg': '璇疯緭鍏ラ渶姹?}), 400

    # 1. AI 鐞嗚В闇€姹傦紝鍐冲畾閲囬泦绛栫暐
    plan = plan_with_qwen(user_query)

    # 2. 鎵ц閲囬泦
    results = execute_plan(plan, user_query)

    # 3. AI 鍒嗘瀽缁撴灉
    analysis = analyze_with_qwen(user_query, results)

    # 4. 淇濆瓨瀵硅瘽鍘嗗彶
    user_id = session.get('user_id', 0)
    with get_db() as db:
        db.execute('INSERT INTO conversations (user_id, mode, role, content) VALUES (?,?,?,?)',
                  (user_id, 'agent', 'user', user_query))
        db.execute('INSERT INTO conversations (user_id, mode, role, content) VALUES (?,?,?,?)',
                  (user_id, 'agent', 'assistant', analysis))

    return jsonify({'ok': True, 'plan': plan, 'results': results, 'analysis': analysis})

def plan_with_qwen(query):
    """璁╅€氫箟鍗冮棶鏍规嵁鐢ㄦ埛闇€姹傜敓鎴愰噰闆嗚鍒?""
    prompt = f"""鐢ㄦ埛闇€姹? {query}
璇峰垽鏂簲璇ヤ娇鐢ㄥ摢绉嶉噰闆嗙瓥鐣ワ紝浠庝互涓嬮€夐」涓€変竴涓?
- search: 閫氱敤淇℃伅鎼滅储
- price: 浠锋牸瀵规瘮锛堝骞冲彴姣斾环锛?- contact: 鑱旂郴鏂瑰紡鎻愬彇
- niche: 钃濇捣閫夊搧鍒嗘瀽

杩斿洖 JSON: {{"mode": "xxx", "keywords": ["keyword1", "keyword2"], "platforms": ["jd", "taobao"]}}"""
    try:
        dashscope.api_key = QWEN_API_KEY
        resp = Generation.call(
            model='qwen-turbo',
            prompt=prompt,
            result_format='message'
        )
        if resp.status_code == 200:
            content = resp.output.choices[0].message.content
            import re
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                return json.loads(match.group(0))
    except Exception as e:
        print(f'Qwen plan error: {e}')
    return {'mode': 'search', 'keywords': [query]}

def execute_plan(plan, query):
    """鎵ц閲囬泦璁″垝"""
    mode = plan.get('mode', 'search')
    keywords = plan.get('keywords', [query])
    if mode == 'price':
        return scrape_prices(keywords, plan.get('platforms', []))
    elif mode == 'contact':
        return scrape_contacts(keywords)
    elif mode == 'niche':
        return scrape_niche(keywords)
    else:
        return bing_search(keywords)

def bing_search(keywords):
    """蹇呭簲鎼滅储"""
    results = []
    for kw in keywords[:5]:
        try:
            url = f"https://www.bing.com/search?q={requests.utils.quote(kw)}"
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            r = requests.get(url, headers=headers, timeout=10)
            soup = BeautifulSoup(r.text, 'html.parser')
            for item in soup.select('li.b_algo')[:5]:
                title = item.select_one('h2')
                snippet = item.select_one('.b_caption p')
                if title:
                    results.append({
                        'title': title.get_text(strip=True),
                        'snippet': snippet.get_text(strip=True) if snippet else '',
                        'url': title.a.get('href', '') if title.a else '',
                        'source': 'bing'
                    })
        except Exception as e:
            print(f'Bing error: {e}')
    return results

def scrape_prices(keywords, platforms):
    """浠锋牸瀵规瘮锛堢ず渚嬶級"""
    return bing_search(keywords + ['浠锋牸'])

def scrape_contacts(keywords):
    """鑱旂郴鏂瑰紡鎻愬彇"""
    return bing_search(keywords + ['鑱旂郴鏂瑰紡', '鐢佃瘽'])

def scrape_niche(keywords):
    """钃濇捣閫夊搧"""
    return bing_search(keywords + ['甯傚満鍒嗘瀽'])

def analyze_with_qwen(query, results):
    """AI 鍒嗘瀽閲囬泦缁撴灉"""
    if not results:
        return '鏈壘鍒扮浉鍏虫暟鎹紝寤鸿鎹釜鍏抽敭璇嶃€?
    result_text = json.dumps(results[:10], ensure_ascii=False, indent=2)
    prompt = f"""鐢ㄦ埛闇€姹? {query}
閲囬泦鍒扮殑鏁版嵁:
{result_text}

璇峰熀浜庤繖浜涙暟鎹粰鍑轰笓涓氬垎鏋愶紝200瀛椾互鍐呫€?""
    try:
        dashscope.api_key = QWEN_API_KEY
        resp = Generation.call(
            model='qwen-turbo',
            prompt=prompt,
            result_format='message'
        )
        if resp.status_code == 200:
            return resp.output.choices[0].message.content
    except Exception as e:
        print(f'Qwen analysis error: {e}')
    return '鍒嗘瀽鐢熸垚澶辫触'

@app.route('/api/conversations', methods=['GET'])
def get_conversations():
    user_id = session.get('user_id', 0)
    with get_db() as db:
        rows = db.execute('SELECT * FROM conversations WHERE user_id=? ORDER BY created_at DESC LIMIT 50',
                         (user_id,)).fetchall()
        return jsonify([dict(r) for r in rows])

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)