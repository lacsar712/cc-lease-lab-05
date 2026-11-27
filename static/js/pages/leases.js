async function 填池下拉(sel) {
  const rows = await 租约台.getJSON('/api/资源池');
  sel.innerHTML = '';
  const 停用 = [];
  for (const r of rows) {
    if (!r.启用) {
      停用.push(r.名称 + ' (' + r.池键 + ')');
      continue;
    }
    const o = document.createElement('option');
    o.value = r.池键;
    o.textContent = r.名称 + ' (' + r.池键 + ')';
    sel.appendChild(o);
  }
  const 提示 = document.getElementById('停用池提示');
  if (提示) {
    提示.textContent = 停用.length
      ? '停用池不可申领：' + 停用.join('、')
      : '';
  }
}

async function 刷新租约() {
  const st = document.getElementById('状态筛').value;
  const url = st ? '/api/租约?状态=' + encodeURIComponent(st) : '/api/租约';
  const rows = await 租约台.getJSON(url);
  const tb = document.getElementById('租约表');
  tb.innerHTML = '';
  for (const r of rows) {
    const tr = document.createElement('tr');
    const act = r.状态 === '待生效'
      ? '<button class="按钮" data-id="' + 租约台.安全文本(r.租约号) + '">激活</button>'
      : '';
    tr.innerHTML =
      '<td>' + 租约台.安全文本(r.租约号) + '</td>' +
      '<td>' + 租约台.安全文本(r.租户) + '</td>' +
      '<td>' + 租约台.安全文本(r.池键) + '</td>' +
      '<td>' + 租约台.状态徽章(r.状态) + '</td>' +
      '<td>' + 租约台.安全文本(租约台.格式化时刻(r.到期时刻)) + '</td>' +
      '<td>' + act + '</td>';
    tb.appendChild(tr);
  }
  tb.querySelectorAll('button').forEach((b) => {
    b.onclick = async () => {
      await 租约台.postJSON('/api/租约/激活', { 租约号: b.dataset.id });
      await 刷新租约();
    };
  });
}

document.getElementById('申领钮').onclick = async () => {
  const msg = document.getElementById('申领消息');
  try {
    const row = await 租约台.postJSON('/api/租约/申领', {
      池键: document.getElementById('申领池').value,
      租户: document.getElementById('申领租户').value,
      租期分钟: Number(document.getElementById('申领分钟').value),
      立即生效: document.getElementById('申领立即').value === '1',
    });
    msg.className = '消息';
    msg.textContent = '已申领 ' + row.租约号 + ' 状态 ' + row.状态;
    await 刷新租约();
    await 填池下拉(document.getElementById('申领池'));
  } catch (e) {
    msg.className = '消息 拒申消息';
    let 拒 = '';
    try {
      const 回 = await 租约台.getJSON('/api/停用两轨');
      const 切 = (回.切流轨 || []).filter((r) => r.动作 === '拒申')[0];
      const 影 = (回.影子轨 || [])[0];
      if (切) {
        拒 = '｜拒因 ' + (切.拒因 || '') + ' · 切流流水 ' + 切.流水号 +
          (影 ? ' · 影子 ' + 影.租约号 + '（只读归档，来源 ' + 影.来源 + '）' : '');
      }
    } catch (_) { /* 两轨不可读时仍报原错误 */ }
    msg.textContent = e.message + 拒;
    await 刷新租约();
  }
};

document.getElementById('刷新钮').onclick = () => 刷新租约();
document.getElementById('状态筛').onchange = () => 刷新租约();

填池下拉(document.getElementById('申领池'));
刷新租约();