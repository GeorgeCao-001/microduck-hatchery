(function (root, factory) {
  'use strict';
  const model = typeof module === 'object' && module.exports
    ? require('./joint-drafts.js') : root.JointDrafts;
  const session = typeof module === 'object' && module.exports
    ? require('./joint-session.js') : root.JointSession;
  const api = factory(root, model, session);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.JointCharts = api;
})(typeof window !== 'undefined' ? window : globalThis, function (root, model, session) {
  'use strict';

  // A read-only view of the shared browser sample session. DOM ownership never
  // starts or stops acquisition; the console route owns that session lifecycle.
  const joints = model.metadata;
  const jointIds = new Set(joints.map(function (joint) { return joint.id; }));
  const colors = ['#2e5b42', '#a2711c', '#286879', '#7e486a', '#665294', '#426438', '#ad533a', '#267b75', '#82602f', '#766185', '#385ca0', '#956022', '#78574c', '#546835', '#9d4267'];
  const channels = Object.freeze({
    position: { title: '位置', unit: 'ticks', height: 420, keys: ['goal', 'actual'] },
    error: { title: '跟踪误差 · 实测 − 目标回读', unit: 'ticks', height: 280, keys: ['error'] },
    load: { title: '负载原始读数', unit: 'raw load', height: 300, keys: ['load'] },
    volt: { title: '电压', unit: 'V', height: 300, keys: ['volt'] },
    temp: { title: '温度', unit: '°C', height: 300, keys: ['temp'] }
  });
  const finite = function (value) { return typeof value === 'number' && Number.isFinite(value); };
  const escape = function (value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (char) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char];
    });
  };
  const runtime = () => root.HATCHERY_BACKEND?.apiBase === '/api/v1/maintenance';
  const deviceId = id => runtime() ? model.metadata.find(j => j.id === id)?.raw : root.ServoParameters?.mappingFor(id)?.deviceId ?? id;
  const jointLabel = id => (runtime() ? '' : '#') + deviceId(id);
  const channelFor = key => runtime() ? ({position:{...channels.position,unit:'rad'},error:{...channels.error,unit:'rad'},load:{title:'关节电流',unit:'mA',height:300,keys:['current']},volt:channels.volt,temp:channels.temp}[key]) : channels[key];
  const colorFor = function (id) { return colors[joints.findIndex(function (joint) { return joint.id === id; })] || colors[0]; };
  const numberText = function (value) { return finite(value) ? Number(value.toFixed(2)).toString() : '—'; };

  function seriesFor(frames, id, key, start, end) {
    return frames.filter(function (frame) {
      return frame.id === id && frame.t >= start && frame.t <= end;
    }).map(function (frame) {
      const value = key === 'error'
        ? finite(frame.actual) && finite(frame.goal) ? frame.actual - frame.goal : null
        : frame[key];
      return { t: frame.t, value: finite(value) ? value : null };
    });
  }

  function pathFor(points, x, y, maxGap, stepped) {
    maxGap = maxGap == null ? 0.65 : maxGap;
    let path = '', previous = null;
    points.forEach(function (point) {
      if (!finite(point.t) || !finite(point.value)) { previous = null; return; }
      const px = x(point.t).toFixed(2), py = y(point.value).toFixed(2);
      const connected = previous && point.t > previous.t && point.t - previous.t <= maxGap;
      path += !connected ? 'M' + px + ',' + py
        : stepped ? 'H' + px + 'V' + py : 'L' + px + ',' + py;
      previous = point;
    });
    return path;
  }

  // Fill each continuous run independently, preserving the line's missing-data gaps.
  function areaFor(points, x, y, baseline, maxGap = 0.65) {
    const runs = []; let run = [], previous = null;
    points.forEach(point => {
      if (!finite(point.t) || !finite(point.value)) { if (run.length) runs.push(run); run = []; previous = null; return; }
      if (previous && (point.t <= previous.t || point.t - previous.t > maxGap)) { runs.push(run); run = []; }
      run.push(point); previous = point;
    });
    if (run.length) runs.push(run);
    return runs.filter(points => points.length > 1).map(points => pathFor(points, x, y, maxGap)
      + 'L' + x(points.at(-1).t).toFixed(2) + ',' + baseline.toFixed(2)
      + 'L' + x(points[0].t).toFixed(2) + ',' + baseline.toFixed(2) + 'Z').join('');
  }

  function extentFor(series, key) {
    const values = series.flatMap(function (item) {
      return item.points.filter(function (point) { return finite(point.value); })
        .map(function (point) { return point.value; });
    });
    if (!values.length) return null;
    let min = Math.min.apply(null, values), max = Math.max.apply(null, values);
    if (key === 'error') { min = Math.min(min, 0); max = Math.max(max, 0); }
    const minimumSpan = key === 'volt' ? 0.4 : key === 'temp' ? 2 : runtime() ? 0.02 : 2;
    const padding = Math.max((max - min) * 0.12, minimumSpan / 2);
    return [min - padding, max + padding];
  }

  const history = {frames:()=>runtime()?root.RuntimeFeedback.history.frames():session.history.frames(),latestTime:()=>runtime()?root.RuntimeFeedback.history.latestTime():session.history.latestTime()};
  let runtimeEpoch = null;
  let context = { jointId: 23, state: 'example' };
  let visibleJointIds = new Set([23]);
  let visibleChannels = new Set(['position', 'error']);
  let windowSeconds = 10, paused = false, frozenFrames = null;
  let selectionExpanded = false;
  const expandedChannels = new Set();
  let resizeObserver = null, lastPlotWidth = null;
  let container = null, unsubscribe = null;

  function selectionMarkup() {
    return `<details class="chart-selection-tools" ${selectionExpanded ? 'open' : ''}><summary data-chart-selection-summary>${selectionSummary()}</summary><div class="chart-picker-row"><fieldset class="chart-joint-picker"><legend>显示关节 <span>独立于草稿应用范围</span></legend><div class="chart-joint-groups">${['左腿', '右腿', '头颈'].map(function (group) {
      return `<div class="chart-joint-group"><strong>${group === '头颈' ? '头颈与嘴部' : group}</strong>${joints.filter(function (joint) { return joint.group === group; }).map(function (joint) {
        return `<label><input type="checkbox" data-chart-joint="${joint.id}" ${visibleJointIds.has(joint.id) ? 'checked' : ''}><i style="--joint-chart-color:${colorFor(joint.id)}" aria-hidden="true"></i>${escape(joint.name)} <small title="${runtime() ? "后端关节名称" : "参数与标定关联草稿"}">${jointLabel(joint.id)}</small></label>`;
      }).join('')}</div>`;
    }).join('')}</div><div class="chart-picker-actions"><button type="button" data-chart-all-joints>显示全部</button><button type="button" data-chart-clear-joints>清空显示</button><span data-chart-count>已选 ${visibleJointIds.size} / 15</span></div></fieldset><fieldset class="chart-channel-picker"><legend>显示数据</legend>${Object.keys(channels).map(function (key) {
      const label = { position: '目标回读 / 实测位置', error: '跟踪误差', load: runtime() ? '关节电流' : 'raw load', volt: '电压', temp: '温度' }[key];
      return `<label><input type="checkbox" data-chart-channel="${key}" ${visibleChannels.has(key) ? 'checked' : ''}>${label} <small>${channelFor(key).unit}</small></label>`;
    }).join('')}<p>按单位分别绘图；目标草稿不会代替目标回读。</p></fieldset></div></details>`;
  }

  function selectionSummary() {
    return '曲线显示设置 · ' + visibleJointIds.size + ' 个关节 · ' + visibleChannels.size + ' 项数据';
  }

  function contextText() {
    if (runtime()) return root.RuntimeFeedback.snapshot().fresh ? 'robotd · 只读订阅 · 后端关节弧度 · 设备单调时间' : '等待 robotd 有效反馈 · 未标定或未连接的关节保留缺测';
    if (context.state === 'offline') return '离线状态预览 · 写入缺测间隙，未连接设备';
    if (context.state === 'stale') return '反馈陈旧状态预览 · 写入缺测间隙，未延续旧测量';
    if (!['example', 'readonly', 'read-only'].includes(context.state)) return '当前状态无可用样例 · 未连接设备';
    return '浏览器生成样例 · 每 200 ms 更新 · 实机数据尚未接入';
  }

  function render(options) {
    if (options) setContext(options);
    return `<section class="panel large-chart-panel" aria-labelledby="large-chart-title"><div class="large-chart-heading"><div><h2 id="large-chart-title">实时曲线</h2><p>选择要一起观察的关节和数据；切换舵机页面后继续采集。</p></div><span class="badge example">${runtime() ? "后端反馈 · 只读" : "只读样例"}</span></div>${selectionMarkup()}<div class="large-chart-toolbar"><label>时间窗 <select data-chart-window aria-label="曲线时间窗"><option value="10" ${windowSeconds === 10 ? 'selected' : ''}>最近 10 秒</option><option value="30" ${windowSeconds === 30 ? 'selected' : ''}>最近 30 秒</option></select></label><button type="button" data-chart-pause>${paused ? '恢复显示' : '暂停显示'}</button><span data-chart-follow>${paused ? '显示已暂停，继续采集' : runtime() ? '跟随最新反馈' : '跟随最新样例'}</span><output data-chart-relative-time title="单调相对时间，不是设备 Unix 时间">${displayTime().toFixed(1)} s</output></div><p class="chart-source-status" data-chart-source-status>${contextText()}</p><div data-chart-plots>${plotsMarkup()}</div><p class="large-chart-footnote">${runtime() ? "robotd · rad · 缺测留空，断线清空。" : "样例：仅左膝位置；32 °C / 7.8 V 为常量，其余缺测。横轴为样例会话秒。"}</p></section>`;
  }

  function plotsMarkup() {
    if(runtime() && runtimeEpoch !== root.RuntimeFeedback.snapshot().epoch) frozenFrames=null;
    if (!visibleJointIds.size) return '<div class="chart-empty"><strong>尚未选择显示关节</strong><p>勾选关节后，可在同一个曲线面板观察。</p></div>';
    if (!visibleChannels.size) return '<div class="chart-empty"><strong>尚未选择显示数据</strong><p>勾选位置、误差或其他数据。</p></div>';
    const frames = paused && frozenFrames ? frozenFrames : history.frames();
    const end = frames.length ? Math.max.apply(null, frames.map(function (frame) { return frame.t; })) : 0;
    const start = Math.max(0, end - windowSeconds);
    // Before a full window is available, keep the axis at its selected length.
    const axisEnd = Math.max(windowSeconds, end), axisStart = axisEnd - windowSeconds;
    return Object.keys(channels).filter(function (key) { return visibleChannels.has(key); }).map(function (key) {
      return plotMarkup(key, frames, start, end, axisStart, axisEnd);
    }).join('');
  }

  function plotMarkup(key, frames, start, end, axisStart, axisEnd) {
    const channel = channelFor(key), series = [];
    const expanded = expandedChannels.has(key), height = expanded ? 320 : 200;
    const label = { position:'位置', error:'跟踪误差', load:runtime()?'关节电流':'负载', volt:'电压', temp:'温度' }[key];
    const heading = `<div class="chart-track-heading"><h3 title="${escape(channel.title)}">${label}</h3><div class="chart-track-actions"><span data-chart-unit>${channel.unit}</span><button type="button" class="chart-expand-button" data-chart-expand="${key}" aria-pressed="${expanded}" aria-label="${label}${expanded?'还原':'放大'}" title="${expanded?'还原卡片':'放大至整行'}"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.3" aria-hidden="true">${expanded?'<path d="M6 1v5H1m9 9v-5h5M6 6 1 1m9 9 5 5"/>':'<path d="M2 6V2h4m4 12h4v-4M2 2l4 4m8 8-4-4"/>'}</svg></button></div></div>`;
    const open = `<section class="large-chart-track chart-${key}${expanded?' is-expanded':''}" data-chart-track="${key}">${heading}<div data-chart-body>`;
    const selectedJoints = joints.filter(function (joint) { return visibleJointIds.has(joint.id); });
    selectedJoints.forEach(function (joint) {
      channel.keys.forEach(function (measurement) {
        series.push({ joint: joint, key: measurement, points: seriesFor(frames, joint.id, measurement, start, end) });
      });
    });
    const extent = extentFor(series, key);
    const latestValues = series.map(function (item) { return item.points[item.points.length - 1]?.value; });
    const missing = selectedJoints.filter(function (joint) {
      return !series.some(function (item) {
        return item.joint.id === joint.id && item.points.some(function (point) { return finite(point.value); });
      });
    });
    const missingMarkup = missing.length ? `<p class="chart-missing" data-chart-missing="${key}" title="${missing.map(joint => escape(joint.name) + ' ' + jointLabel(joint.id)).join('、')}：无数据">缺测 ${missing.length} / ${selectedJoints.length}</p>` : '';
    const legend = `<div class="large-chart-legend" tabindex="0" aria-label="${label}曲线图例">${series.map(function (item, index) {
      const suffix = item.key === 'goal' ? '目标回读' : item.key === 'actual' ? '实测' : '';
      return `<span data-chart-legend-joint="${item.joint.id}"><i class="${item.key === 'goal' ? 'goal' : ''}" style="--joint-chart-color:${colorFor(item.joint.id)}" aria-hidden="true"></i>${escape(item.joint.name)} ${jointLabel(item.joint.id)}${suffix ? ' · ' + suffix : ''}<b>${numberText(latestValues[index])}</b></span>`;
    }).join('')}</div>`;
    if (!extent) return `${open}<div class="chart-empty chart-empty-track" style="--chart-height:${height}px"><strong>暂无数据</strong></div>${legend}${missingMarkup}</div></section>`;
    const plotElement = container && container.querySelector('[data-chart-plots]');
    const style = plotElement && root.getComputedStyle ? root.getComputedStyle(plotElement) : null;
    const innerWidth = plotElement ? plotElement.getBoundingClientRect().width - (parseFloat(style?.paddingLeft)||0) - (parseFloat(style?.paddingRight)||0) : 1000;
    const columns = style?.gridTemplateColumns?.split(/\s+/).filter(v=>/px$/.test(v)).length || (innerWidth < 680 ? 1 : innerWidth >= 1250 ? 3 : 2);
    const cardWidth = expanded ? innerWidth : (innerWidth - (parseFloat(style?.columnGap)||14) * (columns-1)) / columns;
    const track = plotElement?.querySelector?.('[data-chart-track]');
    const trackStyle = track && root.getComputedStyle ? root.getComputedStyle(track) : null;
    const inset = trackStyle ? ['paddingLeft','paddingRight','borderLeftWidth','borderRightWidth'].reduce((sum,key)=>sum+(parseFloat(trackStyle[key])||0),0) : 26;
    const width = Math.max(160, Math.round(cardWidth - inset));
    const left = width < 500 ? 44 : 56, right = 12, top = 16, bottom = 28;
    const x = function (t) { return left + (t - axisStart) / (axisEnd - axisStart) * (width - left - right); };
    const y = function (value) { return height - bottom - (value - extent[0]) / (extent[1] - extent[0]) * (height - top - bottom); };
    let grid = '';
    for (let i = 0; i <= 4; i += 1) {
      const value = extent[0] + (extent[1] - extent[0]) * i / 4;
      grid += `<line x1="${left}" x2="${width - right}" y1="${y(value)}" y2="${y(value)}" class="chart-grid-line"/><text x="${left - 9}" y="${y(value) + 4}" text-anchor="end">${numberText(value)}</text>`;
    }
    const ticks = width < 400 ? 3 : 5;
    for (let i = 0; i <= ticks; i += 1) {
      const t = axisStart + windowSeconds * i / ticks;
      grid += `<text x="${x(t)}" y="${height - 8}" text-anchor="middle">${numberText(t)} s</text>`;
    }
    const paths = series.map(function (item) {
      const path = pathFor(item.points, x, y, 0.65, item.key === 'goal');
      const only = item.points.filter(function (point) { return finite(point.value); });
      const dot = only.length === 1 ? `<circle cx="${x(only[0].t)}" cy="${y(only[0].value)}" r="2.2" fill="${colorFor(item.joint.id)}"/>` : '';
      const area = item.key !== 'goal' && selectedJoints.length <= 3 ? areaFor(item.points,x,y,height-bottom) : '';
      const fill = area ? `<path class="chart-area-fill" d="${area}" fill="url(#chart-fill-${key}-${item.joint.id})"/>` : '';
      return `${fill}<path data-chart-line-joint="${item.joint.id}" data-chart-measurement="${item.key}" d="${path}" fill="none" stroke="${colorFor(item.joint.id)}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" ${item.key === 'goal' ? 'stroke-dasharray="4 4"' : ''} vector-effect="non-scaling-stroke"/>${dot}`;
    }).join('');
    const gradients = selectedJoints.map(joint=>`<linearGradient id="chart-fill-${key}-${joint.id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${colorFor(joint.id)}" stop-opacity=".12"/><stop offset="1" stop-color="${colorFor(joint.id)}" stop-opacity=".01"/></linearGradient>`).join('');
    return `${open}<svg class="large-chart-svg" style="--chart-height:${height}px" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escape(channel.title)}，${selectedJoints.map(function (joint) { return escape(joint.name); }).join('、')}，${runtime() ? 'robotd 只读反馈' : '浏览器生成的只读样例'}"><defs>${gradients}</defs>${grid}${paths}</svg>${legend}${missingMarkup}</div></section>`;
  }

  function paintPlots() {
    const plots = container?.querySelector('[data-chart-plots]');
    if (!plots) return;
    const markup = plotsMarkup();
    if (!root.document?.createElement || !plots.querySelectorAll) { plots.innerHTML = markup; return; }
    const template = root.document.createElement('template'); template.innerHTML = markup;
    const oldCards = [...plots.querySelectorAll('[data-chart-track]')], newCards = [...template.content.querySelectorAll('[data-chart-track]')];
    if (!newCards.length || oldCards.length !== newCards.length || oldCards.some((card,i)=>card.dataset.chartTrack!==newCards[i].dataset.chartTrack)) { plots.replaceChildren(template.content); return; }
    oldCards.forEach((card,i)=>{
      const next = newCards[i], button = card.querySelector('[data-chart-expand]'), newButton = next.querySelector('[data-chart-expand]');
      const legend = card.querySelector('.large-chart-legend'), scroll = legend?.scrollTop || 0;
      const legendFocused = legend === root.document.activeElement;
      card.className = next.className;
      card.querySelector('h3').textContent = next.querySelector('h3').textContent;
      card.querySelector('[data-chart-unit]').textContent = next.querySelector('[data-chart-unit]').textContent;
      for (const name of ['aria-pressed','aria-label','title']) button.setAttribute(name,newButton.getAttribute(name));
      button.innerHTML = newButton.innerHTML;
      card.querySelector('[data-chart-body]').replaceChildren(...next.querySelector('[data-chart-body]').childNodes);
      const nextLegend = card.querySelector('.large-chart-legend');
      nextLegend.scrollTop = scroll;
      if (legendFocused) nextLegend.focus({preventScroll:true});
    });
  }

  function paint() {
    if (!container || !container.isConnected) return;
    if (!paused) paintPlots();
    const status = container.querySelector('[data-chart-source-status]');
    if (status) status.textContent = contextText();
    const relative = container.querySelector('[data-chart-relative-time]');
    if (relative) relative.textContent = displayTime().toFixed(1) + ' s';
  }

  function displayTime() {
    if (paused && frozenFrames) return frozenFrames.length ? frozenFrames[frozenFrames.length - 1].t : 0;
    return history.latestTime();
  }

  function handleFrame() {
    if (!container || !container.isConnected) { unmount(); return; }
    if (runtime()) { const epoch=root.RuntimeFeedback.snapshot().epoch; if(epoch!==runtimeEpoch){frozenFrames=null;runtimeEpoch=epoch;paintPlots();} }
    else context.state = session.snapshot().state;
    paint();
  }

  function updateSelectionControls() {
    if (!container) return;
    container.querySelectorAll('[data-chart-joint]').forEach(function (input) { input.checked = visibleJointIds.has(Number(input.dataset.chartJoint)); });
    const count = container.querySelector('[data-chart-count]');
    if (count) count.textContent = '已选 ' + visibleJointIds.size + ' / 15';
    const summary = container.querySelector('[data-chart-selection-summary]');
    if (summary) summary.textContent = selectionSummary();
    paintPlots();
  }

  function handleClick(event) {
    const button = event.target.closest('button');
    if (!button || !container.contains(button)) return;
    if (button.matches('[data-chart-expand]')) {
      const key = button.dataset.chartExpand;
      if (!channels[key]) return;
      if (expandedChannels.has(key)) expandedChannels.delete(key); else expandedChannels.add(key);
      paintPlots();
    }
    else if (button.matches('[data-chart-all-joints]')) { visibleJointIds = new Set(joints.map(function (joint) { return joint.id; })); updateSelectionControls(); }
    else if (button.matches('[data-chart-clear-joints]')) { visibleJointIds.clear(); updateSelectionControls(); }
    else if (button.matches('[data-chart-pause]')) {
      paused = !paused;
      frozenFrames = paused ? history.frames() : null;
      button.textContent = paused ? '恢复显示' : '暂停显示';
      const follow = container.querySelector('[data-chart-follow]');
      if (follow) follow.textContent = paused ? '显示已暂停，继续采集' : runtime() ? '跟随最新反馈' : '跟随最新样例';
      updateSelectionControls();
    }
  }

  function handleChange(event) {
    const input = event.target;
    if (input.matches('[data-chart-joint]')) {
      const id = Number(input.dataset.chartJoint);
      if (!jointIds.has(id)) return;
      if (input.checked) visibleJointIds.add(id); else visibleJointIds.delete(id);
      updateSelectionControls();
    } else if (input.matches('[data-chart-channel]')) {
      const key = input.dataset.chartChannel;
      if (!channels[key]) return;
      if (input.checked) visibleChannels.add(key); else visibleChannels.delete(key);
      updateSelectionControls();
    } else if (input.matches('[data-chart-window]')) {
      const next = Number(input.value);
      if ([10, 30].includes(next)) { windowSeconds = next; updateSelectionControls(); }
    }
  }

  function handleToggle(event) {
    if (event.target.matches && event.target.matches('.chart-selection-tools')) {
      selectionExpanded = event.target.open;
    }
  }

  function setContext(options) {
    options = options || {};
    if (jointIds.has(options.jointId)) context.jointId = options.jointId;
    if (options.onlyJoint && jointIds.has(options.jointId)) visibleJointIds = new Set([options.jointId]);
    if (options.onlyJoint) updateSelectionControls();
    if (typeof options.state === 'string') context.state = options.state;
    // Focus changes intentionally leave the user's curve selection unchanged.
    paint();
  }

  function mount(options) {
    options = options || {};
    const nextContainer = options.container || (typeof document !== 'undefined' ? document.querySelector('#joint-charts') : null);
    if (!nextContainer) return false;
    setContext(options);
    if (nextContainer !== container) {
      unmount();
      container = nextContainer;
      container.addEventListener('click', handleClick);
      container.addEventListener('change', handleChange);
      container.addEventListener('toggle', handleToggle, true);
    }
    if (!unsubscribe) { if(runtime()){root.RuntimeFeedback.start();unsubscribe=root.RuntimeFeedback.subscribe(handleFrame);}else unsubscribe = session.subscribe(handleFrame); }
    if (!resizeObserver && root.ResizeObserver) {
      const plots = container.querySelector('[data-chart-plots]');
      if (plots) { resizeObserver = new root.ResizeObserver(entries=>{const width=entries[0].contentRect.width;if(width!==lastPlotWidth){lastPlotWidth=width;paintPlots();}});resizeObserver.observe(plots); }
    }
    paint();
    return true;
  }

  function unmount() {
    resizeObserver?.disconnect(); resizeObserver=null; lastPlotWidth=null;
    if (unsubscribe) unsubscribe();
    unsubscribe = null;
    if (container) {
      const settings = container.querySelector('.chart-selection-tools');
      if (settings) selectionExpanded = settings.open;
      container.removeEventListener('click', handleClick);
      container.removeEventListener('change', handleChange);
      container.removeEventListener('toggle', handleToggle, true);
    }
    container = null;
  }

  function snapshot() {
    return {
      visibleJointIds: joints.filter(function (joint) { return visibleJointIds.has(joint.id); }).map(function (joint) { return joint.id; }),
      channels: Object.keys(channels).filter(function (key) { return visibleChannels.has(key); }),
      windowSeconds: windowSeconds, paused: paused, state: context.state,
      selectionExpanded: selectionExpanded,
      expandedChannels: Object.keys(channels).filter(key=>expandedChannels.has(key)),
      focusedJointId: context.jointId, mounted: container !== null,
      running: session.snapshot().running, frames: history.frames()
    };
  }

  return Object.freeze({
    channels: channels, createBuffer: session.createBuffer, createRelativeClock: session.createRelativeClock,
    normalizeFrame: session.normalizeFrame, sampleFrame: session.sampleFrame, seriesFor: seriesFor,
    pathFor: pathFor, areaFor: areaFor, extentFor: extentFor,
    render: render, mount: mount, unmount: unmount, setContext: setContext,
    ingest: session.ingest, snapshot: snapshot
  });
});
