'use strict';

const fs = require('node:fs');
const path = require('node:path');

const adminTemplate = fs.readFileSync(path.join(__dirname, 'admin-template.html'), 'utf8');
const languageToggle = fs.readFileSync(path.join(__dirname, 'language-toggle.html'), 'utf8');

const columns = [
  ['lottery_code', '抽奖码', 'Lottery code'],
  ['reg_code', '注册码', 'Registration code'],
  ['table_number', '桌号', 'Table'],
  ['seat_number', '座位号', 'Seat'],
  ['is_signed', '已签到', 'Checked in'],
  ['result', '中奖结果', 'Prize result'],
  ['special_claim_status', '特殊奖项领取状态', 'Special prize claimed'],
];

const titles = {
  '全部人员': 'All attendees',
  '剩余未签到人员': 'Not checked in',
  '未找到该抽奖码': 'Lottery code not found',
  '单查结果': 'Attendee details',
  '中奖名单': 'Winners',
  '高级查询 (全列过滤)': 'Advanced attendee search',
  '中奖名单（过滤版）': 'Filtered winners',
};

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function renderAdminPage(password, registrationOpen) {
  const safePassword = escapeHtml(password);
  const encodedPassword = encodeURIComponent(password);
  return adminTemplate
    .replaceAll('{{ LIGHT_CLASS }}', registrationOpen ? 'on' : 'off')
    .replaceAll('{{ ADMIN_PASSWORD }}', safePassword)
    .replaceAll('{{ ADMIN_URL_PASSWORD }}', encodedPassword)
    .replace('{{ LANGUAGE_TOGGLE_SCRIPT }}', languageToggle);
}

function renderRowsPage(rows, title, password, { advanced = false } = {}) {
  const titleEn = titles[title] || title;
  const encodedPassword = encodeURIComponent(password);
  const headers = columns.map(([, zh, en]) =>
    `<th data-zh="${escapeHtml(zh)}" data-en="${escapeHtml(en)}">${escapeHtml(zh)}</th>`
  ).join('');
  const body = rows.length
    ? rows.map((row) => `<tr>${columns.map(([key]) => {
      const value = row[key];
      if (key === 'is_signed' || key === 'special_claim_status') {
        const bool = Boolean(value);
        return `<td data-bool="${bool}">${bool ? '是' : '否'}</td>`;
      }
      return `<td>${escapeHtml(value || '')}</td>`;
    }).join('')}</tr>`).join('')
    : `<tr><td class="empty-state" colspan="${columns.length}" data-zh="没有找到匹配的记录" data-en="No matching records found">没有找到匹配的记录</td></tr>`;

  const filterScript = advanced ? `
    <script>
      $(function () {
        const table = $('#dataTable').DataTable({
          dom: 'Bfrtip',
          buttons: [{
            extend: 'csvHtml5',
            text: 'Export to CSV',
            className: 'pixel-btn',
            exportOptions: { columns: ':visible' }
          }],
          initComplete: function () {
            this.api().columns().every(function () {
              const column = this;
              const select = $('<select><option value=""></option></select>')
                .appendTo($(column.footer()).empty())
                .on('change', function () {
                  const value = $.fn.dataTable.util.escapeRegex($(this).val());
                  column.search(value ? '^' + value + '$' : '', true, false).draw();
                });
              column.data().unique().sort().each(function (value) {
                select.append($('<option>').val(value).text(value));
              });
            });
          }
        });
      });
    </script>` : '';

  const tableHead = advanced
    ? `<thead><tr>${headers}</tr></thead><tbody>${body}</tbody><tfoot><tr>${columns.map(() => '<th></th>').join('')}</tr></tfoot>`
    : `<thead><tr>${headers}</tr></thead><tbody>${body}</tbody>`;
  const advancedAssets = advanced ? `
    <link rel="stylesheet" href="https://cdn.datatables.net/1.13.6/css/jquery.dataTables.min.css">
    <link rel="stylesheet" href="https://cdn.datatables.net/buttons/2.4.2/css/buttons.dataTables.min.css">
    <script src="https://code.jquery.com/jquery-3.7.1.min.js"></script>
    <script src="https://cdn.datatables.net/1.13.6/js/jquery.dataTables.min.js"></script>
    <script src="https://cdn.datatables.net/buttons/2.4.2/js/dataTables.buttons.min.js"></script>
    <script src="https://cdn.datatables.net/buttons/2.4.2/js/buttons.html5.min.js"></script>` : '';

  const className = advanced ? 'display data-table' : 'data-table';
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(title)}</title>
  ${advancedAssets}
  <style>
    *{box-sizing:border-box}
    body{margin:0;padding:32px clamp(16px,4vw,48px);background:#170e12;color:#f8f1ed;font-family:Inter,"Segoe UI","Microsoft YaHei",sans-serif;font-size:13px}
    main{max-width:1440px;margin:0 auto}
    .page-header{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:24px}
    .eyebrow{margin:0 0 8px;color:#d9b66f;font-size:10px;letter-spacing:.16em}
    h1{margin:0;color:#fff9f4;font-size:clamp(24px,4vw,34px)}
    .back-link{display:inline-flex;align-items:center;min-height:40px;padding:0 14px;border:1px solid rgba(243,210,142,.35);border-radius:10px;color:#f3d28e;text-decoration:none}
    .table-shell{overflow-x:auto;border:1px solid rgba(255,247,239,.1);border-radius:14px;background:#281a20}
    table{width:100%;min-width:760px;border-collapse:collapse;text-align:left}
    th,td{padding:13px 15px;border-bottom:1px solid rgba(255,255,255,.08);white-space:nowrap}
    th{background:#38252c;color:#f3d28e;font-size:12px;font-weight:650}
    td{color:#e5dadd;font-size:13px}
    tr:last-child td{border-bottom:0}
    tbody tr:hover{background:rgba(255,255,255,.035)}
    .empty-state{padding:28px;color:#d5c6c8}
    .pixel-btn{display:inline-flex;align-items:center;min-height:36px;padding:0 13px;border:1px solid rgba(246,211,154,.35);border-radius:9px;background:linear-gradient(135deg,#f3d28e,#d7a85d);color:#2d1c19;cursor:pointer;font-size:12px;font-weight:700}
    tfoot th{padding:7px}
    tfoot select{width:100%;min-height:34px;background:#1d1217;color:#fff7f0}
    @media(max-width:600px){.page-header{align-items:flex-start;flex-direction:column}}
  </style>
</head>
<body data-title="${escapeHtml(title)}|${escapeHtml(titleEn)}">
  <main>
    <header class="page-header">
      <div><p class="eyebrow">2027 YEAR OF THE GOAT · ADMIN</p><h1 data-zh="${escapeHtml(title)}" data-en="${escapeHtml(titleEn)}">${escapeHtml(title)}</h1></div>
      <a class="back-link" data-zh="返回管理工作台" data-en="Back to admin console" href="/admin?password=${encodedPassword}">返回管理工作台</a>
    </header>
    <div class="table-shell"><table id="dataTable" class="${className}">${tableHead}</table></div>
  </main>
  ${filterScript}
  ${languageToggle}
</body>
</html>`;
}

module.exports = {
  escapeHtml,
  renderAdminPage,
  renderRowsPage,
};
