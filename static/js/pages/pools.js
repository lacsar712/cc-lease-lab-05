async function 刷新池表() {
  const rows = await 租约台.getJSON('/api/资源池');
  const 两轨 = await 租约台.getJSON('/api/停用两轨');
  const tb = document.getElementById('池表');
  tb.innerHTML = '';
  for (const r of rows) {
    const ratio = 租约台.占用比(r.已占, r.容量);
    const tr = document.createElement('tr');
    const 灯 = r.启用
      ? '<span class="徽章 生效中">启用</span>'
      : '<span class="徽章 已停用">停用</span>';
    const 拒 = (r.拒申原因 || r.拒申次数)
      ? '<p class="说明 拒申说明">拒申原因：' + 租约台.安全文本(r.拒申原因 || '—') +
        '（累计 ' + 租约台.安全文本(r.拒申次数 || 0) + ' 次）</p>'
      : '';
    tr.innerHTML =
      '<td>' + 租约台.安全文本(r.池键) + '</td>' +
      '<td>' + 租约台.安全文本(r.名称) + '</td>' +
      '<td><span>' + 租约台.安全文本(ratio.label) + '</span><div class="进度条"><i style="width:' + ratio.pct + '%"></i></div></td>' +
      '<td>' + 灯 + 拒 + '</td>' +
      '<td class="工具条">' +
      '<button class="按钮" data-act="toggle" data-key="' + 租约台.安全文本(r.池键) + '" data-on="' + (r.启用 ? '0' : '1') + '">' + (r.启用 ? '禁用' : '启用') + '</button>' +
      '<button class="按钮 次" data-act="cap" data-key="' + 租约台.安全文本(r.池键) + '">+容量</button>' +
      '</td>';
    tb.appendChild(tr);
  }
  画两轨(两轨);
  tb.querySelectorAll('button').forEach((btn) => {
    btn.onclick = async () => {
      const key = btn.dataset.key;
      try {
        if (btn.dataset.act === 'toggle') {
          await 租约台.postJSON('/api/资源池/启用', { 池键: key, 启用: btn.dataset.on === '1' });
        } else {
          const row = rows.find((x) => x.池键 === key);
          const n = prompt('新容量', String((Number(row.容量) || 0) + 10));
          if (n) await 租约台.postJSON('/api/资源池/容量', { 池键: key, 容量: Number(n) });
        }
        await 刷新池表();
      } catch (e) {
        alert(e.message);
      }
    };
  });
}

function 画两轨(轨) {
  const 切 = document.getElementById('切流轨表');
  const 影 = document.getElementById('影子轨表');
  if (切) {
    切.innerHTML = '';
    for (const r of (轨.切流轨 || []).slice(0, 8)) {
      const tr = document.createElement('tr');
      tr.innerHTML =
        '<td>' + 租约台.安全文本(r.流水号) + '</td>' +
        '<td>' + 租约台.安全文本(r.动作) + '</td>' +
        '<td>' + 租约台.安全文本(r.池键) + '</td>' +
        '<td>' + 租约台.安全文本(r.租约号) + '</td>' +
        '<td>' + 租约台.安全文本(r.拒因) + '</td>';
      切.appendChild(tr);
    }
  }
  if (影) {
    影.innerHTML = '';
    for (const r of (轨.影子轨 || []).slice(0, 8)) {
      const tr = document.createElement('tr');
      tr.innerHTML =
        '<td>' + 租约台.安全文本(r.租约号) + '</td>' +
        '<td>' + 租约台.安全文本(r.池键) + '</td>' +
        '<td>' + 租约台.安全文本(r.影子状态) + '</td>' +
        '<td>' + 租约台.安全文本(r.来源) + '</td>' +
        '<td>' + (r.只读 ? '只读' : '可写') + '</td>';
      影.appendChild(tr);
    }
  }
}

function 画两轨占位() {
  const 切 = document.getElementById('切流轨表');
  const 影 = document.getElementById('影子轨表');
  const 空 = '<tr><td colspan="5" class="说明">无</td></tr>';
  if (切) 切.innerHTML = 空;
  if (影) 影.innerHTML = 空;
}

document.getElementById('登记钮').onclick = async () => {
  const msg = document.getElementById('登记消息');
  try {
    await 租约台.postJSON('/api/资源池', {
      池键: document.getElementById('新池键').value,
      名称: document.getElementById('新名称').value,
      容量: Number(document.getElementById('新容量').value),
    });
    msg.textContent = '登记成功';
    await 刷新池表();
  } catch (e) {
    msg.textContent = e.message;
  }
};

刷新池表();