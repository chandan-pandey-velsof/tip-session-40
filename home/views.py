import json
import requests as http_requests
from django.http import HttpResponse, JsonResponse
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt

# ---------------------------------------------------------------------------
# API proxy — keeps the TIP token server-side
# ---------------------------------------------------------------------------

@csrf_exempt
def tip_api_proxy(request, path):
    """Forward browser requests to the TIP API, injecting the API key."""
    upstream_url = f"{settings.TIP_API_URL}/v1/{path}"

    headers = {
        "x-api-key": settings.TIP_API_TOKEN,
        "Content-Type": "application/json",
    }

    body = request.body if request.body else None
    method = request.method.upper()

    try:
        resp = http_requests.request(
            method,
            upstream_url,
            headers=headers,
            data=body,
            params=request.GET,
            timeout=30,
        )
        return JsonResponse(resp.json(), status=resp.status_code)
    except http_requests.RequestException as exc:
        return JsonResponse(
            {"status": False, "message": f"Proxy error: {exc}"},
            status=502,
        )
    except ValueError:
        return JsonResponse(
            resp.content.decode("utf-8", errors="replace"),
            status=resp.status_code,
            safe=False,
        )


# ---------------------------------------------------------------------------
# Main page view
# ---------------------------------------------------------------------------

USER_REQUEST = (
    "Build a page to search an examiner by name and show their "
    "allowance vs rejection bar chart."
)

HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Examiner Allowance vs Rejection — TriangleIP</title>
<link rel='stylesheet' href='/static/tip_design.css'>
<style>
  .search-row { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
  .search-row input { flex:1; min-width:220px; padding:10px 14px; border:1px solid var(--tip-border, #d0d5dd); border-radius:8px; font-size:15px; font-family:inherit; }
  .search-row input:focus { outline:none; border-color:var(--tip-primary); box-shadow:0 0 0 3px rgba(59,130,246,.15); }
  .suggestions { position:absolute; z-index:50; background:#fff; border:1px solid var(--tip-border, #d0d5dd); border-radius:8px; box-shadow:0 8px 24px rgba(0,0,0,.12); max-height:260px; overflow-y:auto; min-width:300px; }
  .suggestions .sug-item { padding:10px 14px; cursor:pointer; font-size:14px; border-bottom:1px solid #f0f0f0; }
  .suggestions .sug-item:hover { background:var(--tip-primary); color:#fff; }
  .suggestions .sug-item:last-child { border-bottom:none; }
  .chart-container { position:relative; width:100%; max-width:800px; margin:0 auto; }
  .bar-group { display:flex; align-items:flex-end; gap:48px; justify-content:center; height:320px; padding:0 20px; border-bottom:2px solid var(--tip-border, #d0d5dd); }
  .bar-pair { display:flex; align-items:flex-end; gap:8px; flex-direction:column; }
  .bar-col { display:flex; align-items:flex-end; gap:6px; }
  .bar-wrapper { display:flex; flex-direction:column; align-items:center; gap:4px; }
  .bar { border-radius:6px 6px 0 0; min-width:52px; transition:height .4s ease; position:relative; }
  .bar-allowed { background:var(--tip-primary); }
  .bar-rejected { background:#ef4444; }
  .bar-label { font-size:12px; color:var(--tip-text-secondary, #666); text-align:center; white-space:nowrap; }
  .bar-value { font-size:13px; font-weight:600; color:var(--tip-text, #333); }
  .y-axis { position:absolute; left:0; top:0; bottom:0; width:40px; display:flex; flex-direction:column-reverse; justify-content:space-between; padding-bottom:2px; }
  .y-axis span { font-size:11px; color:var(--tip-text-secondary, #666); text-align:right; padding-right:6px; }
  .chart-area { margin-left:48px; }
  .legend { display:flex; gap:24px; justify-content:center; margin-top:16px; }
  .legend-item { display:flex; align-items:center; gap:6px; font-size:13px; color:var(--tip-text-secondary, #666); }
  .legend-dot { width:14px; height:14px; border-radius:3px; }
  .pct-row { display:flex; gap:48px; justify-content:center; margin-top:8px; padding:0 20px; }
  .pct-item { min-width:52px; text-align:center; font-size:12px; color:var(--tip-text-secondary, #666); }
  .loading-spinner { display:inline-block; width:20px; height:20px; border:3px solid var(--tip-border, #d0d5dd); border-top-color:var(--tip-primary); border-radius:50%; animation:spin .6s linear infinite; }
  @keyframes spin { to { transform:rotate(360deg); } }
  .fade-in { animation:fadeIn .4s ease; }
  @keyframes fadeIn { from { opacity:0; transform:translateY(8px); } to { opacity:1; transform:translateY(0); } }
  .diagnostics-table td, .diagnostics-table th { padding:6px 10px; font-size:13px; }
</style>
</head>
<body>
<div class='tip-page'>

  <nav class='tip-navbar'>
    <a class='tip-navbar-brand' href='/'>TriangleIP</a>
  </nav>

  <h1 class='tip-page-title'>Examiner Allowance vs Rejection</h1>

  <!-- Search card -->
  <div class='tip-card' style='margin-bottom:24px;'>
    <div class='search-row' style='position:relative;'>
      <input type='text' id='examinerInput' placeholder='Type an examiner name (e.g. Smith)' autocomplete='off'>
      <button class='tip-btn tip-btn-primary' id='searchBtn' onclick='doSearch()'>Search</button>
      <div class='suggestions' id='suggestions' style='display:none;'></div>
    </div>
  </div>

  <!-- Loading indicator -->
  <div id='loadingArea' style='display:none; text-align:center; padding:40px;'>
    <span class='loading-spinner'></span>
    <span style='margin-left:10px; color:var(--tip-text-secondary);'>Loading examiner data…</span>
  </div>

  <!-- Error area -->
  <div id='errorArea' style='display:none;'>
    <div class='tip-card' style='border-left:4px solid #ef4444;'>
      <h3 style='color:#ef4444; margin:0 0 8px;'>Error</h3>
      <p id='errorText' style='margin:0; color:var(--tip-text-secondary);'></p>
    </div>
  </div>

  <!-- Results area -->
  <div id='resultsArea' style='display:none;' class='fade-in'>

    <!-- Overview stats -->
    <div class='tip-stats-row' id='statsRow' style='margin-bottom:24px;'></div>

    <!-- Bar chart card -->
    <div class='tip-card' style='margin-bottom:24px;'>
      <h2 style='margin:0 0 20px; font-size:18px;'>Allowance vs Rejection by Category</h2>
      <div class='chart-container'>
        <div class='y-axis' id='yAxis'></div>
        <div class='chart-area'>
          <div class='bar-group' id='barGroup'></div>
          <div class='pct-row' id='pctRow'></div>
          <div style='display:flex; gap:48px; justify-content:center; padding:0 20px; margin-top:4px;' id='catLabels'></div>
        </div>
      </div>
      <div class='legend'>
        <div class='legend-item'><div class='legend-dot' style='background:var(--tip-primary);'></div> Allowed</div>
        <div class='legend-item'><div class='legend-dot' style='background:#ef4444;'></div> Rejected</div>
      </div>
    </div>

    <!-- Totals card -->
    <div class='tip-card' id='totalsCard' style='margin-bottom:24px;'></div>
  </div>

  <!-- Diagnostics -->
  <div class='tip-card' style='margin-top:32px;'>
    <details>
      <summary style='cursor:pointer; font-weight:600; font-size:15px;'>Diagnostics</summary>
      <div style='margin-top:12px;'>
        <table class='tip-table diagnostics-table' style='width:100%;'>
          <thead>
            <tr><th style='width:180px;'>Item</th><th>Value</th></tr>
          </thead>
          <tbody id='diagBody'>
            <tr><td>Request</td><td>""" + USER_REQUEST.replace("'", "&#39;") + """</td></tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>

</div>

<script>
// ---- State ----
let selectedExaminer = '';
let debounceTimer = null;

// ---- Suggest autocomplete ----
const input = document.getElementById('examinerInput');
const sugBox = document.getElementById('suggestions');

input.addEventListener('input', function() {
  const q = this.value.trim();
  if (q.length < 2) { sugBox.style.display = 'none'; return; }
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => fetchSuggestions(q), 250);
});

input.addEventListener('keydown', function(e) {
  if (e.key === 'Enter') { e.preventDefault(); doSearch(); }
});

document.addEventListener('click', function(e) {
  if (!sugBox.contains(e.target) && e.target !== input) sugBox.style.display = 'none';
});

async function fetchSuggestions(q) {
  try {
    const resp = await fetch('/tip-api/examiner/suggest?q=' + encodeURIComponent(q));
    const json = await resp.json();
    if (json.status && json.data && json.data.length) {
      sugBox.innerHTML = json.data.map(d =>
        '<div class="sug-item" data-name="' + d.text.replace(/"/g, '&quot;') + '">' + d.text + '</div>'
      ).join('');
      sugBox.style.display = 'block';
      sugBox.querySelectorAll('.sug-item').forEach(el => {
        el.addEventListener('click', function() {
          input.value = this.dataset.name;
          selectedExaminer = this.dataset.name;
          sugBox.style.display = 'none';
          doSearch();
        });
      });
    } else {
      sugBox.style.display = 'none';
    }
  } catch(e) { sugBox.style.display = 'none'; }
}

// ---- Search ----
async function doSearch() {
  const name = input.value.trim();
  if (!name) return;
  selectedExaminer = name;
  sugBox.style.display = 'none';

  document.getElementById('loadingArea').style.display = 'block';
  document.getElementById('errorArea').style.display = 'none';
  document.getElementById('resultsArea').style.display = 'none';

  const diagCalls = [];

  try {
    // Fetch overview + allowance-rate in parallel
    const [overviewResp, allowanceResp] = await Promise.all([
      fetch('/tip-api/examiner/overview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ examiner_name: name })
      }),
      fetch('/tip-api/examiner/allowance-rate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ examiner_name: name })
      })
    ]);

    const overview = await overviewResp.json();
    const allowance = await allowanceResp.json();

    diagCalls.push(
      { method: 'POST', path: '/tip-api/examiner/overview', input: JSON.stringify({examiner_name: name}), status: overviewResp.status },
      { method: 'POST', path: '/tip-api/examiner/allowance-rate', input: JSON.stringify({examiner_name: name}), status: allowanceResp.status }
    );

    if (!overview.status) throw new Error(overview.message || 'Overview API returned an error');
    if (!allowance.status) throw new Error(allowance.message || 'Allowance-rate API returned an error');

    renderOverview(overview.data);
    renderChart(allowance.data);
    renderDiagnostics(diagCalls, overview.data, allowance.data);

    document.getElementById('loadingArea').style.display = 'none';
    document.getElementById('resultsArea').style.display = 'block';

  } catch(err) {
    document.getElementById('loadingArea').style.display = 'none';
    document.getElementById('errorArea').style.display = 'block';
    document.getElementById('errorText').textContent = err.message;
    renderDiagnostics(diagCalls, null, null, err.message);
  }
}

// ---- Render overview stats ----
function renderOverview(data) {
  const p = data.ex_rule.profile;
  const oa = data.ex_rule.oa;
  const pend = data.ex_rule.pendency;

  document.getElementById('statsRow').innerHTML = `
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Examiner</div>
      <div class='tip-card-value'>${esc(p.name || '—')}</div>
    </div>
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Total Applications</div>
      <div class='tip-card-value'>${p.total || 0}</div>
    </div>
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Grant Rate</div>
      <div class='tip-card-value'>${p.grant_rate_text || 0}%</div>
    </div>
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Avg Pendency</div>
      <div class='tip-card-value'>${esc(pend.average || '—')}</div>
    </div>
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Avg Office Actions</div>
      <div class='tip-card-value'>${oa.average_oa || 0}</div>
    </div>
    <div class='tip-card'>
      <div style='font-size:13px;color:var(--tip-text-secondary);margin-bottom:4px;'>Experience (yrs)</div>
      <div class='tip-card-value'>${p.experience || 0}</div>
    </div>
  `;
}

// ---- Render bar chart ----
function renderChart(data) {
  const a = data.ex_rule.allowance.allowance;
  const r = data.ex_rule.allowance.allowance_rej;
  const cats = a.categories;
  const aSeries = a.series;
  const rSeries = r.series;
  const aPct = a.series_percentage;
  const rPct = r.series_percentage;

  const maxVal = Math.max(...aSeries, ...rSeries, 1);
  const niceMax = Math.ceil(maxVal / 50) * 50 || 50;

  // Y-axis
  const ySteps = 5;
  let yHtml = '';
  for (let i = 0; i <= ySteps; i++) {
    yHtml += '<span>' + Math.round(niceMax / ySteps * i) + '</span>';
  }
  document.getElementById('yAxis').innerHTML = yHtml;

  // Bars
  let barHtml = '';
  let pctHtml = '';
  let catHtml = '';
  for (let i = 0; i < cats.length; i++) {
    const aH = Math.max((aSeries[i] / niceMax) * 300, 2);
    const rH = Math.max((rSeries[i] / niceMax) * 300, 2);
    barHtml += `
      <div class='bar-pair'>
        <div class='bar-col'>
          <div class='bar-wrapper'>
            <div class='bar-value'>${aSeries[i]}</div>
            <div class='bar bar-allowed' style='height:${aH}px;'></div>
          </div>
          <div class='bar-wrapper'>
            <div class='bar-value'>${rSeries[i]}</div>
            <div class='bar bar-rejected' style='height:${rH}px;'></div>
          </div>
        </div>
      </div>`;
    pctHtml += `<div class='pct-item'>${aPct[i]}% / ${rPct[i]}%</div>`;
    catHtml += `<div class='bar-label' style='min-width:52px;text-align:center;'>${esc(cats[i])}</div>`;
  }
  document.getElementById('barGroup').innerHTML = barHtml;
  document.getElementById('pctRow').innerHTML = pctHtml;
  document.getElementById('catLabels').innerHTML = catHtml;

  // Totals
  document.getElementById('totalsCard').innerHTML = `
    <div style='display:flex;gap:32px;flex-wrap:wrap;'>
      <div>
        <span style='font-size:13px;color:var(--tip-text-secondary);'>Total Allowed</span>
        <div class='tip-card-value' style='color:var(--tip-primary);'>${a.total}</div>
      </div>
      <div>
        <span style='font-size:13px;color:var(--tip-text-secondary);'>Total Rejected</span>
        <div class='tip-card-value' style='color:#ef4444;'>${r.total}</div>
      </div>
    </div>
  `;
}

// ---- Diagnostics ----
function renderDiagnostics(calls, overviewData, allowanceData, errorMsg) {
  const tbody = document.getElementById('diagBody');
  let html = '<tr><td>Request</td><td>' + esc(USER_REQUEST) + '</td></tr>';

  // API calls
  calls.forEach((c, i) => {
    html += `<tr><td>API Call ${i+1}</td><td>${c.method} ${esc(c.path)} → ${c.status}</td></tr>`;
    html += `<tr><td>Input Params ${i+1}</td><td><code>${esc(c.input)}</code></td></tr>`;
  });

  // Output params
  if (overviewData) {
    const p = overviewData.ex_rule.profile;
    html += `<tr><td>Output: profile.name</td><td>${esc(p.name)}</td></tr>`;
    html += `<tr><td>Output: profile.total</td><td>${p.total}</td></tr>`;
    html += `<tr><td>Output: profile.grant_rate_text</td><td>${p.grant_rate_text}</td></tr>`;
    html += `<tr><td>Output: pendency.average</td><td>${esc(overviewData.ex_rule.pendency.average)}</td></tr>`;
    html += `<tr><td>Output: oa.average_oa</td><td>${overviewData.ex_rule.oa.average_oa}</td></tr>`;
  }
  if (allowanceData) {
    const a = allowanceData.ex_rule.allowance.allowance;
    const r = allowanceData.ex_rule.allowance.allowance_rej;
    html += `<tr><td>Output: allowance.categories</td><td>${esc(JSON.stringify(a.categories))}</td></tr>`;
    html += `<tr><td>Output: allowance.series</td><td>${esc(JSON.stringify(a.series))}</td></tr>`;
    html += `<tr><td>Output: allowance.total</td><td>${a.total}</td></tr>`;
    html += `<tr><td>Output: allowance_rej.series</td><td>${esc(JSON.stringify(r.series))}</td></tr>`;
    html += `<tr><td>Output: allowance_rej.total</td><td>${r.total}</td></tr>`;
  }
  if (errorMsg) {
    html += `<tr><td>Error</td><td style='color:#ef4444;'>${esc(errorMsg)}</td></tr>`;
  }

  // Field mapping
  html += '<tr><td colspan="2" style="font-weight:600;padding-top:12px;">Field Mapping</td></tr>';
  html += '<tr><td>data.ex_rule.profile.name</td><td>→ Examiner stat card</td></tr>';
  html += '<tr><td>data.ex_rule.profile.total</td><td>→ Total Applications stat card</td></tr>';
  html += '<tr><td>data.ex_rule.profile.grant_rate_text</td><td>→ Grant Rate stat card</td></tr>';
  html += '<tr><td>data.ex_rule.pendency.average</td><td>→ Avg Pendency stat card</td></tr>';
  html += '<tr><td>data.ex_rule.oa.average_oa</td><td>→ Avg Office Actions stat card</td></tr>';
  html += '<tr><td>data.ex_rule.allowance.allowance.categories</td><td>→ Bar chart X-axis labels</td></tr>';
  html += '<tr><td>data.ex_rule.allowance.allowance.series</td><td>→ Allowed bar heights</td></tr>';
  html += '<tr><td>data.ex_rule.allowance.allowance_rej.series</td><td>→ Rejected bar heights</td></tr>';
  html += '<tr><td>data.ex_rule.allowance.allowance.total</td><td>→ Total Allowed card</td></tr>';
  html += '<tr><td>data.ex_rule.allowance.allowance_rej.total</td><td>→ Total Rejected card</td></tr>';

  tbody.innerHTML = html;
}

// ---- Helpers ----
function esc(s) {
  if (s == null) return '—';
  const d = document.createElement('div');
  d.textContent = String(s);
  return d.innerHTML;
}
</script>
</body>
</html>
"""


def index(request):
    """Examiner Allowance vs Rejection search page."""
    return HttpResponse(HTML_TEMPLATE, content_type="text/html")
