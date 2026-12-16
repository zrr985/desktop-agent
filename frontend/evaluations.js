(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const names = {passed:'通过', failed:'未通过', pending:'待复核', error:'运行异常',
    done:'已结束', running:'运行中', stopping:'停止中', stopped:'已停止', interrupted:'已中断'};
  let catalog, suite, mode, report, selectedId, timer, generation = 0, submitting = false;
  const modeName = id => catalog.modes[id]?.[0] || (id === 'history' ? '命令行' : id);
  const busy = r => ['running','stopping'].includes(r.state);
  const node = (type, text = '', cls = '') => {
    const n = document.createElement(type);
    n.className = cls;
    n.textContent = text;
    return n;
  };
  function button(text, cls, click) {
    const n = node('button', text, cls);
    n.type = 'button';
    n.onclick = click;
    return n;
  }
  const tag = state => node('span', names[state] || state, 'tag ' + state);
  const time = value => value == null ? '—' : Number(value.toFixed(3)) + ' 秒';
  const label = r => r.title + ' · ' + modeName(r.mode);
  const date = r => new Date(r.created).toLocaleString('zh-CN',{hour12:false});
  function warn(error) {
    $('eval-warning').hidden = !error;
    $('eval-warning').textContent = error?.message || '';
    if (error) $('eval-warning').scrollIntoView({block:'nearest'});
  }
  async function api(path = '', data) {
    const options = data ? {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify(data)} : {cache:'no-store'};
    const res = await fetch('/api/evals' + path, options);
    const result = await res.json();
    if (!res.ok) throw Error(typeof result.detail === 'string' ? result.detail : '请求失败，HTTP ' + res.status);
    return result;
  }

  function choose(item) {
    suite = item;
    mode = suite.modes[0];
    for (const b of $('suite-list').children) b.setAttribute('aria-pressed', b.dataset.suite === suite.id);
    $('suite-note').textContent = suite.description;
    $('mode-list').replaceChildren(...suite.modes.map(id => {
      const b = button(modeName(id), '', () => { mode = id; budget(); });
      b.dataset.mode = id;
      return b;
    }));
    $('question-list').replaceChildren(...suite.cases.map(c => {
      const input = node('input');
      input.type = 'checkbox';
      input.checked = true;
      input.value = c.id;
      const row = node('label');
      row.append(input, node('span',c.id,'id'), node('span',c.question));
      return row;
    }));
    budget();
  }

  const chosen = () => [...$('question-list').querySelectorAll('input:checked')].map(i => i.value);
  function budget() {
    const count = chosen().length;
    const max = count * catalog.modes[mode][1];
    for (const b of $('mode-list').children) b.setAttribute('aria-pressed', b.dataset.mode === mode);
    $('toggle-all').textContent = count === suite.cases.length ? '清空选择' : '全选';
    $('qty').textContent = '选择题目 · ' + count + ' / ' + suite.cases.length;
    $('charge').className = 'tag ' + (mode === 'offline' ? 'offline' : 'online');
    $('charge').textContent = mode === 'offline' ? '离线 · 无需密钥' : '在线 · 可能计费';
    $('budget').textContent = count * (mode === 'compare' ? 3 : 1) + ' 次任务 · ' +
      (mode === 'offline' ? '不请求模型' : '最多 ' + max + ' 次模型请求');
    $('run-eval').disabled = !count || submitting || !!catalog.active;
    $('run-eval').textContent = submitting ? '正在启动…' : '开始评测';
  }
  $('question-list').onchange = budget;
  $('toggle-all').onclick = () => {
    const all = chosen().length === suite.cases.length;
    for (const input of $('question-list').querySelectorAll('input')) input.checked = !all;
    budget();
  };
  function openReport(id) {
    selectedId = id;
    $('result-filter').value = 'all';
    location.hash = 'reports';
  }
  async function start(confirm) {
    if (submitting) return;
    submitting = true;
    budget();
    warn();
    try {
      const job = await api('', {suite:suite.id, mode, cases:chosen(), confirm});
      catalog.active = job.id;
      openReport(job.id);
    } catch (e) { warn(e); }
    finally { submitting = false; budget(); }
  }
  $('run-eval').onclick = () => {
    if (mode === 'offline') return start(false);
    $('cost-message').textContent = suite.title + ' · ' + modeName(mode) + '，' + $('budget').textContent + '。';
    $('cost-confirm').showModal();
  };
  $('cancel-cost').onclick = () => $('cost-confirm').close();
  $('confirm-cost').onclick = () => { $('cost-confirm').close(); start(true); };

  function showSetup() {
    if (!suite) {
      $('suite-list').replaceChildren(...catalog.suites.map(s => {
        const b = button(s.title, '', () => choose(s));
        b.dataset.suite = s.id;
        b.append(node('span',s.cases.length + ' 题'));
        return b;
      }));
      choose(catalog.suites[0]);
    }
    const active = catalog.active;
    $('active-eval').hidden = !active;
    if (active) {
      $('active-eval').replaceChildren('已有一批评测正在运行。', button('查看进度','link-btn', () => openReport(active)));
      timer = setTimeout(navigate, 1800);
    }
    budget();
    $('recent').replaceChildren(...catalog.reports.slice(0,4).map(r => {
      const b = button('', 'listing', () => openReport(r.id));
      b.append(node('span',label(r)), node('span',date(r),'num'), tag(r.state), node('span','›','chevron'));
      return b;
    }));
    if (!catalog.reports.length) $('recent').append(node('div','完成第一批评测后，报告会保存在这里。','empty'));
  }

  const ratio = ([n,d]) => d ? n + '/' + d : '—';
  const rate = s => s.count > s.pending ? +(100*s.passed/(s.count-s.pending)).toFixed(1) : null;
  const total = (s,k) => s['unknown_'+k] === s.count ? null : s[k];
  function showMetrics() {
    const s = report.summary;
    const judge = 'cascade' in report.groups || report.mode === 'cascade';
    const local = report.mode === 'offline';
    const pct = rate(s);
    function card(title, value, note) {
      const c = node('div',title);
      c.append(node('b',value),note);
      return c;
    }
    $('metrics').replaceChildren(
      card(local ? '证据找齐率' : judge ? '候选回答满分率' : '任务成功率 · 已判',
        pct == null ? '—' : pct + '%',s.passed + ' 通过 / ' + (s.count-s.pending) + ' 已判'),
      card('待复核',s.pending,s.failed + ' 未通过 · ' + s.errors + ' 异常'),
      card('总 Token',total(s,'tokens')?.toLocaleString() ?? '—',(total(s,'calls') ?? '—') + ' 次模型请求'),
      card('耗时 P50',time(s.p50),'P95  ' + time(s.p95)));
    const notes = [];
    if (!local) {
      for (const [k,name] of [['tools','工具选择'],['fact','事实通过'],['citation','引用通过'],['agreement','裁判与标签一致']]) {
        if (s[k][1]) notes.push(name + ' ' + ratio(s[k]));
      }
      if (Object.keys(report.groups).length > 1) notes.push('总览合并各方案，单独表现见下方对比图。');
      if (!judge) notes.push('待复核暂不计入成功率，运行异常计入已判。分项只统计有结论的记录。');
    } else notes.push('只检查检索是否找齐参考片段，不评价生成答案。');
    if (s.unknown_tokens || s.unknown_calls) notes.push('仅合计已知开销，缺少 Token 的有 ' +
      s.unknown_tokens + ' 项，缺少请求数的有 ' + s.unknown_calls + ' 项。');
    $('metrics-note').textContent = notes.join('  ·  ');
    chart();
  }

  function chart() {
    const groups = Object.entries(report.groups);
    $('comparison').hidden = groups.length < 2;
    const k = $('chart-select').value;
    const values = groups.map(([,s]) => k === 'rate' ? rate(s) :
      ['tokens','calls'].includes(k) ? total(s,k) : s[k]);
    const max = k === 'rate' ? 100 : Math.max(...values,0.0001);
    $('bars').replaceChildren(...groups.map(([id],i) => {
      const row = node('div'), track = node('span','','track'), fill = node('span','','fill ' + id);
      fill.style.width = 100 * (values[i] || 0) / max + '%';
      track.append(fill);
      const s = report.groups[id];
      const name = node('span',modeName(id));
      if (k === 'rate') name.append(node('small',' · ' + s.passed + '/' + (s.count - s.pending) + ' 已判'));
      row.append(name,track,node('b',values[i] == null ? '—' : values[i] + (k === 'rate' ? '%' : '')));
      return row;
    }));
  }
  $('chart-select').onchange = chart;
  const verdict = b => b == null ? '未判' : b ? '通过' : '未通过';
  function caption(r) {
    if (r.fact != null) return [
      r.source || '级联裁判', '事实' + verdict(r.fact), r.citation == null ? '' : '引用' + verdict(r.citation),
      r.score == null ? '' : r.score + '/2 分'
    ].filter(Boolean).join(' · ');
    return r.reasons[0] || (r.reviewable ? '点击核对回答与原文' : '');
  }

  function showRows() {
    const list = $('case-list');
    const filter = $('result-filter').value;
    list.replaceChildren();
    report.rows.forEach((r, i) => {
      if (filter !== 'all' && r.status !== filter) return;
      const b = button('', 'listing', () => details(i));
      b.dataset.index = i;
      const d = node('span',r.question,'desc');
      d.append(node('small',caption(r)));
      b.append(node('span',r.case,'id'),node('span',modeName(r.mode)),d,node('span',time(r.seconds),'num'),
        node('span',r.tokens == null ? '—' : r.tokens+' Token','num'),tag(r.status),node('span','›','chevron'));
      list.append(b);
    });
    if (!list.children.length) list.append(node('div',busy(report) && !report.rows.length ?
      '正在等待第一条结果…' : '没有符合条件的记录。','empty'));
  }
  $('result-filter').onchange = showRows;

  function details(index) {
    const r = report.rows[index], box = $('case-detail');
    const top = node('div','','line');
    const h = node('h2', r.case + ' · ' + modeName(r.mode));
    h.id = 'detail-title';
    top.append(h,tag(r.status),button('关闭','secondary',() => box.close()));
    box.replaceChildren(top);
    function block(title,text) {
      if (text) box.append(node('h3',title),node('p',text));
    }
    block('问题',r.question);
    block(r.mode === 'cascade' ? '候选回答' : '实际回答',r.answer);
    block('参考答案',r.reference);
    if (r.expected_ids.length) block('所需片段',r.expected_ids.join('、'));
    const tools = r.tools.join(' → ') || (r.tool_ok != null ? '未调用工具' : '');
    block('执行工具',tools);
    if (r.tool_data?.length) block('工具返回',JSON.stringify(r.tool_data,null,2));
    if (r.evidence.length) box.append(node('h3','证据原文'));
    for (const e of r.evidence) {
      const q = node('div','','quote');
      q.append(node('strong',e.chunk_id),node('p',e.text));
      box.append(q);
    }
    const checks = [...r.reasons];
    if (r.fact != null) checks.unshift(caption(r));
    if (r.human) checks.push('原人工标签 · 事实' + verdict(r.human.fact_supported) + ' · 引用' + verdict(r.human.citation_supported));
    if (r.agrees != null) checks.push(r.agrees ? '与对照标签一致' : '与对照标签不一致');
    if (r.tool_ok != null) checks.push('工具选择' + verdict(r.tool_ok));
    block('评判详情',checks.join('\n'));
    box.append(node('small',[
      time(r.seconds), r.calls == null ? '' : r.calls + ' 次模型请求',
      r.tokens == null ? '' : r.tokens + ' Token',r.http ? 'HTTP ' + r.http : '',
      r.request_id ? '请求 ID ' + r.request_id : ''
    ].filter(Boolean).join(' · ')));
    if (r.reviewable && !busy(report)) addReview(box,index,r);
    box.showModal();
    box.scrollTop = 0;
  }
  function addReview(box,index,r) {
    const section = node('div','','divider');
    section.append(node('h2','人工复核'),node('small','先看回答是否准确、完整，再核对每项必要引用。人工通过无法覆盖自动检查的失败。'));
    const fields = node('div','','review');
    function select(title,value) {
      const label = node('label',title);
      const input = node('select');
      input.append(new Option('请选择',''),new Option('通过','yes'),new Option('未通过','no'));
      input.value = value == null ? '' : value ? 'yes' : 'no';
      label.append(input);
      fields.append(label);
      return input;
    }
    const fact = select('回答事实',r.fact);
    const cite = r.expected_ids.length ? select('引用支持',r.citation) : null;
    const hint = node('p');
    hint.setAttribute('role','alert');
    const id = report.id;
    const save = button('保存复核','primary',async () => {
      if (!fact.value || (cite && !cite.value)) {
        hint.textContent = '请先完成所有判断。';
        return;
      }
      save.disabled = true;
      try {
        const updated = await api('/'+id+'/review', {index,fact:fact.value === 'yes',citation:cite ? cite.value === 'yes' : null});
        if (selectedId === id) {
          showReport(updated);
          box.close();
        }
      } catch (e) { hint.textContent = e.message; }
      finally { save.disabled = false; }
    });
    fields.append(save);
    section.append(fields,hint);
    box.append(section);
  }

  function showReport(data) {
    report = data;
    $('report-content').hidden = false;
    $('run-state').replaceChildren(tag(data.state),'  ' + data.rows.length + ' / ' + data.planned +
      ' 次任务已记录  ' + (data.message || ''));
    $('stop-eval').hidden = !busy(data);
    $('stop-eval').disabled = data.state === 'stopping';
    $('eval-progress').hidden = !busy(data);
    $('eval-progress').max = data.planned;
    $('eval-progress').value = data.rows.length;
    $('file-name').textContent = '本地报告 · reports/' + data.file;
    showMetrics();
    showRows();
  }
  async function loadReport(gen) {
    try {
      const data = await api('/'+selectedId);
      if (gen !== generation) return;
      showReport(data);
      if (busy(data)) timer = setTimeout(() => loadReport(gen),800);
    } catch (e) { if (gen === generation) warn(e); }
  }
  $('report-select').onchange = () => {
    selectedId = $('report-select').value;
    $('result-filter').value = 'all';
    navigate();
  };
  $('stop-eval').onclick = async () => {
    $('stop-eval').disabled = true;
    try { await api('/'+selectedId+'/stop',{}); navigate(); }
    catch (e) { $('stop-eval').disabled = false; warn(e); }
  };
  async function navigate() {
    const gen = ++generation;
    clearTimeout(timer);
    warn();
    const screen = ['#evaluate','#reports'].includes(location.hash) ? location.hash : '#ask';
    for (const link of document.querySelectorAll('.bar nav a')) {
      if (screen === link.hash) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
    $('chat-view').hidden = screen !== '#ask';
    $('evaluate').hidden = screen !== '#evaluate';
    $('reports').hidden = screen !== '#reports';
    if (screen === '#ask') return;
    if (screen === '#reports') $('report-content').hidden = true;
    try {
      const data = await api();
      if (gen !== generation) return;
      catalog = data;
      if (screen === '#evaluate') return showSetup();
      const items = data.reports;
      $('report-select').replaceChildren(...items.map(r =>
        new Option(date(r) + ' · ' + label(r) + ' · ' + r.id.slice(0,6), r.id)));
      $('report-select').disabled = !items.length;
      $('report-empty').hidden = !!items.length;
      if (!items.length) return;
      if (!items.some(r => r.id === selectedId)) selectedId = data.active || items[0].id;
      $('report-select').value = selectedId;
      await loadReport(gen);
    } catch (e) { if (gen === generation) warn(e); }
  }
  $('reload-eval').onclick = navigate;
  function route() {
    $('case-detail').close();
    $('cost-confirm').close();
    navigate();
    requestAnimationFrame(() => window.scrollTo(0,0));
  }
  window.addEventListener('hashchange',route);
  route();
})();
