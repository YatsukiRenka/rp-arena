# -*- coding: utf-8 -*-
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Yatsuki Renka
"""RP Arena —— 多模型角色扮演并行测试台

  pip install flask requests
  python rp_arena.py [config.json]
  浏览器打开 http://127.0.0.1:7860 ,右上角「设置」可视化配置渠道/提示词。

渠道协议:
  openai    → {base_url}/chat/completions            (base_url 填到 /v1)
  anthropic → {base_url}/v1/messages                 (base_url 填域名根;可伪装 Claude Code)
  gemini    → {base_url}/v1beta/models/{m}:generateContent / :streamGenerateContent

流式:默认开启,卡片 ⚙ 可切换;/api/send 统一以 SSE 返回(非流式也走同一事件格式)。
思维预算:off/low/medium/high/custom(tokens),按协议映射(openai=reasoning_effort,
anthropic=thinking.budget_tokens,gemini=thinkingConfig.thinkingBudget)。
"""
import csv, json, os, re, sys, time, threading
import logging
from logging.handlers import RotatingFileHandler
from flask import Flask, request, jsonify, Response
import requests

APP_VERSION = '1.1.1'
HERE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'config.json')
STATE_DIR = os.path.join(HERE, 'state')
EXPORT_DIR = os.path.join(HERE, 'exports')
LOG_DIR = os.path.join(HERE, 'logs')
PROF_DIR = os.path.join(HERE, 'configs')   # 命名的整套配置方案(游戏卡)快照
os.makedirs(STATE_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(PROF_DIR, exist_ok=True)

LOG = logging.getLogger('rp_arena')
LOG.setLevel(logging.INFO)
_h = RotatingFileHandler(os.path.join(LOG_DIR, 'rp_arena.log'),
                         maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8')
_h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
LOG.addHandler(_h)

LOG_LEVELS = {
    'DEBUG': logging.DEBUG,
    'INFO': logging.INFO,
    'WARNING': logging.WARNING,
    'ERROR': logging.ERROR,
}

def normalize_log_level(value):
    name = str(value or 'INFO').upper()
    return name if name in LOG_LEVELS else 'INFO'

def apply_log_level(value):
    """立即更新应用文件日志与 Werkzeug 请求日志等级。"""
    name = normalize_log_level(value)
    level = LOG_LEVELS[name]
    LOG.setLevel(level)
    _h.setLevel(level)
    logging.getLogger('werkzeug').setLevel(level)
    return name

THINK_RE = re.compile(r'<think(?:ing)?>.*?</think(?:ing)?>', re.S)

def strip_think(text):
    """去掉部分模型泄漏到正文里的思考块(<think>/<thinking>,含未闭合的前缀情况)。"""
    text = THINK_RE.sub('', text)
    m = re.match(r'\s*<think(?:ing)?>', text)
    if m:  # 只有开标签没闭合:内容全是思考,丢弃到最后一个闭合处或整体
        text = re.sub(r'\s*<think(?:ing)?>.*', '', text, flags=re.S)
    return text.strip()

CFG_LOCK = threading.Lock()
CC_SYSTEM = "You are Claude Code, Anthropic's official CLI for Claude."
THINK_BUDGETS = {'low': 2048, 'medium': 8192, 'high': 16384}

def load_cfg():
    return json.load(open(CFG_PATH, encoding='utf-8'))

def save_cfg(cfg):
    with CFG_LOCK:
        json.dump(cfg, open(CFG_PATH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def by_id(items, iid):
    for x in items:
        if x['id'] == iid:
            return x
    raise KeyError(iid)

app = Flask(__name__)
LOCKS = {}

# ---------- 提示词组装 ----------

def entry_keys(entry):
    k = entry['key']
    for p in ('_or_', '_and_'):
        if k.startswith(p):
            return k[len(p):].split('@wb@')
    return [k]

def read_asset(path):
    if not path:
        return ''
    return open(os.path.join(HERE, path), encoding='utf-8').read()

def build_system(prompt_cfg, messages):
    parts = []
    base = read_asset(prompt_cfg.get('base_prompt_file'))
    if base:
        parts.append(base)
    wb_file = prompt_cfg.get('worldbook_file')
    if wb_file:
        wb = json.load(open(os.path.join(HERE, wb_file), encoding='utf-8'))['world_book']
        depth = int(prompt_cfg.get('scan_depth', 10))
        recent = ' '.join(m['content'] for m in messages[-depth:])
        inject = []
        for e in wb:
            if not e.get('enable', True):
                continue
            if e.get('match_type') == 3 and e['key'] == '.+':
                inject.append(e['value'])
            elif any(kw in recent for kw in entry_keys(e)):
                inject.append(e['value'])
        if inject:
            parts.append('[世界书注入条目]\n' + '\n\n'.join(inject))
    persona = prompt_cfg.get('persona') or read_asset(prompt_cfg.get('persona_file'))
    if persona:
        parts.append('[用户自定义提示词]\n' + persona)
    if prompt_cfg.get('extra_system'):  # 旧字段,兼容保留(界面已并入自定义提示词)
        parts.append(prompt_cfg['extra_system'])
    system = '\n\n'.join(parts)
    for pair in prompt_cfg.get('replacements', []):
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0]:
            system = system.replace(pair[0], pair[1])
    return system

# ---------- 参数与思维预算 ----------

def think_of(params):
    """返回 (mode, budget) mode∈ None/'off'/'low'/'medium'/'high'/'custom'"""
    mode = params.get('thinking_mode') or None
    if mode in (None, '', 'none'):
        return None, 0
    if mode == 'custom':
        return 'custom', int(params.get('thinking_budget') or 4096)
    if mode in THINK_BUDGETS:
        return mode, THINK_BUDGETS[mode]
    return 'off', 0

# ---------- 三协议调用(统一产出文本增量迭代器;末尾可产出 {'usage':...} 统计) ----------

def _usage(i, o, think=None):
    d = {'in': int(i or 0), 'out': int(o or 0)}
    if think:
        d['think'] = int(think)
    return d

def sse_lines(resp):
    for raw in resp.iter_lines(decode_unicode=False):
        if not raw:
            continue
        line = raw.decode('utf-8', errors='replace')
        if line.startswith('data:'):
            data = line[5:].strip()
            if data and data != '[DONE]':
                try:
                    yield json.loads(data)
                except json.JSONDecodeError:
                    pass

def call_openai(ch, model, params, system, messages, stream):
    url = ch['base_url'].rstrip('/') + '/chat/completions'
    payload = {'model': model, 'messages': [{'role': 'system', 'content': system}] + messages}
    if 'temperature' in params:
        payload['temperature'] = params['temperature']
    if 'max_tokens' in params:
        payload['max_tokens'] = params['max_tokens']
    mode, _ = think_of(params)
    if mode in THINK_BUDGETS or mode == 'custom':
        payload['reasoning_effort'] = mode if mode in THINK_BUDGETS else 'medium'
    elif mode == 'off':
        payload['reasoning_effort'] = 'minimal'
    headers = {'Authorization': f"Bearer {ch['api_key']}", 'Content-Type': 'application/json'}
    if stream:
        payload['stream'] = True
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            raise RuntimeError(f'HTTP {r.status_code}: {r.text[:300]}')
        def gen():
            usage = None
            for d in sse_lines(r):
                u = d.get('usage')
                if u:
                    usage = _usage(u.get('prompt_tokens'), u.get('completion_tokens'),
                                   (u.get('completion_tokens_details') or {}).get('reasoning_tokens'))
                try:
                    delta = d['choices'][0]['delta'].get('content')
                except (KeyError, IndexError):
                    delta = None
                if delta:
                    yield delta
            if usage:
                yield {'usage': usage}
        return gen()
    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:300]}')
    j = r.json()
    msg = j['choices'][0].get('message', {})
    content = msg.get('content') or ''
    if not content and msg.get('reasoning_content'):
        raise RuntimeError('上游只返回了思维内容没有正文(content 为空),请调大 max_tokens 或降低思维预算')
    out = [content]
    u = j.get('usage')
    if u:
        out.append({'usage': _usage(u.get('prompt_tokens'), u.get('completion_tokens'),
                                    (u.get('completion_tokens_details') or {}).get('reasoning_tokens'))})
    return iter(out)

def call_anthropic(ch, model, params, system, messages, stream):
    url = ch['base_url'].rstrip('/') + '/v1/messages'
    mode, budget = think_of(params)
    max_tokens = int(params.get('max_tokens', 2000))
    payload = {'model': model, 'messages': messages, 'max_tokens': max_tokens}
    disguise = ch.get('cc_disguise', True)
    payload['system'] = ([{'type': 'text', 'text': CC_SYSTEM}, {'type': 'text', 'text': system}]
                         if disguise else system)
    if mode in THINK_BUDGETS or mode == 'custom':
        payload['thinking'] = {'type': 'enabled', 'budget_tokens': budget}
        payload['max_tokens'] = max(max_tokens, budget + 2000)  # max_tokens 必须大于思维预算
    elif 'temperature' in params:
        payload['temperature'] = params['temperature']       # 开思维时不可设 temperature
    key = ch['api_key']
    headers = {'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'}
    betas = []
    if key.startswith('sk-ant-oat'):
        headers['Authorization'] = f'Bearer {key}'
        betas += ['oauth-2025-04-20', 'claude-code-20250219']
    else:
        headers['x-api-key'] = key
        if disguise:
            betas.append('claude-code-20250219')
    if '[1m]' in model or ch.get('ctx1m', {}).get(model):
        betas.append('context-1m-2025-08-07')  # 1M 上下文;模型名带 [1m] 或渠道勾选时附带
    if betas:
        headers['anthropic-beta'] = ','.join(betas)
    if disguise:
        headers['user-agent'] = 'claude-cli/2.1.6 (external, cli)'
        headers['x-app'] = 'cli'
    if stream:
        payload['stream'] = True
        r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
        if r.status_code != 200:
            raise RuntimeError(f'HTTP {r.status_code}: {r.text[:300]}')
        def gen():
            uin = uout = 0
            for d in sse_lines(r):
                if d.get('type') == 'message_start':
                    uin = (d.get('message', {}).get('usage') or {}).get('input_tokens', 0)
                elif d.get('type') == 'message_delta':
                    uout = (d.get('usage') or {}).get('output_tokens', uout)
                elif d.get('type') == 'content_block_delta' and d['delta'].get('type') == 'text_delta':
                    yield d['delta']['text']
            if uin or uout:
                yield {'usage': _usage(uin, uout)}
        return gen()
    r = requests.post(url, json=payload, headers=headers, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:300]}')
    j = r.json()
    blocks = j.get('content', [])
    out = ['\n'.join(b.get('text', '') for b in blocks if b.get('type') == 'text')]
    u = j.get('usage')
    if u:
        out.append({'usage': _usage(u.get('input_tokens'), u.get('output_tokens'))})
    return iter(out)

def call_gemini(ch, model, params, system, messages, stream):
    # 统一走 SSE 路由:官方两种形式都支持,部分中转只实现 alt=sse 这一条;
    # 非流式场景把流聚合成整段返回。
    url = ch['base_url'].rstrip('/') + f'/v1beta/models/{model}:streamGenerateContent?alt=sse'
    contents = [{'role': 'user' if m['role'] == 'user' else 'model',
                 'parts': [{'text': m['content']}]} for m in messages]
    gen_cfg = {}
    if 'temperature' in params:
        gen_cfg['temperature'] = params['temperature']
    if 'max_tokens' in params:
        gen_cfg['maxOutputTokens'] = params['max_tokens']
    mode, budget = think_of(params)
    if mode == 'off':
        gen_cfg['thinkingConfig'] = {'thinkingBudget': 0}
    elif mode:
        gen_cfg['thinkingConfig'] = {'thinkingBudget': budget}
    payload = {'contents': contents, 'systemInstruction': {'parts': [{'text': system}]}}
    if gen_cfg:
        payload['generationConfig'] = gen_cfg
    headers = {'x-goog-api-key': ch['api_key'], 'Content-Type': 'application/json'}
    r = requests.post(url, json=payload, headers=headers, timeout=600, stream=True)
    if r.status_code != 200:
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:300]}')
    def g():
        usage = None
        for d in sse_lines(r):
            um = d.get('usageMetadata')
            if um:
                usage = _usage(um.get('promptTokenCount'), um.get('candidatesTokenCount'),
                               um.get('thoughtsTokenCount'))
            try:
                for p in d['candidates'][0]['content']['parts']:
                    if p.get('text') and not p.get('thought'):
                        yield p['text']
            except (KeyError, IndexError):
                pass
        if usage:
            yield {'usage': usage}
    if stream:
        return g()
    chunks, meta = [], None
    for c in g():
        if isinstance(c, dict):
            meta = c
        else:
            chunks.append(c)
    out = [''.join(chunks)]
    if meta:
        out.append(meta)
    return iter(out)

CALLERS = {'openai': call_openai, 'anthropic': call_anthropic, 'gemini': call_gemini}

def _fetch_models(url, headers, shape):
    r = requests.get(url, timeout=30, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f'HTTP {r.status_code}: {r.text[:150]}')
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError(f'非 JSON 响应: {r.text[:150]}')
    if shape == 'gemini':
        return [m['name'].split('/')[-1] for m in data.get('models', [])]
    return [m['id'] for m in data.get('data', [])]

def list_models(ch):
    t = ch.get('type', 'openai')
    base, key = ch['base_url'].rstrip('/'), ch['api_key']
    bearer = {'Authorization': f'Bearer {key}'}
    if t == 'openai':
        tries = [('/models', bearer, 'openai')]
    elif t == 'anthropic':  # 官方认 x-api-key,中转普遍只认 Bearer,依次试
        tries = [('/v1/models', {'x-api-key': key, 'anthropic-version': '2023-06-01'}, 'openai'),
                 ('/v1/models', bearer, 'openai')]
    else:  # gemini 原生路由,中转多半没实现,退回 OpenAI 风格
        tries = [('/v1beta/models', {'x-goog-api-key': key}, 'gemini'),
                 ('/v1/models', bearer, 'openai')]
    errs = []
    for path, headers, shape in tries:
        try:
            out = _fetch_models(base + path, headers, shape)
            LOG.info(f"list_models ch={ch['id']} via {path} n={len(out)}")
            return out
        except Exception as e:
            errs.append(f'{path}: {str(e)[:120]}')
    LOG.warning(f"list_models ch={ch['id']} err={' | '.join(errs)}")
    return {'error': ' | '.join(errs)[:300]}

# ---------- 配置方案(游戏卡)----------

def safe_name(n):
    return re.sub(r'[\\/:*?"<>|\s]+', '_', (n or '').strip())[:40] or 'default'

def cur_profile(cfg=None):
    try:
        return safe_name((cfg or load_cfg()).get('profile', 'default'))
    except Exception:
        return 'default'

def prof_path(name):
    return os.path.join(PROF_DIR, safe_name(name) + '.json')

def snapshot(cfg):
    """把当前配置落盘为其所属方案的快照。"""
    json.dump(cfg, open(prof_path(cur_profile(cfg)), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)

def migrate_flat_state():
    """旧版平铺在 state/ 下的会话文件,迁入当前方案子目录。"""
    d = os.path.join(STATE_DIR, cur_profile())
    for f in os.listdir(STATE_DIR):
        fp = os.path.join(STATE_DIR, f)
        if f.endswith('.json') and os.path.isfile(fp):
            os.makedirs(d, exist_ok=True)
            os.replace(fp, os.path.join(d, f))

# ---------- 会话状态(按方案分目录,方案间互不串台) ----------

def s_path(sid):
    d = os.path.join(STATE_DIR, cur_profile())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f'{sid}.json')

def load_state(sid):
    if os.path.exists(s_path(sid)):
        return json.load(open(s_path(sid), encoding='utf-8'))
    return {'messages': []}

def save_state(sid, st):
    json.dump(st, open(s_path(sid), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

def _usage_number(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0

def collect_usage(cfg):
    """汇总当前方案已落盘的回复元数据,不读取或返回消息正文。"""
    keys = ('replies', 'usage_replies', 'estimated_replies', 'input_tokens',
            'output_tokens', 'thinking_tokens', 'estimated_output_tokens',
            'elapsed_ms', 'timed_replies')
    total = {key: 0 for key in keys}
    rows = []
    for s in cfg.get('sessions', []):
        row = {key: 0 for key in keys}
        row.update({
            'session': s.get('id', ''),
            'channel': s.get('channel', ''),
            'model': s.get('model', ''),
            'prompt': s.get('prompt', ''),
        })
        for message in load_state(s.get('id', '')).get('messages', []):
            if message.get('role') != 'assistant':
                continue
            row['replies'] += 1
            meta = message.get('meta') if isinstance(message.get('meta'), dict) else {}
            if meta.get('ms') is not None:
                row['elapsed_ms'] += _usage_number(meta.get('ms'))
                row['timed_replies'] += 1
            usage = meta.get('usage')
            if isinstance(usage, dict) and usage:
                row['usage_replies'] += 1
                row['input_tokens'] += _usage_number(usage.get('in'))
                row['output_tokens'] += _usage_number(usage.get('out'))
                row['thinking_tokens'] += _usage_number(usage.get('think'))
            else:
                row['estimated_replies'] += 1
                content = str(message.get('content') or '')
                row['estimated_output_tokens'] += (len(content) + 1) // 2
        row['known_tokens'] = (row['input_tokens'] + row['output_tokens']
                               + row['thinking_tokens'])
        row['avg_ms'] = (round(row['elapsed_ms'] / row['timed_replies'])
                         if row['timed_replies'] else None)
        rows.append(row)
        for key in keys:
            total[key] += row[key]
    total['known_tokens'] = (total['input_tokens'] + total['output_tokens']
                             + total['thinking_tokens'])
    total['avg_ms'] = (round(total['elapsed_ms'] / total['timed_replies'])
                       if total['timed_replies'] else None)
    total['usage_coverage'] = (round(total['usage_replies'] * 100 / total['replies'], 1)
                               if total['replies'] else 0)
    return {'profile': cur_profile(cfg), 'summary': total, 'sessions': rows}

# ---------- API ----------

@app.get('/api/config')
def api_config_get():
    cfg = load_cfg()
    cfg['log_level'] = normalize_log_level(cfg.get('log_level'))
    return jsonify(cfg)

@app.post('/api/config')
def api_config_set():
    cfg = request.get_json()
    if not isinstance(cfg, dict):
        return jsonify({'ok': False, 'error': '配置必须是 JSON 对象'})
    for key in ('channels', 'prompts', 'sessions'):
        if key not in cfg:
            return jsonify({'ok': False, 'error': f'缺少 {key}'})
    cfg['log_level'] = normalize_log_level(cfg.get('log_level'))
    save_cfg(cfg)
    level = apply_log_level(cfg['log_level'])
    LOG.debug('config saved profile=%s channels=%d prompts=%d sessions=%d log_level=%s',
              cur_profile(cfg), len(cfg['channels']), len(cfg['prompts']),
              len(cfg['sessions']), level)
    return jsonify({'ok': True, 'log_level': level})

@app.get('/api/usage')
def api_usage():
    result = collect_usage(load_cfg())
    LOG.debug('usage profile=%s replies=%d coverage=%s%%',
              result['profile'], result['summary']['replies'],
              result['summary']['usage_coverage'])
    return jsonify(result)

@app.get('/api/about')
def api_about():
    cfg = load_cfg()
    return jsonify({
        'name': 'RP Arena',
        'version': APP_VERSION,
        'python': sys.version.split()[0],
        'profile': cur_profile(cfg),
        'log_level': logging.getLevelName(LOG.level),
        'local_only': True,
        'telemetry': False,
        'license': 'AGPL-3.0-only',
        'license_url': 'https://github.com/YatsukiRenka/rp-arena/blob/main/LICENSE',
        'copyright': 'Copyright (C) 2026 Yatsuki Renka',
        'repository': 'https://github.com/YatsukiRenka/rp-arena',
    })

@app.get('/api/profiles')
def api_profiles():
    cur = cur_profile()
    names = sorted(f[:-5] for f in os.listdir(PROF_DIR) if f.endswith('.json'))
    if cur not in names:
        names.insert(0, cur)
    return jsonify({'current': cur, 'list': names})

@app.post('/api/profiles')
def api_profiles_act():
    d = request.get_json()
    act, name = d.get('action'), safe_name(d.get('name'))
    cfg = load_cfg()
    cur = cur_profile(cfg)
    if act == 'save':      # 当前配置另存为 name 并切换过去
        cfg['profile'] = name
        save_cfg(cfg)
        snapshot(cfg)
        LOG.info(f'profile save-as {name}')
        return jsonify({'ok': True})
    if act == 'new':       # 新建:沿用渠道,清空提示词与卡片
        snapshot(cfg)
        new = {'profile': name, 'port': cfg.get('port', 7860), 'ui': cfg.get('ui', {}),
               'log_level': normalize_log_level(cfg.get('log_level')),
               'channels': cfg.get('channels', []), 'prompts': [], 'sessions': []}
        save_cfg(new)
        apply_log_level(new['log_level'])
        snapshot(new)
        LOG.info(f'profile new {name}')
        return jsonify({'ok': True})
    if act == 'load':
        if name == cur:
            return jsonify({'ok': True})
        p = prof_path(name)
        if not os.path.exists(p):
            return jsonify({'ok': False, 'error': f'方案 {name} 不存在'})
        snapshot(cfg)  # 切走前自动保存当前方案
        new = json.load(open(p, encoding='utf-8'))
        new['profile'] = name
        new['log_level'] = normalize_log_level(new.get('log_level'))
        save_cfg(new)
        apply_log_level(new['log_level'])
        LOG.info(f'profile load {name}')
        return jsonify({'ok': True})
    if act == 'del':
        if name == cur:
            return jsonify({'ok': False, 'error': '不能删除当前使用中的方案,先切换到其他方案'})
        p = prof_path(name)
        if os.path.exists(p):
            os.remove(p)
        LOG.info(f'profile del {name}(state/{name}/ 会话历史保留,如需请手动清理)')
        return jsonify({'ok': True})
    if act == 'rename':    # old -> name,配置快照与会话历史目录一并迁移
        old = safe_name(d.get('old'))
        if old != cur and not os.path.exists(prof_path(old)):
            return jsonify({'ok': False, 'error': f'方案 {old} 不存在'})
        if name == old:
            return jsonify({'ok': True})
        if name == cur or os.path.exists(prof_path(name)):
            return jsonify({'ok': False, 'error': f'方案 {name} 已存在'})
        pc = json.load(open(prof_path(old), encoding='utf-8')) if os.path.exists(prof_path(old)) else dict(cfg)
        pc['profile'] = name
        json.dump(pc, open(prof_path(name), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        if os.path.exists(prof_path(old)):
            os.remove(prof_path(old))
        sd_old, sd_new = os.path.join(STATE_DIR, old), os.path.join(STATE_DIR, name)
        if os.path.isdir(sd_old) and not os.path.exists(sd_new):
            os.replace(sd_old, sd_new)
        if old == cur:
            cfg['profile'] = name
            save_cfg(cfg)
        LOG.info(f'profile rename {old} -> {name}')
        return jsonify({'ok': True})
    return jsonify({'ok': False, 'error': 'unknown action'})

@app.get('/api/models')
def api_models():
    cfg = load_cfg()
    ch = by_id(cfg['channels'], request.args['channel'])
    return jsonify(list_models(ch))

@app.post('/api/test_model')
def api_test_model():
    d = request.get_json()
    cfg = load_cfg()
    ch = by_id(cfg['channels'], d['channel'])
    t0 = time.time()
    try:
        it = CALLERS[ch.get('type', 'openai')](ch, d['model'], {'max_tokens': 256},
                                               'You are a test.', [{'role': 'user', 'content': 'ping,回复pong即可'}], False)
        text = strip_think(''.join(c for c in it if isinstance(c, str)))
        latency = round(time.time() - t0, 1)
        LOG.info(f"test_model ch={d['channel']} model={d['model']} ok={bool(text)} {latency}s reply={text[:60]!r}")
        if not text:
            return jsonify({'ok': False, 'error': f'空回复({latency}s,token 可能全被思考消耗)'})
        return jsonify({'ok': True, 'latency': latency, 'reply': text[:60]})
    except Exception as e:
        LOG.warning(f"test_model ch={d['channel']} model={d['model']} err={str(e)[:300]}")
        return jsonify({'ok': False, 'error': str(e)[:300]})

@app.post('/api/preview')
def api_preview():
    """预览提示词档案拼装结果。接收未保存的档案对象;sample 模拟最近消息用于世界书触发。"""
    d = request.get_json()
    pr = d.get('prompt', {})
    sample = d.get('sample', '')
    msgs = [{'role': 'user', 'content': sample}] if sample else []
    try:
        system = build_system(pr, msgs)
        return jsonify({'ok': True, 'system': system, 'chars': len(system)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:300]})

@app.get('/api/file')
def api_file_get():
    p = os.path.realpath(os.path.join(HERE, request.args['path']))
    if not p.startswith(HERE):
        return jsonify({'ok': False, 'error': 'path out of scope'})
    if not os.path.exists(p):
        return jsonify({'ok': True, 'content': ''})
    return jsonify({'ok': True, 'content': open(p, encoding='utf-8').read()})

@app.post('/api/file')
def api_file_put():
    d = request.get_json()
    p = os.path.realpath(os.path.join(HERE, d['path']))
    if not p.startswith(HERE):
        return jsonify({'ok': False, 'error': 'path out of scope'})
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf-8').write(d['content'])
    return jsonify({'ok': True})

@app.get('/api/sessions')
def api_sessions():
    cfg = load_cfg()
    out = []
    for s in cfg['sessions']:
        st = load_state(s['id'])
        out.append({**s, 'messages': st['messages']})
    return jsonify(out)

@app.post('/api/send')
def api_send():
    d = request.get_json()
    sid, text = d['id'], d['text'].strip()

    def ev(obj):
        return 'data: ' + json.dumps(obj, ensure_ascii=False) + '\n\n'

    try:
        cfg = load_cfg()
        s = by_id(cfg['sessions'], sid)
        ch = by_id(cfg['channels'], s['channel'])
        pr = by_id(cfg['prompts'], s['prompt'])
    except KeyError as e:  # 渠道/提示词被改名或删除后,卡片引用悬空
        LOG.error(f'send sid={sid} 配置引用失效: {e}')
        return Response(ev({'t': 'e', 'error': f'配置引用失效:找不到 {e},请在卡片上重新选择渠道/提示词'}),
                        mimetype='text/event-stream')
    params = s.get('params', {})
    stream = params.get('stream', True)

    def generate():
        if not text:
            yield ev({'t': 'e', 'error': 'empty input'})
            return
        lock = LOCKS.setdefault(sid, threading.Lock())
        with lock:
            t0 = time.time()
            LOG.info(f"send sid={sid} ch={s['channel']} model={s['model']} prompt={s['prompt']} "
                     f"stream={stream} in={len(text)}ch")
            st = load_state(sid)
            msgs = st['messages'] + [{'role': 'user', 'content': text}]
            system = build_system(pr, msgs)
            api_msgs = [{'role': m['role'], 'content': m['content']} for m in msgs]  # 去掉 meta 等私有字段再外发
            acc, err, usage, first_ms = '', None, None, None
            for attempt in range(3):
                try:
                    acc = ''
                    for chunk in CALLERS[ch.get('type', 'openai')](ch, s['model'], params, system, api_msgs, stream):
                        if isinstance(chunk, dict):  # 调用器末尾透传的 usage 统计
                            usage = chunk.get('usage') or usage
                            continue
                        if first_ms is None:
                            first_ms = round((time.time() - t0) * 1000)
                        acc += chunk
                        yield ev({'t': 'd', 'text': chunk})
                    err = None
                    break
                except Exception as e:
                    err = str(e)[:300]
                    LOG.warning(f'send sid={sid} attempt={attempt + 1} err={err}')
                    yield ev({'t': 'retry', 'n': attempt + 1, 'error': err})
                    time.sleep(3 * (attempt + 1))
            acc = strip_think(acc)
            if err or not acc:
                LOG.error(f'send sid={sid} FAILED err={err or "空回复"}')
                yield ev({'t': 'e', 'error': err or '空回复'})
                return
            meta = {'ms': round((time.time() - t0) * 1000), 'first_ms': first_ms}
            if usage:
                meta['usage'] = usage
            st['messages'] = msgs + [{'role': 'assistant', 'content': acc, 'meta': meta}]
            save_state(sid, st)
            LOG.info(f'send sid={sid} done {round(time.time() - t0, 1)}s out={len(acc)}ch usage={usage}')
            yield ev({'t': 'done'})

    return Response(generate(), mimetype='text/event-stream',
                    headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

@app.post('/api/undo')
def api_undo():
    sid = request.get_json()['id']
    st = load_state(sid)
    while st['messages'] and st['messages'][-1]['role'] == 'assistant':
        st['messages'].pop()
    if st['messages']:
        st['messages'].pop()
    save_state(sid, st)
    return jsonify({'ok': True})

@app.post('/api/reset')
def api_reset():
    save_state(request.get_json()['id'], {'messages': []})
    return jsonify({'ok': True})

@app.post('/api/export')
def api_export():
    cfg = load_cfg()
    ts = time.strftime('%Y%m%d-%H%M%S')
    out_dir = os.path.join(EXPORT_DIR, ts)
    os.makedirs(out_dir, exist_ok=True)

    def candidate_label(index):
        """0 -> A, 25 -> Z, 26 -> AA。"""
        label = ''
        n = index + 1
        while n:
            n, rem = divmod(n - 1, 26)
            label = chr(65 + rem) + label
        return label

    def md_cell(value):
        """把配置值安全放进 Markdown 表格单元格。"""
        return str(value or '').replace('|', r'\|').replace('\r', '').replace('\n', '<br>')

    # 同一渠道、同一模型视为一个提示词对照组;每个候选保留完整多轮上下文。
    groups = {}
    for s in cfg['sessions']:
        st = load_state(s['id'])
        messages = st.get('messages', [])
        item = {
            'session': s,
            'messages': messages,
            'rounds': sum(1 for m in messages if m.get('role') == 'user'),
        }
        groups.setdefault((s.get('channel', ''), s.get('model', '')), []).append(item)

    group_list = list(groups.values())
    review_path = os.path.join(out_dir, 'review.md')
    mapping = []
    with open(review_path, 'w', encoding='utf-8') as f:
        f.write('# RP Arena 合并评审\n\n')
        f.write(f'> 导出时间:{time.strftime("%Y-%m-%d %H:%M:%S")} · '
                f'{len(cfg["sessions"])} 个会话 · {len(group_list)} 个对照组\n\n')
        f.write('## 使用说明\n\n')
        f.write('- 每个 `REVIEW_BLOCK` 是独立评审单元,候选均保留完整多轮对话。\n')
        f.write('- 建议 AI 每次只读取一个评审块;有多个候选时交换候选顺序复评一次。\n')
        f.write('- 候选身份统一放在文末,完成盲评后再展开查看。\n')
        f.write('- 评分建议采用 1–10 分,并在“证据/备注”中引用具体轮次。\n\n')
        f.write('## 对照组索引\n\n')
        f.write('| 对照组 | 候选数 | 最大轮数 | 跳转 |\n')
        f.write('|---|---:|---:|---|\n')
        for gi, items in enumerate(group_list, 1):
            max_rounds = max((item['rounds'] for item in items), default=0)
            f.write(f'| G{gi:02d} | {len(items)} | {max_rounds} | [打开](#group-{gi:02d}) |\n')
        if not group_list:
            f.write('| — | 0 | 0 | — |\n')
        f.write('\n')

        for gi, items in enumerate(group_list, 1):
            gid = f'G{gi:02d}'
            f.write(f'<a id="group-{gi:02d}"></a>\n')
            f.write(f'<!-- REVIEW_BLOCK_START group={gid} -->\n')
            f.write(f'## 对照组 {gid}\n\n')
            for ci, item in enumerate(items):
                label = candidate_label(ci)
                s = item['session']
                mapping.append((gid, label, s, item['rounds']))
                f.write(f'### 候选 {label}\n\n')
                if not item['messages']:
                    f.write('（暂无对话）\n\n')
                    continue
                rnd = 0
                for m in item['messages']:
                    if m.get('role') == 'user':
                        rnd += 1
                        f.write(f'#### R{rnd} 玩家\n\n{m.get("content", "")}\n\n')
                    else:
                        lines = len([line for line in m.get('content', '').splitlines()
                                     if line.strip().startswith('**')])
                        f.write(f'#### R{rnd} AI({lines}行)\n\n{m.get("content", "")}\n\n')
            f.write('### 本组评分\n\n')
            f.write('| 候选 | 人设一致性 | 文风 | 互动感 | 剧情推进 | 长程稳定性 | 总分 | 证据/备注 |\n')
            f.write('|---|---:|---:|---:|---:|---:|---:|---|\n')
            for ci in range(len(items)):
                f.write(f'| {candidate_label(ci)} |  |  |  |  |  |  |  |\n')
            f.write('\n**本组结论:**\n\n')
            f.write('<!-- REVIEW_BLOCK_END -->\n\n')

        f.write('## 总体结论\n\n')
        f.write('| 对照组 | 优胜候选 | 置信度 | 结论/证据 |\n')
        f.write('|---|---|---|---|\n')
        for gi in range(1, len(group_list) + 1):
            f.write(f'| G{gi:02d} |  |  |  |\n')
        if not group_list:
            f.write('| — |  |  |  |\n')
        f.write('\n')

        f.write('<details>\n<summary>身份映射（完成盲评后查看）</summary>\n\n')
        f.write('| 对照组 | 候选 | 会话 | 渠道 | 模型 | 提示词 | 轮数 |\n')
        f.write('|---|---|---|---|---|---|---:|\n')
        for gid, label, s, rounds in mapping:
            f.write(f'| {gid} | {label} | {md_cell(s.get("id"))} | '
                    f'{md_cell(s.get("channel"))} | {md_cell(s.get("model"))} | '
                    f'{md_cell(s.get("prompt"))} | {rounds} |\n')
        f.write('\n</details>\n')

    # CSV 保留原有列顺序,末尾追加对照组/候选标签,便于表格汇总。
    with open(os.path.join(out_dir, 'scores.csv'), 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['session', 'channel', 'model', 'prompt', 'rounds',
                         'score', 'notes', 'group', 'candidate'])
        for gid, label, s, rounds in mapping:
            writer.writerow([s.get('id', ''), s.get('channel', ''), s.get('model', ''),
                             s.get('prompt', ''), rounds, '', '', gid, label])
    return jsonify({'ok': True, 'dir': out_dir, 'file': review_path,
                    'sessions': len(cfg['sessions']), 'groups': len(group_list)})

@app.get('/')
def index():
    return Response(open(os.path.join(HERE, 'ui.html'), encoding='utf-8').read(), mimetype='text/html')

if __name__ == '__main__':
    if not os.path.exists(CFG_PATH):
        example = os.path.join(HERE, 'config.example.json')
        if os.path.exists(example):
            save_cfg(json.load(open(example, encoding='utf-8')))
            print(f'未找到 {CFG_PATH},已从 config.example.json 复制,请在设置页填入 key')
    cfg = load_cfg()
    cfg['log_level'] = apply_log_level(cfg.get('log_level'))
    migrate_flat_state()
    app.run(host='127.0.0.1', port=int(cfg.get('port', 7860)), threaded=True)
