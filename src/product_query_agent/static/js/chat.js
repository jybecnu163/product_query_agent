const chatArea = document.getElementById('chatArea');
let hasMessages = false;
let lastQuestion = '';
let currentConfig = null;
let authToken = localStorage.getItem('pqa_token') || '';

function clearChat() {
  chatArea.innerHTML = `
    <div class="empty">
      <div class="empty-icon">💬</div>
      输入问题开始测试<br>
      <small>试试问：“iPhone 的库存和价格是多少？”</small>
    </div>`;
  hasMessages = false;
}

function applyPreset(type) {
  const presets = {
    admin: ['admin_001', 'admin123'],
    'user-mac': ['user_mac_001', 'user123'],
    'user-none': ['user_none_001', 'user123'],
  };
  const preset = presets[type];
  if (!preset) return;
  document.getElementById('userId').value = preset[0];
  document.getElementById('password').value = preset[1];
}

async function login() {
  const status = document.getElementById('authStatus');
  const userId = document.getElementById('userId').value.trim();
  const password = document.getElementById('password').value;
  status.textContent = '登录中...';
  try {
    const resp = await fetch('/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({user_id: userId, password: password}),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    authToken = data.access_token;
    localStorage.setItem('pqa_token', authToken);
    status.textContent = `已登录：${userId}`;
  } catch (e) {
    authToken = '';
    localStorage.removeItem('pqa_token');
    status.textContent = '登录失败：' + e.message;
  }
}

function authHeaders() {
  const headers = {'Content-Type': 'application/json'};
  if (authToken) headers['Authorization'] = `Bearer ${authToken}`;
  return headers;
}

function removeEmpty() {
  if (!hasMessages) {
    chatArea.innerHTML = '';
    hasMessages = true;
  }
}

function addMessage(role, content, opts = {}) {
  removeEmpty();
  const div = document.createElement('div');
  div.className = 'message ' + role;

  const avatar = document.createElement('div');
  avatar.className = 'avatar ' + role;
  avatar.textContent = role === 'user' ? '👤' : role === 'agent' ? '🤖' : '⚙';

  const bubble = document.createElement('div');
  bubble.className = 'bubble' + (opts.typing ? ' typing' : '');
  bubble.textContent = content;

  const wrapper = document.createElement('div');
  wrapper.style.flex = '1';
  wrapper.appendChild(bubble);

  if (opts.meta) {
    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.textContent = opts.meta;
    wrapper.appendChild(meta);
  }

  if (role === 'agent' && !opts.typing) {
    const feedbackBar = document.createElement('div');
    feedbackBar.className = 'feedback-bar';
    feedbackBar.innerHTML = `
      <button class="fb-btn" data-rating="1">👍</button>
      <button class="fb-btn" data-rating="-1">👎</button>
      <span class="fb-done" style="display:none;">感谢反馈</span>`;
    wrapper.appendChild(feedbackBar);
    feedbackBar.querySelectorAll('.fb-btn').forEach((button) => {
      button.onclick = async () => {
        await submitFeedback(button.dataset.rating, bubble.textContent);
        feedbackBar.querySelectorAll('.fb-btn').forEach((b) => { b.style.display = 'none'; });
        feedbackBar.querySelector('.fb-done').style.display = 'inline';
      };
    });
  }

  div.appendChild(avatar);
  div.appendChild(wrapper);
  chatArea.appendChild(div);
  chatArea.scrollTop = chatArea.scrollHeight;
  return bubble;
}

async function submitFeedback(rating, answer) {
  try {
    await fetch('/feedback', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        thread_id: currentConfig.thread_id,
        question: lastQuestion,
        answer: answer,
        rating: Number(rating),
      }),
    });
  } catch (e) {
    console.error('提交反馈失败', e);
  }
}

function setStatus(state, text) {
  document.getElementById('statusDot').className = 'dot ' + state;
  document.getElementById('statusText').textContent = text;
}

function setButtonsDisabled(disabled) {
  ['btnNormal', 'btnStream', 'btnThinking'].forEach((id) => {
    document.getElementById(id).disabled = disabled;
  });
}

function getRequestConfig() {
  const question = document.getElementById('question').value.trim();
  if (!question) {
    alert('请输入问题');
    return null;
  }
  if (!authToken) {
    alert('请先登录并获取凭证');
    return null;
  }
  currentConfig = {
    question,
    thread_id: document.getElementById('threadId').value.trim() || 'default',
  };
  return currentConfig;
}

function startTimer() {
  const start = Date.now();
  const el = document.getElementById('timer');
  const timer = setInterval(() => {
    el.textContent = `⏱ ${((Date.now() - start) / 1000).toFixed(1)}s`;
  }, 100);
  return () => { clearInterval(timer); el.textContent = ''; };
}

async function readSSE(response, onData) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, {stream: true});
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      onData(line.slice(6));
    }
  }
}

function startRequest(cfg, label) {
  addMessage('user', cfg.question);
  setButtonsDisabled(true);
  setStatus('busy', label);
  const stopTimer = startTimer();
  const bubble = addMessage('agent', '', {typing: true, meta: label});
  return {bubble, stopTimer};
}

function finishRequest(stopTimer) {
  stopTimer();
  setButtonsDisabled(false);
  document.getElementById('question').value = '';
}

async function sendNormal() {
  const cfg = getRequestConfig();
  if (!cfg) return;
  lastQuestion = cfg.question;
  const {bubble, stopTimer} = startRequest(cfg, '查询中...');

  try {
    const resp = await fetch('/chat', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        question: cfg.question,
        thread_id: cfg.thread_id,
      }),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}: ${await resp.text()}`);
    const data = await resp.json();
    bubble.textContent = data.answer;
    setStatus('idle', '完成');
  } catch (e) {
    bubble.textContent = '❌ 错误：' + e.message;
    setStatus('idle', '出错');
  } finally {
    bubble.classList.remove('typing');
    finishRequest(stopTimer);
  }
}

async function sendStream() {
  const cfg = getRequestConfig();
  if (!cfg) return;
  lastQuestion = cfg.question;
  const {bubble, stopTimer} = startRequest(cfg, '流式接收中...');
  let accumulated = '';

  try {
    const resp = await fetch('/chat/stream', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        question: cfg.question,
        thread_id: cfg.thread_id,
      }),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

    await readSSE(resp, (payload) => {
      if (payload === '[DONE]') {
        setStatus('idle', '完成');
        return;
      }
      if (payload.startsWith('[ERROR]')) {
        throw new Error(payload.slice(8));
      }
      accumulated += payload.startsWith('[限流]') ? payload : payload.replace(/\\n/g, '\n');
      bubble.textContent = accumulated;
      chatArea.scrollTop = chatArea.scrollHeight;
    });
    setStatus('idle', '完成');
  } catch (e) {
    bubble.textContent = accumulated + '\n\n❌ 错误：' + e.message;
    setStatus('idle', '出错');
  } finally {
    bubble.classList.remove('typing');
    finishRequest(stopTimer);
  }
}

function addThinkingPanel(wrapper) {
  const panel = document.createElement('div');
  panel.className = 'thinking-panel';
  panel.innerHTML = `
    <div class="thinking-header">
      <span class="arrow">▼</span><span>💭 思考过程</span>
    </div>
    <div class="thinking-body"></div>`;
  const header = panel.querySelector('.thinking-header');
  header.onclick = () => header.classList.toggle('collapsed');
  wrapper.appendChild(panel);
  return panel.querySelector('.thinking-body');
}

function appendThinkingStep(body, icon, text, cls = '') {
  const step = document.createElement('div');
  step.className = 'thinking-step ' + cls;
  step.innerHTML = '<span class="icon"></span><span class="text"></span>';
  step.querySelector('.icon').textContent = icon;
  step.querySelector('.text').textContent = text;
  body.appendChild(step);
  body.scrollTop = body.scrollHeight;
  return step;
}

function handleThinkingEvent(evt, thinkingBody, answerTextEl) {
  switch (evt.type) {
    case 'node_start':
      appendThinkingStep(thinkingBody, '🔹', `【${evt.label}】`, 'node');
      break;
    case 'thinking':
      appendThinkingStep(thinkingBody, '🧠', evt.content);
      break;
    case 'tool_start':
      appendThinkingStep(thinkingBody, '🔧',
        `调用工具 ${evt.name}\n参数：${JSON.stringify(evt.input, null, 2)}`, 'tool');
      break;
    case 'tool_end': {
      let output = evt.output;
      try { output = JSON.stringify(JSON.parse(evt.output), null, 2); } catch (_) { /* 非 JSON 原样显示 */ }
      appendThinkingStep(thinkingBody, '📊', `工具返回 ${evt.name}\n${output}`, 'tool-result');
      break;
    }
    case 'error':
      appendThinkingStep(thinkingBody, '❌', evt.content, 'error');
      break;
    case 'done':
      appendThinkingStep(thinkingBody, '✅', '完成');
      break;
  }
}

async function sendWithThinking() {
  const cfg = getRequestConfig();
  if (!cfg) return;
  lastQuestion = cfg.question;
  const {bubble, stopTimer} = startRequest(cfg, '思考中...');
  const thinkingBody = addThinkingPanel(bubble.parentElement);
  const answerStep = appendThinkingStep(thinkingBody, '✍️', '', 'node');
  const answerTextEl = answerStep.querySelector('.text');
  let accumulated = '';

  try {
    const resp = await fetch('/chat/stream_thinking', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        question: cfg.question,
        thread_id: cfg.thread_id,
      }),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);

    await readSSE(resp, (payload) => {
      let evt;
      try { evt = JSON.parse(payload); } catch (_) { return; }
      handleThinkingEvent(evt, thinkingBody, answerTextEl);
      if (evt.type === 'token') {
        accumulated += evt.content;
        bubble.textContent = accumulated;
        answerTextEl.textContent = accumulated;
        chatArea.scrollTop = chatArea.scrollHeight;
      }
    });
    setStatus('idle', '完成');
  } catch (e) {
    appendThinkingStep(thinkingBody, '❌', e.message, 'error');
    setStatus('idle', '出错');
  } finally {
    bubble.classList.remove('typing');
    finishRequest(stopTimer);
  }
}
