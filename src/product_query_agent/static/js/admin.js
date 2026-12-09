let adminToken = localStorage.getItem('pqa_token') || '';

function adminHeaders() {
  return adminToken ? {'Authorization': `Bearer ${adminToken}`} : {};
}

async function adminLogin() {
  const status = document.getElementById('adminAuthStatus');
  status.textContent = '登录中...';
  try {
    const resp = await fetch('/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        user_id: document.getElementById('adminUser').value.trim(),
        password: document.getElementById('adminPassword').value,
      }),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    adminToken = data.access_token;
    localStorage.setItem('pqa_token', adminToken);
    status.textContent = '已登录';
    await loadStats();
  } catch (e) {
    adminToken = '';
    localStorage.removeItem('pqa_token');
    status.textContent = '登录失败：' + e.message;
  }
}

async function loadStats() {
  const response = await fetch('/admin/stats?days=7', {headers: adminHeaders()});
  const data = await response.json();
  if (!response.ok || data.error) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }

  const trend = data.trend || [];
  const totalOk = trend.reduce((sum, item) => sum + (item.ok_cnt || 0), 0);
  const totalErr = trend.reduce((sum, item) => sum + (item.err_cnt || 0), 0);
  document.getElementById('kpi-total').textContent = totalOk + totalErr;
  document.getElementById('kpi-ok').textContent = totalOk;
  document.getElementById('kpi-err').textContent = totalErr;
  document.getElementById('kpi-good').textContent = data.feedback.good_rate;

  const trendChart = echarts.init(document.getElementById('chart-trend'));
  trendChart.setOption({
    tooltip: {trigger: 'axis'},
    legend: {data: ['成功', '错误', '平均耗时(ms)']},
    xAxis: {type: 'category', data: trend.map((item) => item.d)},
    yAxis: [{type: 'value', name: '次数'}, {type: 'value', name: 'ms'}],
    series: [
      {name: '成功', type: 'bar', data: trend.map((item) => item.ok_cnt)},
      {name: '错误', type: 'bar', data: trend.map((item) => item.err_cnt)},
      {
        name: '平均耗时(ms)', type: 'line', yAxisIndex: 1,
        data: trend.map((item) => item.avg_ms),
      },
    ],
  });

  const toolsChart = echarts.init(document.getElementById('chart-tools'));
  toolsChart.setOption({
    tooltip: {trigger: 'item'},
    series: [{
      type: 'pie', radius: '70%',
      data: Object.entries(data.tools_usage).map(([name, value]) => ({name, value})),
    }],
  });

  document.querySelector('#tbl-top tbody').innerHTML = (data.top_questions || [])
    .map((item) => `<tr><td>${escapeHtml(item.question.slice(0, 60))}</td><td>${item.cnt}</td></tr>`)
    .join('');

  document.querySelector('#tbl-bad tbody').innerHTML = (data.bad_cases || [])
    .map((item) => `<tr><td>${escapeHtml((item.question || '').slice(0, 40))}</td>` +
      `<td>${escapeHtml((item.comment || '-').slice(0, 40))}</td></tr>`)
    .join('') || '<tr><td colspan="2">暂无差评</td></tr>';
}

function escapeHtml(value) {
  const div = document.createElement('div');
  div.textContent = value;
  return div.innerHTML;
}

async function startAdminPage() {
  try {
    await loadStats();
  } catch (e) {
    console.error('加载看板数据失败', e);
  }
  setInterval(() => {
    loadStats().catch((e) => console.error('刷新看板数据失败', e));
  }, 30000);
}

startAdminPage();
