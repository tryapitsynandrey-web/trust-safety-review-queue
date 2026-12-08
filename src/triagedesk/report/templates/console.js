(() => {
  'use strict';

  const key = 'triagedesk-demo-decisions';
  const dataNode = document.getElementById('console-data');
  const listNode = document.getElementById('queue-list');
  const cardNode = document.getElementById('item-card');
  const statusNode = document.getElementById('status');
  const countNode = document.getElementById('decision-count');
  const totalNode = document.getElementById('queue-total');
  const liveNode = document.getElementById('announcement');
  let payload;

  try {
    payload = JSON.parse(dataNode.textContent);
    if (!Array.isArray(payload.items) || !Array.isArray(payload.policy.clauses)) {
      throw new Error('Invalid sample data');
    }
  } catch (_error) {
    statusNode.hidden = false;
    statusNode.textContent = 'The review sample could not be loaded. Please reload this page or regenerate the report.';
    document.querySelector('.workbench').hidden = true;
    document.querySelector('.filter-bar').hidden = true;
    document.querySelector('.shortcut-legend').hidden = true;
    document.getElementById('clear-decisions').disabled = true;
    return;
  }

  const items = payload.items;
  const clauseById = new Map(payload.policy.clauses.map(clause => [clause.id, clause]));
  const shown = new Set();
  let filter = 'all';
  let selectedId = items[0]?.item_id ?? null;
  let decisions = {};

  try {
    const stored = JSON.parse(localStorage.getItem(key) || '{}');
    if (stored && typeof stored === 'object' && !Array.isArray(stored)) decisions = stored;
  } catch (_error) {
    decisions = {};
  }

  const node = (tag, className = '', value = null) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (value !== null) element.textContent = String(value);
    return element;
  };
  const appendText = (parent, tag, className, value) => parent.appendChild(node(tag, className, value));
  const button = (label, className, onClick) => {
    const element = node('button', className, label);
    element.type = 'button';
    element.addEventListener('click', onClick);
    return element;
  };
  const labelForQueue = queue => ({
    urgent: 'Urgent', specialist: 'Specialist', standard: 'Standard', auto_close: 'Auto-closed'
  })[queue] || queue;
  const labelForAction = action => ({
    remove: 'Remove', label: 'Label', no_action: 'No action', escalate: 'Escalate'
  })[action] || action;
  const fixed = (value, places = 1) => Number(value).toFixed(places);
  const owns = (object, property) => Object.prototype.hasOwnProperty.call(object, property);
  const visibleItems = () => filter === 'all' ? items : items.filter(item => item.queue === filter);
  const announce = message => { liveNode.textContent = message; };
  const badge = queue => node('span', `queue-badge ${queue}`, labelForQueue(queue));

  function choose(id) {
    selectedId = id;
    render();
    document.getElementById('detail-heading')?.focus();
  }

  function move(step) {
    const visible = visibleItems();
    if (!visible.length) return;
    const index = visible.findIndex(item => item.item_id === selectedId);
    const next = index < 0 ? 0 : (index + step + visible.length) % visible.length;
    choose(visible[next].item_id);
  }

  function decide(action) {
    if (selectedId === null) return;
    const currentId = selectedId;
    const next = visibleItems();
    const index = next.findIndex(item => item.item_id === currentId);
    const previous = decisions[currentId];
    decisions[currentId] = { action, at: new Date().toISOString() };
    try {
      localStorage.setItem(key, JSON.stringify(decisions));
    } catch (_error) {
      if (previous) decisions[currentId] = previous;
      else delete decisions[currentId];
      announce('Decision could not be saved in this browser. Check local storage access.');
      return;
    }
    if (next.length > 1) selectedId = next[(index + 1) % next.length].item_id;
    render();
    announce(`Item ${currentId}: ${labelForAction(action)} saved. ${next.length > 1 ? `Moved to item ${selectedId}.` : ''}`);
    document.getElementById('detail-heading')?.focus();
  }

  function renderList(visible) {
    listNode.replaceChildren();
    totalNode.textContent = String(visible.length);
    if (!visible.length) {
      appendText(listNode, 'p', 'empty', items.length ? 'No items in this queue.' : 'No items in this sample.');
      return;
    }
    for (const item of visible) {
      const row = button('', 'queue-row', () => choose(item.item_id));
      row.setAttribute('aria-current', String(item.item_id === selectedId));
      row.setAttribute('aria-label', `Item ${item.item_id}, ${labelForQueue(item.queue)}, severity ${item.severity}, priority ${fixed(item.priority)}`);
      const top = node('span', 'queue-row-top');
      top.appendChild(badge(item.queue));
      appendText(top, 'span', 'mono muted', `#${item.item_id}`);
      row.appendChild(top);
      const meta = node('span', 'queue-row-meta');
      appendText(meta, 'span', '', `Severity ${item.severity}`);
      appendText(meta, 'span', 'mono', `Priority ${fixed(item.priority)}`);
      if (decisions[item.item_id]) appendText(meta, 'span', 'decided-marker', 'Decided');
      row.appendChild(meta);
      const hidden = item.high_severity && !shown.has(item.item_id);
      appendText(row, 'span', 'queue-preview', hidden ? 'Hidden: high severity' : String(item.text).slice(0, 80));
      listNode.appendChild(row);
    }
  }

  function metric(parent, title, value) {
    const box = node('div', 'metric');
    appendText(box, 'dt', '', title);
    appendText(box, 'dd', 'metric-value', value);
    parent.appendChild(box);
  }

  function renderCard(item) {
    cardNode.replaceChildren();
    if (!item) {
      appendText(cardNode, 'p', 'empty', items.length ? 'No items in this queue.' : 'No items in this sample.');
      return;
    }
    const card = node('article', 'detail-content');
    const top = node('div', 'detail-top');
    const title = node('div');
    const heading = node('h2', '', `Item #${item.item_id}`);
    heading.id = 'detail-heading';
    heading.tabIndex = -1;
    title.appendChild(heading);
    appendText(title, 'span', 'muted', `Policy ${payload.policy.version}`);
    top.append(title, badge(item.queue));
    card.appendChild(top);

    const comment = node('section');
    appendText(comment, 'h3', '', 'Comment');
    const hidden = item.high_severity && !shown.has(item.item_id);
    const commentText = node('p', `comment-text${hidden ? ' blurred' : ''}`, item.text);
    if (hidden) commentText.setAttribute('aria-hidden', 'true');
    comment.appendChild(commentText);
    if (item.high_severity) {
      const reveal = node('div', 'reveal-row');
      const showButton = button(hidden ? 'Show text' : 'Hide text', 'button button-quiet', () => {
        if (shown.has(item.item_id)) shown.delete(item.item_id);
        else shown.add(item.item_id);
        render();
        cardNode.querySelector('.reveal-row button')?.focus();
      });
      showButton.setAttribute('aria-pressed', String(!hidden));
      reveal.appendChild(showButton);
      if (hidden) appendText(reveal, 'span', 'privacy-hint', 'High-severity text is hidden.');
      comment.appendChild(reveal);
    }
    card.appendChild(comment);

    const metrics = node('dl', 'metrics');
    metric(metrics, 'Severity', item.severity);
    metric(metrics, 'Priority', fixed(item.priority));
    metric(metrics, 'Reports', item.reports);
    metric(metrics, 'Reach', item.reach);
    metric(metrics, 'Arrival', item.arrival.replace('T', ' '));
    card.appendChild(metrics);

    const signals = node('section', 'detail-section');
    appendText(signals, 'h3', '', 'Signals');
    const threshold = Math.max(0, Math.min(1, Number(payload.policy.signal_threshold)));
    for (const [attribute, rawValue] of Object.entries(item.signals)) {
      const value = Math.max(0, Math.min(1, Number(rawValue)));
      const group = node('div', 'signal');
      const signalHead = node('div', 'signal-head');
      appendText(signalHead, 'strong', '', attribute);
      appendText(signalHead, 'span', 'mono', fixed(value, 3));
      group.appendChild(signalHead);
      const track = node('div', 'signal-track');
      track.setAttribute('role', 'img');
      track.setAttribute('aria-label', `${attribute}: ${fixed(value, 3)} of 1; policy threshold ${fixed(threshold, 3)}`);
      const fill = node('div', 'signal-fill');
      fill.style.width = `${value * 100}%`;
      const tick = node('span', 'signal-tick');
      tick.style.left = `${threshold * 100}%`;
      track.append(fill, tick);
      group.appendChild(track);
      signals.appendChild(group);
    }
    appendText(signals, 'p', 'threshold-note', `Dark tick marks policy threshold ${fixed(threshold, 3)}.`);
    card.appendChild(signals);

    const clauses = node('section', 'detail-section');
    appendText(clauses, 'h3', '', 'Clauses that fired');
    if (!item.clause_ids.length) appendText(clauses, 'p', 'muted', 'None.');
    else {
      const entries = node('ul', 'clause-list');
      for (const id of item.clause_ids) {
        const clause = clauseById.get(id);
        const entry = node('li');
        appendText(entry, 'span', 'clause-id', id);
        entry.appendChild(document.createTextNode(` · ${clause?.title || 'Unknown clause'} · ${labelForAction(clause?.action || 'unknown')}`));
        entries.appendChild(entry);
      }
      clauses.appendChild(entries);
    }
    card.appendChild(clauses);

    const assistant = node('section', 'detail-section');
    appendText(assistant, 'h3', '', 'Assistant suggestion');
    const box = node('div', 'assistant-box');
    appendText(box, 'p', 'action-name', labelForAction(item.assistant.action));
    const cited = item.assistant.clause_ids.map(id => `${id} — ${clauseById.get(id)?.title || 'Unknown clause'}`);
    appendText(box, 'p', '', `Cited clauses: ${cited.length ? cited.join('; ') : 'None'}`);
    appendText(box, 'p', 'mono', `Confidence: ${fixed(Number(item.assistant.confidence) * 100, 1)}%`);
    if (item.assistant.escalate) appendText(box, 'p', '', 'Escalates');
    appendText(box, 'p', 'muted', 'Suggestion only. A reviewer decides.');
    assistant.appendChild(box);
    card.appendChild(assistant);

    const history = node('section', 'detail-section');
    appendText(history, 'h3', '', 'Decision context');
    appendText(history, 'p', '', `Simulated reviewer decision from seeded week: ${item.simulated_decision === null ? 'Not available' : labelForAction(item.simulated_decision)}`);
    if (decisions[item.item_id]) appendText(history, 'p', 'decided-marker', `Your demo decision: ${labelForAction(decisions[item.item_id].action)}`);
    card.appendChild(history);

    const actions = node('section', 'detail-section');
    appendText(actions, 'h3', '', 'Your demo decision');
    const actionRow = node('div', 'actions');
    for (const [action, label] of [['remove', 'Remove (r)'], ['label', 'Label (l)'], ['no_action', 'No action (n)'], ['escalate', 'Escalate (e)']]) {
      actionRow.appendChild(button(label, action === 'remove' ? 'button' : 'button button-quiet', () => decide(action)));
    }
    actionRow.appendChild(button('Accept suggestion (a)', 'button button-quiet', () => decide(item.assistant.action)));
    actions.appendChild(actionRow);
    const navigation = node('div', 'navigation');
    navigation.append(button('Previous item (k / ↑)', 'button button-quiet', () => move(-1)), button('Next item (j / ↓)', 'button button-quiet', () => move(1)));
    actions.appendChild(navigation);
    card.appendChild(actions);
    cardNode.appendChild(card);
  }

  function render() {
    const visible = visibleItems();
    if (visible.length && !visible.some(item => item.item_id === selectedId)) selectedId = visible[0].item_id;
    if (!visible.length) selectedId = null;
    const count = items.filter(item => owns(decisions, item.item_id)).length;
    countNode.textContent = `You decided ${count} of ${items.length} (demo)`;
    for (const control of document.querySelectorAll('.filter-button')) {
      control.setAttribute('aria-pressed', String(control.dataset.filter === filter));
    }
    renderList(visible);
    renderCard(visible.find(item => item.item_id === selectedId));
  }

  for (const control of document.querySelectorAll('.filter-button')) {
    control.addEventListener('click', () => { filter = control.dataset.filter; render(); });
  }
  document.getElementById('clear-decisions').addEventListener('click', () => {
    try { localStorage.removeItem(key); }
    catch (_error) { announce('Demo decisions could not be cleared from this browser.'); return; }
    decisions = {};
    render();
    announce('Your demo decisions were cleared.');
  });
  document.addEventListener('keydown', event => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const target = event.target;
    if (target instanceof Element && (target.closest('input, textarea, select, [contenteditable="true"]'))) return;
    const item = visibleItems().find(entry => entry.item_id === selectedId);
    if (!item) return;
    const actions = { r: 'remove', l: 'label', n: 'no_action', e: 'escalate', a: item.assistant.action };
    if (owns(actions, event.key.toLowerCase())) {
      event.preventDefault();
      decide(actions[event.key.toLowerCase()]);
    } else if (event.key === 'j' || event.key === 'ArrowDown') {
      event.preventDefault();
      move(1);
    } else if (event.key === 'k' || event.key === 'ArrowUp') {
      event.preventDefault();
      move(-1);
    }
  });
  render();
})();
