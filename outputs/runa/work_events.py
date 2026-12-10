"""Follow local Codex tool lifetimes. No chat text or tool data is saved."""

import ast
import ctypes
from collections import deque
from datetime import datetime
from functools import lru_cache
import tomllib
import json
import os
from pathlib import Path
import re
import select
import shlex
import struct
import subprocess
import sqlite3
import threading
import time
import warnings
from urllib.parse import unquote, urlsplit


# GJS is shipped by the GNOME desktop. Reflect.parse builds an AST without
# executing the contents of the Codex cell. Only actual tool-call nodes count.
_JS_CALLS = """
const data = imports.gi.GLib.file_get_contents('/dev/stdin')[1];
const source = new TextDecoder().decode(data);
const tree = Reflect.parse('async function cell(){\\n' + source + '\\n}', {loc:false});
const calls = [];
const stack = [...tree.body[0].body.body].reverse();
while (stack.length) {
    const node = stack.pop();
    if (!node || typeof node !== 'object') continue;
    // Conditional paths and deferred callbacks use the resolved item event.
    if (/Function|Class|^(If|Switch|While|For|Try|Catch|Conditional)/.test(node.type || '')) continue;
    if (node.type === 'LogicalExpression') { stack.push(node.left); continue; }
    const fn = node.callee;
    if (node.type === 'CallExpression' && fn?.object?.name === 'tools') {
        const name = fn.computed ? fn.property?.value : fn.property?.name;
        if (typeof name === 'string') {
            let cmd = null, cwd = null;
            if (name === 'exec_command') {
                const props = node.arguments[0]?.properties || [];
                const arg = props.find(p => (p.key?.name || p.key?.value) === 'cmd')?.value;
                cwd = props.find(p => (p.key?.name || p.key?.value) === 'workdir')?.value?.value;
                if (arg?.type === 'Literal' && typeof arg.value === 'string') cmd = arg.value;
                if (arg?.type === 'TemplateLiteral')
                    cmd = arg.elements.map(e => e.type === 'Literal' ? e.value : '$DYNAMIC').join('');
            }
            if (name === 'apply_patch') {
                const patch = node.arguments[0]?.value;
                if (typeof patch === 'string') cmd = Array.from(patch.matchAll(/^\\*\\*\\* (?:Update|Add|Delete) File: (.+)$/gm), m => m[1]);
            }
            if (name === 'view_image' || name === 'web__run') {
                const props = node.arguments[0]?.properties || [];
                const field = (properties, key) => properties.find(p => (p.key?.name || p.key?.value) === key)?.value;
                const arg = name === 'view_image' ? field(props, 'path')
                    : field(field(props, 'search_query')?.elements?.[0]?.properties || [], 'q');
                if (typeof arg?.value === 'string') cmd = arg.value;
            }
            calls.push([name,cmd,cwd]);
        }
    }
    for (const child of Object.values(node).reverse()) if (child && typeof child === 'object') stack.push(child);
}
print(JSON.stringify(calls));
"""
_CODE_SUFFIX = re.compile(r'\.(?:[cm]?[jt]sx?|pyi?|go|rs|rb|sh|bash|zsh|swift|kt|kts|java|cs|cpp|cc|cxx|c|h|hpp|css|scss|less|html?|vue|svelte|sql|lua|php|dart|gd|glsl|vert|frag|json|ya?ml|toml|xml)$', re.I)
_MAY_WRITE = re.compile(r'apply_patch|write_(?:text|bytes)|\btee\b|\bsed\b|\bopen\s*\(|>')
_TOOL = {
    'web__run': 'research', 'apply_patch': 'code', 'mcp__cua_repl__js': 'computer',
    'image_gen__imagegen': 'paint', 'view_image': 'inspect_image',
}


def _code_path(value):
    return bool(_CODE_SUFFIX.search(value.strip("'\"")))


def _python_edit(source):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', SyntaxWarning)
            tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    # Match the actual path expression (or its local assignment), excluding
    # code-like examples inside document strings, patch bodies and comments.
    assignments = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0],ast.Name):
            assignments.setdefault(node.targets[0].id, []).append(node)

    def code_path(expr, depth=0):
        if depth>5 or expr is None:return None
        if isinstance(expr,ast.Constant) and isinstance(expr.value,str):
            return expr.value if _code_path(expr.value) else None
        if isinstance(expr,ast.Name):
            prior=(n for n in assignments.get(expr.id,()) if n.lineno<expr.lineno)
            bound=max(prior,key=lambda n:n.lineno,default=None)
            return code_path(bound.value,depth+1) if bound else None
        if isinstance(expr,ast.BinOp):
            # A path joined with / has a literal basename; concatenation may only provide a suffix.
            leaf=code_path(expr.right,depth+1)
            return leaf if isinstance(expr.op,ast.Div) else (True if leaf else None)
        if isinstance(expr,ast.JoinedStr) and expr.values:
            return True if code_path(expr.values[-1],depth+1) else None
        if isinstance(expr,ast.Call) and expr.args:
            leaf=code_path(expr.args[-1],depth+1)
            return leaf if isinstance(expr.func,ast.Name) and expr.func.id=='Path' else (True if leaf else None)
        return None

    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        if isinstance(call.func, ast.Attribute):
            if call.func.attr in ('write_text', 'write_bytes'):
                path=code_path(call.func.value)
                if path:return _file_caption('Editing',path) or 'Editing code'
        if isinstance(call.func, ast.Name) and call.func.id == 'open' and call.args:
            mode = (call.args[1] if len(call.args) > 1 else
                    next((k.value for k in call.keywords if k.arg == 'mode'), None))
            if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
                if any(c in mode.value for c in 'wax+'):
                    path=code_path(call.args[0])
                    if path:return _file_caption('Editing',path) or 'Editing code'
    return None


def _shell_edit(command):
    if not isinstance(command, str) or not _MAY_WRITE.search(command):
        return None
    lines = iter(command.splitlines())
    for line in lines:
        lexer = shlex.shlex(line, posix=False, punctuation_chars=True)
        lexer.whitespace_split = True
        try:
            words = list(lexer)
        except ValueError:
            # An unterminated quoted string can span several lines. Its
            # contents cannot be safely interpreted as separate commands.
            return None
        segments = [[]]
        for word in words:
            if word in (';', '&&', '||', '|', '&'):
                segments.append([])
            else:
                segments[-1].append(word)
        for args in filter(None, segments):
            name = Path(args[0].strip("'\"")).name
            if name == 'apply_patch':
                return 'Editing code'
            if name == 'tee':
                for word in args[1:]:
                    if _code_path(word):return _file_caption('Editing',word.strip("'\"")) or 'Editing code'
            if name == 'sed' and any(a.startswith('-i') for a in args[1:]) and _code_path(args[-1]):
                return _file_caption('Editing', args[-1].strip("'\"")) or 'Editing code'
            for i, word in enumerate(args[:-1]):
                if word in ('>', '>>') and _code_path(args[i + 1]):
                    return _file_caption('Editing', args[i+1].strip("'\"")) or 'Editing code'
                if word in ('<<', '<<-'):
                    delimiter = args[i + 1].strip("'\"")
                    body = []
                    for content in lines:
                        if content.lstrip('\t') == delimiter:
                            break
                        body.append(content)
                    if re.fullmatch(r'python[\d.]*', name):
                        edit=_python_edit('\n'.join(body))
                        if edit:return edit
            if re.fullmatch(r'python[\d.]*', name) and '-c' in args:
                i = args.index('-c') + 1
                if i < len(args):
                    edit=_python_edit(args[i].strip("'\""))
                    if edit:return edit
    return None


def _wrapped_activity(source, already_coding, default_cwd=None):
    if not isinstance(source, str) or len(source) > 2_000_000:
        return set(), [], {}
    if not (any(name in source for name in _TOOL) or
            'exec_command' in source):
        return set(), [], {}
    try:
        result = subprocess.run(['/usr/bin/gjs', '-c', _JS_CALLS], input=source, text=True,
                                capture_output=True, timeout=1.5, check=True)
        calls = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return set(), [], {}
    kinds = set()
    captions = []
    details = {}
    for name, command, cwd in calls:
        if name in _TOOL:
            kinds.add(_TOOL[name])
            if name == 'view_image' and (detail := _side_detail('inspect_image', {'path': command})):
                details['inspect_image'] = detail
            elif name == 'web__run' and command:
                details['research'] = {'query': command[:120]}
            if name == 'apply_patch':
                captions.extend(_file_actions('Editing',command or []) or ['Editing code'])
        elif name == 'exec_command':
            if not isinstance(command, str):
                kinds.add('code')
                continue
            action = _shell_caption(command, already_coding)
            if action:
                kinds.add('code')
                captions.extend(_caption_batch(action,['sh','-c',command],cwd or default_cwd))
    return kinds, captions, details


_CALL_TYPE = re.compile(rb'^\{"timestamp":"[^"]+",(?:"ordinal":\d+,)?"type":"(response_item|event_msg)","payload":\{"type":"([^"]+)"')
_CALL_ID = re.compile(rb'"call_id":"([\w:.-]+)"')
_CELL_OUTPUT = re.compile(rb'"output":"Script running with cell ID ([\w:.-]+)\\n')
_ITEM = re.compile(rb'"item":\{"type":"(CommandExecution|FileChange|McpToolCall|Extension|ImageView|ImageGeneration)",'
                   rb'(?:"kind":"([\w.]+)",)?"id":"([\w:.-]+)",')
_COMMAND = re.compile(rb'"process_id":(?:null|"[^"]*"),"command":')
_MAX_LINE = 2_100_000


def _completed_kind(line, match):
    typ, subtype, _ = match.groups()
    if typ == b'Extension' and subtype == b'web.search':
        return 'research'
    if typ == b'ImageView':
        return 'inspect_image'
    if typ == b'ImageGeneration' or (typ == b'Extension' and subtype == b'image_gen.generation'):
        return 'paint'
    if typ == b'FileChange':
        return 'code'
    if typ == b'McpToolCall' and line.startswith(b'"server":"cua_repl","tool":"js",', match.end()):
        return 'computer'
    return None


def _source(url):
    if not isinstance(url, str) or len(url) > 4096:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme in ('http', 'https') and parts.hostname:
            return {'url': url.partition('#')[0], 'domain': parts.hostname.removeprefix('www.')}
    except ValueError:
        pass
    return None


def _side_detail(kind, item, completed=True):
    if kind == 'research':
        action = item.get('action') or {}
        if not isinstance(action, dict):
            return {}
        step = action.get('type')
        raw = item.get('results')
        hits = [r for r in raw if isinstance(r, dict) and r.get('type') == 'text_result'] if isinstance(raw, list) else []
        if step == 'search':
            query = action.get('query') or item.get('query') or ''
            detail = {'stage': 'query', 'query': query[:120] if isinstance(query, str) else ''}
            if completed and isinstance(raw, list):
                rows = []
                for hit in hits:
                    source = _source(hit.get('url'))
                    if source and all(row['url'] != source['url'] for row in rows):
                        rows.append(source)
                    if len(rows) == 24:
                        break
                detail.update(stage='results', rows=rows)
            return detail
        if step not in ('openPage', 'findInPage'):
            return {}
        source = _source(action.get('url')) or next((v for hit in hits if (v := _source(hit.get('url')))), None)
        if not source:
            return {}
        if step == 'openPage':
            return {'stage': 'open', **source}
        pattern = str(action.get('pattern') or '')[:120]
        matched = bool(pattern) and any(pattern.casefold() in snippet.casefold() and
                  not re.search(r'no (matching text|matches|results) found', snippet, re.I)
                  for hit in hits if _source(hit.get('url')) == source
                  for snippet in [str(hit.get('snippet') or '')])
        return {'stage': 'find', **source, 'pattern': pattern, 'matched': matched}
    path = item.get('path') or item.get('savedPath') or item.get('saved_path')
    # ImageView reports a file URI even for a plain local path in the original
    # tool call. Decode once, without interpreting '+' or '%' in raw paths.
    if not isinstance(path, str):
        return {}
    if path.lower().startswith('file:'):
        try:
            uri = urlsplit(path)
            if uri.netloc.lower() not in ('', 'localhost') or uri.query or uri.fragment:
                return {}
            path = unquote(uri.path, errors='strict')
        except ValueError:
            return {}
    return {'path': path} if '\0' not in path and Path(path).is_absolute() else {}


def _command_words(argv):
    """Resolve one executable and literal arguments without interpreting shell syntax."""
    if not isinstance(argv, list) or not argv or not all(isinstance(s, str) for s in argv):
        return []
    if len(argv) >= 3 and argv[-2] in ('-c', '-lc') and Path(argv[0]).name in ('sh','bash','dash','zsh'):
        command = argv[-1]
        if any(c in command for c in ('\n', '|', ';', '&', '>', '<', '`', '$', '(', ')', '#')):
            return []
        try:
            argv = shlex.split(command)
        except ValueError:
            return []
    while argv and re.fullmatch(r'[A-Za-z_]\w*=.*', argv[0]):
        argv = argv[1:]
    return argv


def _file_caption(action, path):
    if not isinstance(path, str):
        return None
    name = Path(path).name
    if not re.fullmatch(r'[\w. -]{1,120}', name):
        return None
    return f'{action} · {name}'


@lru_cache(maxsize=128)
def _session_cwd(rollout):
    # The metadata prefix contains cwd before the potentially large instruction text.
    try:
        with rollout.open('rb') as stream:
            prefix=stream.readline(16384)
        if b'"session_meta"' in prefix:
            match=re.search(rb'"cwd"\s*:\s*("(?:[^"\\]|\\.)*")',prefix)
            if match:return json.loads(match[1])
    except (OSError,ValueError):
        pass
    return None


def _project_name(cwd):
    if not isinstance(cwd,str) or not Path(cwd).is_absolute():return None
    directory=Path(cwd)
    for folder in (directory,*directory.parents):
        if folder in (Path.home(),Path('/')):break
        for manifest,section in [('package.json',None),('pyproject.toml','project'),('Cargo.toml','package')]:
            path=folder/manifest
            if not path.is_file():continue
            try:
                with path.open('rb') as stream:
                    data=stream.read(65537)
                if len(data)<=65536:
                    doc=json.loads(data) if section is None else tomllib.loads(data.decode()).get(section,{})
                    name=doc.get('name') if isinstance(doc,dict) else None
                    if isinstance(name,str) and name.isprintable() and 0<len(name)<=120:return name
            except (OSError,ValueError,TypeError):
                pass
            return folder.name
        if (folder/'runa-desktop.service').is_file():return 'Runa'
        if (folder/'.git').exists():return folder.name
    return directory.name if directory not in (Path('/tmp'),Path.home()) else None


def _scoped_caption(caption,cwd):
    if caption in ('Searching code','Reviewing changes','Building project','Running tests','Finding files'):
        project=_project_name(cwd)
        if project:return f'{caption} · {project}'
    return caption


def _file_actions(action,paths):
    return [label for path in paths if (label:=_file_caption(action,path))]


def _command_caption(argv, already_coding):
    """Choose a display label without running shell syntax or exposing arguments."""
    if not isinstance(argv,list) or not argv or not all(isinstance(a,str) for a in argv):
        return None
    if len(argv)>=3 and Path(argv[0]).name in ('sh','bash','dash','zsh') and argv[-2] in ('-c','-lc'):
        # A pipe at the end of a file search is usually a pager. Never label
        # its output as another operation, or parse lines of a here-document.
        first=argv[-1].strip().partition('\n')[0]
        if not first:return None
        try:
            lexer=shlex.shlex(first,posix=True,punctuation_chars=True)
            lexer.whitespace_split=True
            words=[]
            for word in lexer:
                if word in (';', '&&', '||', '|', '&', '>', '>>', '<', '<<', '<<-'):
                    if word in (';', '&&') and words and words[0] in ('cd','pushd','export','set'):
                        words=[]
                        continue
                    break
                words.append(word)
            argv=words
        except ValueError:
            return 'Running command'
    words=_command_words(argv)
    if not words:return 'Running command'
    if _runs_tests(words):return 'Running tests'
    program,args=Path(words[0]).name,words[1:]
    if program in ('rg','grep','egrep','ripgrep','ag','ack','git') and (program!='git' or args[:1]==['grep']):
        if '--files' in args:return 'Finding files'
        # Limit named targets to unambiguous searches. An option value
        # or a query can itself look like a Python or JavaScript filename.
        return (_file_caption('Searching',args[-1]) if len(args)==2 and not args[0].startswith('-')
                and _code_path(args[-1]) else None) or 'Searching code'
    if program in ('ls','find','fd','fdfind','tree','locate','dir','du','stat','pwd'):
        return 'Finding files'
    if program in ('cat','sed','head','tail','less','more','bat','nl','wc','awk','cut','sort','readlink'):
        if program=='sed' and any(a.startswith('-i') for a in args):return 'Editing code'
        files=[a for a in args if not a.startswith('-') and (_code_path(a) or a.endswith(('.md','.txt','.rst','.csv','.log')))]
        return (_file_caption('Reading',files[-1]) if files else None) or 'Reading file'
    if program=='git' and args[:1] in (['status'],['log'],['show'],['branch']):
        return 'Reviewing changes'
    if re.fullmatch(r'python[\d.]*',program):return 'Running Python'
    if program in ('make','cmake','ninja','msbuild'):return 'Building project'
    if program in ('pip','pip3','npm','pnpm','yarn','uv') and 'install' in args[:2]:
        return 'Installing packages'
    if program == 'git' and args[:1] == ['diff']:
        return (_file_caption('Reviewing changes',args[-1]) if len(args)>1 and _code_path(args[-1]) else None) or 'Reviewing changes'
    if (program in ('npm', 'pnpm', 'yarn') and args[:2] == ['run', 'build']
            or program in ('cargo', 'go', 'dotnet') and args[:1] == ['build']):
        return 'Building project'
    return 'Running command'


def _shell_caption(command, already_coding):
    if _shell_tests(command):
        return 'Running tests'
    edit=_shell_edit(command)
    if edit:return edit
    return _command_caption(['sh', '-c', command], already_coding)


def _caption_batch(caption,argv,cwd):
    words=_command_words(argv)
    if caption and words:
        if Path(words[0]).name=='cat' and caption.startswith('Reading'):
            files=_file_actions('Reading',[arg for arg in words[1:] if not arg.startswith('-') and (_code_path(arg) or arg.endswith(('.md','.txt','.rst','.csv','.log')))])
            if files:return files
        if caption=='Running tests':
            files=_file_actions('Testing',[arg.split('::')[0] for arg in words[1:]
                                if not arg.startswith('-') and _code_path(arg.split('::')[0])])
            if files:return files
            if cwd and '-s' in words and 'discover' in words:
                pos=words.index('-s')+1
                if pos<len(words) and not words[pos].startswith('-'):
                    cwd=str(Path(cwd)/words[pos])
    return [_scoped_caption(caption,cwd)] if caption else []


def _desktop_target(argv):
    """X11 mousemove uses screen coordinates unless a window/screen is supplied."""
    words = _command_words(argv)
    if len(words) < 4 or Path(words[0]).name != 'xdotool' or words[1] != 'mousemove':
        return None
    args = words[2:]
    if args[:1] == ['--sync']:
        args = args[1:]
    if len(args) < 2 or not all(re.fullmatch(r'-?\d{1,7}', arg) for arg in args[:2]):
        return None
    return tuple(map(int,args[:2]))


def _runs_tests(argv):
    argv = _command_words(argv)
    if argv[:2] == ['uv', 'run']:
        argv = argv[2:]
    if not argv:
        return False
    runner, args = Path(argv[0]).name, argv[1:]
    if any(arg in ('--help','-h','--version','-V','--collect-only','--co','--list',
                   '--listTests','--passWithNoTests','--no-run','--show-only','--count') for arg in args):
        return False
    if re.fullmatch(r'python[0-9.]*', runner):
        return args[:2] in (['-m','unittest'], ['-m','pytest'])
    if runner in ('pytest','py.test','ctest','jest'):
        return True
    if runner in ('npx','pnpm','yarn') and args[:1] in (['jest'],['vitest']):
        return _runs_tests(args)
    if runner == 'vitest':
        return args[:1] == ['run']
    if runner == 'node':
        return '--test' in args
    if runner in ('npm','pnpm','yarn','cargo','go','dotnet'):
        return args[:1] == ['test'] or (runner in ('npm','pnpm','yarn') and
                len(args) > 1 and args[0] == 'run' and re.fullmatch(r'test(?::[\w.-]+)?',args[1]) is not None)
    return False


# Require a positive runner summary. An empty suite, a skipped shell script or
# an npm "test" script that only prints a greeting may all exit successfully.
_PASS_SUMMARY = re.compile(
    r'(?:\b[1-9]\d*\s+(?:tests?\s+)?passed\b|'
    r'^(?:[#ℹ]\s*)?pass(?:ed)?\s*[:=]?\s*[1-9]\d*\b|'
    r'^ok\s+\S+\s+(?:[\d.]+s|\(cached\))\s*$|'
    r'100% tests passed, 0 tests failed out of [1-9]\d*)', re.I | re.M)


def _shell_tests(command):
    return isinstance(command, str) and _runs_tests(['sh', '-c', command])


def _passed(output):
    summary = str(output or '')[-24000:]
    ran = re.search(r'^Ran (\d+) tests? in [^\n]+\s+OK(?: \(([^)]*)\))?\s*$', summary, re.M)
    if ran:
        skipped = sum(int(n) for n in re.findall(r'(?:skipped|expected failures)=(\d+)', ran[2] or ''))
        return int(ran[1]) > skipped
    return bool(_PASS_SUMMARY.search(summary))


def _search_outcome(item):
    action = item.get('action')
    if not isinstance(action, dict) or action.get('type') != 'search' or item.get('status') in (
            'failed','cancelled','canceled','interrupted','aborted') or item.get('error'):
        return None
    results = item.get('results')
    if not isinstance(results, list):
        return None
    if not results:
        return 'empty'
    if any(isinstance(r, dict) and r.get('type') == 'text_result' and r.get('url')
           for r in results):
        return 'found'
    return None


class _TestRuns:
    """A closed Codex turn is a group boundary even when commands finish out of order."""
    def __init__(self, callback):
        self.callback = callback
        self.groups = {}
        self.closed = deque(maxlen=256)

    def observe(self, path, turn, item, completed):
        key = (path, turn)
        if not turn or key in self.closed or not _runs_tests(item.get('command')):
            return
        ident = item.get('id')
        if not ident:
            return
        group = self.groups.setdefault(key, {})
        if not completed:
            group.setdefault(ident, 'running')
            return
        status, code = item.get('status'), item.get('exit_code')
        if status in ('cancelled', 'canceled', 'aborted', 'interrupted') or code in (-2, -15, 130, 143):
            outcome = 'cancelled'
        elif status == 'failed' or (type(code) is int and code != 0):
            outcome = 'failure'
        elif (type(code) is int and code == 0 and status in ('completed','success') and
              _passed(item.get('aggregated_output'))):
            outcome = 'success'
        else:
            outcome = 'unknown'
        group[ident] = outcome

    def discard(self, path):
        for key in list(self.groups):
            if path is None or key[0] == path:
                del self.groups[key]

    def close(self, path, turn, aborted):
        key = (path, turn)
        group = self.groups.pop(key, {})
        if not group or key in self.closed:
            return
        self.closed.append(key)
        if aborted:
            self.callback('test_result', f'{path.stem}/{turn}/tests', False, 'cancelled')
            return
        outcomes = set(group.values())
        if 'running' in outcomes:
            outcomes.add('unknown')
        outcome = next(s for s in ('failure','cancelled','unknown','success') if s in outcomes)
        self.callback('test_result', f'{path.stem}/{turn}/tests', False, outcome)


class _Lifetimes:
    def __init__(self, callback):
        self.callback = callback
        self.active = {}
        self.cells = {}
        self.waits = {}
        self.targets = {}
        self.turns = {}
        self.ended_turns = deque(maxlen=256)
        self.tests = _TestRuns(callback)
        self.coding = {}
        self.reading = {}
        self.search_results = {}
        self.last_batch = {}

    def coding_action(self, path, caption=None):
        token = f'{path.stem}/{self.turns.get(path) or "current"}/typing'
        labels=caption if isinstance(caption,list) else [caption or 'Coding']
        if path not in self.coding or (caption and self.last_batch.get(path)!=(token,labels)):
            for label in labels:self.callback('code_turn',token,True,label)
            self.last_batch[path]=(token,labels)
        self.coding[path] = token

    def close_coding(self, path):
        for owner in list(self.coding):
            if path is None or owner == path:
                self.callback('code_turn', self.coding.pop(owner), False, None)
                self.last_batch.pop(owner,None)


    def close_reading(self, path):
        for owner in list(self.reading):
            if path is None or owner == path:
                self.search_results.pop(owner,None)
                self.callback('research_turn', self.reading.pop(owner), False, None)

    def begin(self, path, call, kinds, target=None):
        key = (path, call)
        if kinds and key not in self.active:
            if kinds-{'research','think'}:
                self.close_reading(path)
            elif 'research' in kinds and path not in self.coding:
                token=f'{path.stem}/{self.turns.get(path) or "current"}/reading'
                self.reading[path]=token
                self.callback('research_turn',token,True,None)
            if 'code' in kinds:
                self.coding_action(path)
            self.active[key] = (set(kinds), time.monotonic())
            if target is not None:
                self.targets[key] = target
            for kind in sorted(kinds):
                self.callback(kind, f'{path.stem}/{call}/{kind}', True, target if kind == 'computer' else None)

    def end(self, key):
        kinds, _ = self.active.pop(key, ((), 0))
        target = self.targets.pop(key, None)
        for kind in sorted(kinds):
            self.callback(kind, f'{key[0].stem}/{key[1]}/{kind}', False, target if kind == 'computer' else None)
        for table in (self.cells, self.waits):
            for alias, original in list(table.items()):
                if original == key:
                    table.pop(alias, None)

    def clear(self, path=None):
        self.tests.discard(path)
        if path is None:
            self.turns.clear()
        else:
            self.turns.pop(path, None)
        self.clear_calls(path)

    def clear_calls(self, path):
        for key in list(self.active):
            if path is None or key[0] == path:
                self.end(key)
        self.close_coding(path)
        self.close_reading(path)

    def record(self, path, line, tail=None):
        header = line[:1200]
        match = _CALL_TYPE.match(header)
        if not match:
            return
        typ = match[2]
        if typ in (b'task_complete', b'turn_aborted', b'task_started'):
            match_turn = re.search(rb'"turn_id":"([\w.-]+)"', header)
            turn = match_turn[1].decode() if match_turn else None
            if typ == b'task_started':
                if self.turns.get(path) != turn:
                    self.clear(path)
                    self.turns[path] = turn
            else:
                self.ended_turns.append((path, turn))
                self.tests.close(path, turn, typ == b'turn_aborted')
                if self.turns.get(path) in (None, turn):
                    result=self.search_results.pop(path,None)
                    if result and typ==b'task_complete':
                        self.callback('search_result',*result)
                    self.clear_calls(path)
                    self.turns.pop(path,None)
                if typ == b'turn_aborted':
                    self.callback('work_interrupted', f'{path.stem}/{turn}', False, None)
            return
        if typ in (b'function_call_output', b'custom_tool_call_output'):
            match_id = _CALL_ID.search(header)
            if not match_id:
                return
            key = path, match_id[1].decode()
            original = self.waits.pop(key, key)
            if original not in self.active:
                return
            pending = _CELL_OUTPUT.search(header)
            if pending:
                self.cells[path, pending[1].decode()] = original
            else:
                self.end(original)
            return
        if typ in (b'item_started', b'item_completed'):
            # Some hosts only publish the completed item. Read its type,
            # never the reasoning body, and let the renderer coalesce beats.
            if typ == b'item_completed' and b'"item":{"type":"Reasoning",' in header:
                match_turn = re.search(rb'"turn_id":"([\w.-]+)"',header)
                turn = match_turn[1].decode() if match_turn else None
                if (path,turn) not in self.ended_turns and self.turns.get(path) in (None,turn):
                    self.callback('thought_beat',f'{path.stem}/{turn}/thought',True,None)
                return
            # Also catch dynamically assembled calls from the actual typed
            # result, if their start could not be inferred from the wrapper.
            typed = _ITEM.search(header)
            if not typed:
                return
            match_turn = re.search(rb'"turn_id":"([\w.-]+)"', header[:typed.start()])
            turn = match_turn[1].decode() if match_turn else None
            if (path, turn) in self.ended_turns:
                return
            if turn and self.turns.get(path) not in (None, turn):
                return
            if turn and path not in self.turns and path not in self.coding:
                self.turns[path] = turn
            caption = None
            target = None
            kind = _completed_kind(line, typed)
            if typed[1] == b'FileChange':
                caption = 'Editing code'
                if len(line) < _MAX_LINE:
                    changes = json.loads(line)['payload']['item'].get('changes')
                    if isinstance(changes, list) and changes and isinstance(changes[0], dict):
                        caption = _file_actions('Editing',[c.get('path') for c in changes if isinstance(c,dict)]) or caption
            if typed[1] == b'CommandExecution':
                # Command text is in the prefix before any large stdout. Only
                # a recognized test runner needs its completion summary decoded.
                command = _COMMAND.match(line, typed.end())
                end = line.find(b'],"cwd":',command.end()) if command else -1
                if end >= 0:
                    argv = json.loads(line[command.end():end+1])
                    caption = _command_caption(argv, path in self.coding)
                    if caption:
                        kind = 'code'
                    if _runs_tests(argv):
                        caption = 'Running tests'
                        kind = 'code'
                        if line.endswith(b'\n') or len(line) < _MAX_LINE:
                            payload = json.loads(line)['payload']
                            self.tests.observe(path,payload.get('turn_id'),payload['item'],typ == b'item_completed')
                        else:
                            turn = re.search(rb'"turn_id":"([\w.-]+)"',header)
                            if turn:
                                item = {'command':argv,'id':typed[3].decode()}
                                self.tests.observe(path,turn[1].decode(),item,typ == b'item_completed')
                    target = _desktop_target(argv)
                    if target is not None:
                        kind = 'computer'
                        caption = None
                    elif len(argv)>=3 and argv[-2] in ('-c','-lc') and (edit:=_shell_edit(argv[-1])):
                        kind = 'code'
                        caption = edit
                    if caption:
                        cwd_match=re.match(rb'"cwd":("(?:[^"\\]|\\.)*")',line[end+2:end+8192])
                        cwd=json.loads(cwd_match[1]) if cwd_match else _session_cwd(path)
                        caption=_caption_batch(caption,argv,cwd)
            call = 'item:'+typed[3].decode()
            if kind == 'code' and caption and (typ == b'item_started' or (path,call) not in self.active):
                self.coding_action(path, caption)
            detail = {}
            if kind in ('paint', 'inspect_image', 'research') and (line.endswith(b'\n') or len(line) < _MAX_LINE):
                detail = _side_detail(kind, json.loads(line)['payload']['item'], typ == b'item_completed')
            elif kind == 'paint' and tail:
                # The large base64 image precedes the desktop's savedPath. Extract
                # only this JSON string from the bounded tail, never decode the image here.
                saved = re.search(rb'"savedPath"\s*:\s*("(?:[^"\\]|\\.)*")', tail)
                if saved:
                    detail = _side_detail(kind, {'savedPath': json.loads(saved[1])})
            if typ == b'item_started':
                if kind in ('paint','code','research','inspect_image') or target is not None:
                    self.begin(path,call,{kind},target)
                    if detail:
                        self.callback('side_detail', f'{path.stem}/{call}/{kind}', True, detail)
                return
            if kind in ('research','inspect_image','paint') and (path,call) not in self.active:
                self.begin(path,call,{kind})
            if detail and (path,call) in self.active:
                self.callback('side_detail', f'{path.stem}/{call}/{kind}', False, detail)
            if kind == 'research' and turn and (line.endswith(b'\n') or len(line) < _MAX_LINE):
                outcome = _search_outcome(json.loads(line)['payload']['item'])
                if outcome and path in self.reading:
                    self.search_results[path]=(f'{path.stem}/{turn}/{typed[3].decode()}',False,outcome)
            if (path,call) in self.active:
                self.end((path,call))
                return
            if kind and not any(k[0] == path and kind in v[0] for k, v in self.active.items()):
                self.begin(path, call, {kind}, target)
                self.end((path, call))
            return
        if typ not in (b'function_call', b'custom_tool_call'):
            return
        p = json.loads(line)['payload']
        call = p.get('call_id')
        name = p.get('name')
        if not call or not name:
            return
        ns = p.get('namespace') or 'functions'
        caption = None
        details = {}
        if name == 'exec' and ns == 'functions':
            kinds, caption, details = _wrapped_activity(p.get('input'), path in self.coding, _session_cwd(path))
        elif name == 'wait' and ns == 'functions':
            args = json.loads(p.get('arguments', '{}'))
            original = self.cells.get((path, str(args.get('cell_id'))))
            if original:
                self.waits[path, call] = original
            return
        elif name == 'exec_command' and ns == 'functions':
            args = json.loads(p['arguments'])
            command = args.get('cmd')
            caption = _shell_caption(command, path in self.coding) if isinstance(command, str) else None
            caption=_caption_batch(caption,['sh','-c',command],args.get('workdir') or _session_cwd(path))
            kinds = {'code'} if caption else set()
        else:
            tool = name if name in _TOOL else f'{ns}__{name}'
            kind = _TOOL.get(tool) or ('research' if ns == 'web' and name == 'run' else None)
            kinds = {kind} if kind else set()
            if kind == 'inspect_image':
                args = json.loads(p.get('arguments') or '{}')
                if isinstance(args, dict) and (detail := _side_detail(kind, args)):
                    details[kind] = detail
            if tool == 'apply_patch':
                filenames = re.findall(r'^\*\*\* (?:Update|Add|Delete) File: (.+)$', p.get('input') or '', re.M)
                caption = _file_actions('Editing',filenames) or 'Editing code'
        if caption:
            self.coding_action(path, caption)
        self.begin(path, call, kinds)
        for kind, detail in details.items():
            self.callback('side_detail', f'{path.stem}/{call}/{kind}', True, detail)


# Linux inotify only reports file paths. Subscribe once to the session date
# directories. Idle chats cost no per-chat polling and historical contents are
# skipped. Files held open by Codex may live in a previous day's directory.
_EVENT = struct.Struct('iIII')
_WATCH = 0x2 | 0x8 | 0x80 | 0x100 | 0x200 | 0x40
_IN_DIR = 0x40000000


def _watch(root, stop, events):
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        raise OSError(ctypes.get_errno(), 'inotify_init1')
    dirs, offsets = {}, {}
    since = time.time()

    def register(directory, initial):
        wd = libc.inotify_add_watch(fd, os.fsencode(directory), _WATCH)
        if wd < 0:
            return
        dirs[wd] = directory
        for path in directory.iterdir():
            if path.is_dir() and not path.is_symlink():
                register(path, initial)
            elif path.match('rollout-*.jsonl'):
                if initial:
                    offsets[path] = path.stat().st_size
                else:
                    read(path)

    def read(path):
        start = offsets.get(path, 0)
        try:
            with path.open('rb') as stream:
                size = os.fstat(stream.fileno()).st_size
                if size < start:
                    events.clear(path)
                    start = 0
                stream.seek(start)
                while not stop.is_set():
                    # The leading record contains the dispatch metadata.
                    # Seek past large base64 images and results in chunks.
                    line = chunk = stream.readline(_MAX_LINE)
                    tail = None
                    while len(chunk) == _MAX_LINE and not chunk.endswith(b'\n'):
                        previous_end = chunk[-32768:]
                        chunk = stream.readline(_MAX_LINE)
                        tail = (previous_end + chunk[-32768:])[-65536:]
                    if not chunk.endswith(b'\n'):
                        break
                    start = stream.tell()
                    # Forking or resuming a rehydrated chat can copy old
                    # messages into a new file. Never animate that history.
                    if not _CALL_TYPE.match(line[:160]):
                        continue
                    try:
                        stamp = datetime.fromisoformat(line[14:line.index(b'"', 14)].decode()).timestamp()
                        if stamp >= since:
                            events.record(path, line, tail)
                    except (ValueError, KeyError, TypeError, RecursionError):
                        continue
        except FileNotFoundError:
            return
        offsets[path] = start

    try:
        register(root, True)
        if not dirs:
            raise OSError('Missing Codex sessions directory')
        while not stop.is_set():
            for key, (kinds, started) in list(events.active.items()):
                if 'paint' not in kinds and time.monotonic() - started > 1800:
                    events.end(key)
            if not select.select([fd], [], [], .25)[0]:
                continue
            buf = os.read(fd, 65536)
            at = 0
            changed = set()
            while at < len(buf):
                wd, mask, _, length = _EVENT.unpack_from(buf, at)
                at += _EVENT.size
                name = os.fsdecode(buf[at:at + length].split(b'\0', 1)[0])
                at += length
                if mask & 0x4000:  # Kernel queue overflow: catch up by offset.
                    register(root, False)
                    continue
                parent = dirs.get(wd)
                if parent is None:
                    continue
                if mask & 0x8000:  # IN_IGNORED
                    dirs.pop(wd, None)
                    continue
                path = parent / name
                if mask & _IN_DIR:
                    if mask & (0x80 | 0x100) and path.is_dir():
                        register(path, False)
                elif path.match('rollout-*.jsonl'):
                    if mask & (0x200 | 0x40):
                        events.clear(path)
                        offsets.pop(path, None)
                    else:
                        changed.add(path)
            for path in changed:
                read(path)
    finally:
        os.close(fd)
        events.clear()


def _reasoning_homes(home):
    """Only include profiles sharing this exact rollout store."""
    yield home
    if not (home/'sessions').is_dir():return
    seen={(home/'logs_2.sqlite').resolve()}
    for other in (home.parent/'.codex', *home.parent.glob('.codex-*')):
        log=(other/'logs_2.sqlite')
        if log.is_file() and log.resolve() not in seen and (other/'sessions').resolve()==(home/'sessions').resolve():
            seen.add(log.resolve())
            yield other


def _follow_reasoning(home, stop, callback):
    """Track model output item boundaries. Only type, ID and timestamps are read."""
    location=(home/'logs_2.sqlite').resolve().as_uri()+'?mode=ro'
    marker=re.compile(r'Output item item_type="([a-z_]+)" item_id="([\w.-]+)"$')
    pending={}
    def finish(thread):
        state=pending.pop(thread,None)
        if state and state[2]:
            callback('think',f'{thread}/{state[0]}/think',False,None)
    while not stop.is_set():
        db=None
        try:
            db=sqlite3.connect(location,uri=True,timeout=.4)
            cursor=db.execute('SELECT COALESCE(MAX(id),0) FROM logs').fetchone()[0]
            while not stop.wait(.18):
                high=db.execute('SELECT COALESCE(MAX(id),0) FROM logs').fetchone()[0]
                if high<cursor:break
                rows=db.execute("""SELECT thread_id,substr(feedback_log_body,-150),ts,
                                      instr(feedback_log_body,'handle_output_item_done:')>0, target
                                      ,CASE WHEN thread_id IS NULL THEN substr(feedback_log_body,1,380) END
                                   FROM logs WHERE id>? AND id<=?
                                   AND (target='codex_core::stream_events_utils' OR
                                        (target='codex_core::tasks' AND instr(feedback_log_body,'aborting running task')>0))
                                   ORDER BY id""",(cursor,high))
                now=time.monotonic()
                for thread,tail,stamp,done,target,prefix in rows:
                    if not thread:
                        match=re.search(r'(?:conversation\.id|thread\.id|thread_id)="?([a-f0-9-]{36})\b',prefix or '')
                        if not match:continue
                        thread=match[1]
                    if target=='codex_core::tasks':
                        finish(thread)
                        continue
                    item=marker.search(tail or '')
                    if not item:continue
                    kind,ident=item.groups()
                    state=pending.get(thread)
                    if done:
                        if state and state[0]==ident:finish(thread)
                    else:
                        finish(thread)
                        if kind=='reasoning' and stamp>=time.time()-4:
                            pending[thread]=(ident,now,False)
                cursor=high
                for thread,(ident,start,shown) in list(pending.items()):
                    if now-start>120:finish(thread)
                    elif not shown and now-start>=.85:
                        callback('think',f'{thread}/{ident}/think',True,None)
                        pending[thread]=(ident,start,True)
        except sqlite3.Error:
            stop.wait(1)
        finally:
            for thread in list(pending):finish(thread)
            if db is not None:db.close()


def follow_work(stop, callback):
    """Call callback(kind, token, started, target) for each local work scene.

    An absolute X11 pointer movement supplies the desktop target. Browser/AX
    coordinates have no proven desktop origin and use the actual desktop pointer.
    Codex's apply_patch, web search and CUA calls have real start/end signals.
    Static shell edits start at dispatch. Dynamic edits can be observed at
    completion when Codex supplies the resolved invocation in its typed item.
    """
    root = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex')) / 'sessions'
    listeners=[threading.Thread(target=_follow_reasoning,args=(home,stop,callback),daemon=True)
               for home in _reasoning_homes(root.parent)]
    for listener in listeners:listener.start()
    events = _Lifetimes(callback)
    while not stop.is_set():
        try:
            _watch(root, stop, events)
        except OSError:
            stop.wait(1)
    for listener in listeners:listener.join(2)
