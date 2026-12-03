(() => {
  const board = document.getElementById("finance-board"), $ = selector => board.querySelector(selector);
  const num = value => Number(value || 0).toLocaleString("ko-KR");
  const create = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = text;
    return element;
  };
  const dateLabel = (value, time = false) => value && Number.isFinite(new Date(value).getTime())
    ? new Intl.DateTimeFormat("ko-KR", {timeZone:"Asia/Seoul",year:"numeric",month:"2-digit",day:"2-digit",...(time ? {hour:"2-digit",minute:"2-digit",hour12:false} : {})}).format(new Date(value)) : "";
  const link = (title, url, key, className = "") => {
    const element = create("a", className, title);
    if (/^https?:\/\//i.test(url || "")) element.href = url;
    element.target = "_blank"; element.rel = "noopener noreferrer";
    if (key) element.dataset.focusKey = key;
    return element;
  };
  const stateNames = {pending:"대기",processing:"처리 중",done:"완료",error:"확인 필요",unavailable:"접근 제한"};
  let overview = null, activeTab = "brief", materialPage = 1, pages = 1, timer, searchTimer;
  let controlling = false, sourceChoices = "", lastFingerprint = "", lastMaterials = "", materialSequence = 0, overviewSequence = 0;
  let windowUrls = [], hasWindow = false, pageRevision = 0;
  const clientId = globalThis.crypto?.randomUUID?.() || `page-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  async function selectPage(urls) {
    const response = await financeFetch("/api/finance-insights/page",{method:"POST",headers:{"Content-Type":"application/json"},keepalive:urls.length===0,body:JSON.stringify({urls,clientId,revision:++pageRevision})});
    if (!response.ok) throw Error("page-summary");
  }
  function releasePage() { selectPage([]).catch(() => notice("페이지 요약 중단을 확인하지 못했습니다. 연결을 확인해 주세요.",true)); }
  const tabs = [...board.querySelectorAll('[role="tab"]')];
  function notice(message, error = false) {
    const node = $(".finance-status"); node.textContent = message; node.hidden = !message; node.dataset.error = String(error);
  }
  function preserveFocus(render) {
    const key = document.activeElement?.dataset.focusKey;
    render();
    if (key) [...board.querySelectorAll("[data-focus-key]")].find(node => node.dataset.focusKey === key)?.focus({preventScroll:true});
  }
  function showTab(tab, focus = false) {
    if (activeTab === "library" && tab !== "library") { ++materialSequence; releasePage(); }
    activeTab = tab;
    $(".finance-refresh").textContent = tab === "library" ? "이 페이지 다시 확인" : "전체 자료 보기";
    for (const node of tabs) {
      const selected = node.id === `tab-${tab}`;
      node.setAttribute("aria-selected", String(selected)); node.tabIndex = selected ? 0 : -1;
      $(`#${node.getAttribute("aria-controls")}`).hidden = !selected;
    }
    if (tab === "library") loadMaterials();
    if (focus) $(`#tab-${tab}`).focus();
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => showTab(tab.id.replace("tab-", "")));
    tab.addEventListener("keydown", event => {
      if (!["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      showTab(tabs[next].id.replace("tab-", ""), true);
    });
  });
  function libraryFor(topic = "", kind = "") {
    $("#material-query").value = ""; $("#material-source").value = "";
    $("#material-topic").value = topic; $("#material-kind").value = kind;
    $("#material-state").value = "all"; $("#material-days").value = "0";
    materialPage = 1; showTab("library", true);
  }
  board.querySelectorAll("[data-open-library]").forEach(button => button.addEventListener("click", () => libraryFor()));
  board.querySelectorAll("[data-open-collection]").forEach(button => button.addEventListener("click", () => showTab("collection", true)));
  $("[data-reference]").addEventListener("click", () => libraryFor("", "reference"));
  function renderBriefs() {
    const fragment = document.createDocumentFragment();
    for (const item of overview.briefs) {
      const article = create("article", "finance-brief");
      article.append(create("h3",null,item.title),create("p","finance-topic-label",`${item.label} · 근거 ${item.evidence.length}건`),create("p","finance-summary",item.summary));
      const watch = create("p", "finance-watch"); watch.append(create("b",null,"확인할 점"),document.createTextNode(item.watch)); article.append(watch);
      const evidence = create("div", "finance-evidence");
      for (const row of item.evidence) {
        const a = link(row.title,row.url,`evidence-${item.id}-${row.url}`);
        a.append(create("small",null,`${row.source} · ${dateLabel(row.publishedAt)}`)); evidence.append(a);
      }
      article.append(evidence); fragment.append(article);
    }
    if (!overview.briefs.length) fragment.append(create("p","finance-empty","이 기간에 공통 흐름을 묶을 만큼의 금융·AI 기사 요약이 아직 없습니다. 기간을 넓히거나 전체 자료에서 개별 요약을 읽어보세요."));
    $("#finance-briefs").replaceChildren(fragment);
    $("#brief-basis").textContent = `최근 ${overview.days}일 · 관련 기사 ${num(overview.relevantArticles)}건`;
    $("#finance-method").textContent = overview.basis;
    const related = document.createDocumentFragment();
    for (const row of overview.related) {
      const item = create("article","finance-related-row");
      item.append(create("span",null,row.kindLabel),link(row.title,row.url,`related-${row.url}`,"finance-headline"));
      const date = create("time",null,dateLabel(row.publishedAt)); date.dateTime = row.publishedAt; item.append(date); related.append(item);
    }
    if (!overview.related.length) related.append(create("p","finance-empty","최근 기간에 해당하는 자료가 없습니다. 전체 자료에서는 과거 자료도 찾을 수 있습니다."));
    $("#finance-related").replaceChildren(related);
    const topics = document.createDocumentFragment(), highest = Math.max(1,...overview.topics.map(topic => topic.allCount));
    for (const topic of overview.topics) {
      const button = create("button","finance-topic-row"); button.type = "button"; button.dataset.focusKey = `topic-${topic.id}`;
      button.append(create("span",null,topic.label),create("b",null,`${num(topic.allCount)}건`));
      const bar = create("span","finance-topic-bar"), fill = create("i"); fill.style.width = `${topic.allCount / highest * 100}%`;
      bar.setAttribute("aria-hidden","true"); bar.append(fill); button.append(bar); button.addEventListener("click",() => libraryFor(topic.id)); topics.append(button);
    }
    $("#finance-topics").replaceChildren(topics);
  }
  function renderProgress() {
    const a = overview.archive, p = a.pages || {}, r = a.resources || {};
    const pending = (r.pending || 0) + (r.processing || 0), failed = (r.error || 0) + (r.unavailable || 0) + (p.error || 0) + (a.coverageGaps || []).length;
    $("#metric-stored").textContent = `${num(overview.total)}건`; $("#metric-found").textContent = `${num(a.discovered)}건`;
    $("#metric-pending").textContent = `${num(pending)}건`; $("#metric-errors").textContent = `${num(failed)}건`;
    $(".finance-updated").textContent = `분석 기준 ${dateLabel(overview.asOf,true)}`;
    const pageTotal = Object.values(p).reduce((sum,value) => sum + value,0), workTotal = a.discovered || 0;
    $("#page-progress-label").textContent = `${num(p.done)} / ${num(pageTotal)}페이지`; $("#page-progress").max = Math.max(1,pageTotal); $("#page-progress").value = p.done || 0;
    $("#work-progress-label").textContent = `${num(r.done)} / ${num(workTotal)}건`; $("#work-progress").max = Math.max(1,workTotal); $("#work-progress").value = r.done || 0;
    const messages = {running:"전체 목록을 탐색하며 완료된 요약을 계속 저장하고 있습니다.",pausing:"진행 중인 단건 저장을 마친 뒤 일시정지합니다.",paused:"수집이 일시정지되었습니다. 이어서 수집을 누르면 계속됩니다.",attention:"일부 자료의 조회·요약 또는 목록 확인이 필요합니다. 출처별 내역을 확인하세요.",ready:"발견한 자료가 처리 대기 중입니다.",complete:"전체 목록 탐색과 발견한 공개 자료의 요약 처리를 마쳤습니다."};
    const batch = a.pageSummary || {total:0,states:{}}, states = batch.states || {};
    const pageMessage = overview.running ? `현재 페이지 요약 ${num(states.done)} / ${num(batch.total)}건 · 다른 자료는 처리하지 않습니다.` : "자료를 10개씩 열어보면 해당 페이지의 미요약 자료만 처리합니다.";
    $("#archive-summary").textContent = a.onDemand ? pageMessage : messages[a.phase] || "수집 상태를 확인하고 있습니다.";
    const refresh = $(".finance-refresh"), pause = $(".finance-pause");
    refresh.disabled = controlling; refresh.textContent = activeTab === "library" ? "이 페이지 다시 확인" : "전체 자료 보기";
    pause.hidden = !overview.running; pause.disabled = a.phase === "pausing";
    if (a.workerError || a.phase === "attention") notice(a.workerError || messages.attention,true);
    else if (a.onDemand && a.phase === "pausing") notice("진행 중인 요약을 저장한 뒤 멈춥니다.");
    else if (a.onDemand && a.paused) notice("요약을 멈췄습니다. 페이지를 다시 열면 해당 자료만 처리합니다.");
    else if (a.onDemand) notice(overview.running ? pageMessage : "");
    else if (["running","pausing","paused"].includes(a.phase)) notice(messages[a.phase]); else notice("");
    const opened = new Set([...$("#source-status-body").querySelectorAll("details[open]")].map(node => node.dataset.sourceKey));
    const rows = document.createDocumentFragment();
    for (const source of overview.sources) {
      const tr = create("tr"), first = create("td"); first.append(create("div","finance-source-name",source.name || source.source));
      const details = create("details"); details.dataset.sourceKey = source.key; details.open = opened.has(source.key); details.append(create("summary",null,"출처 링크 보기"));
      const urls = source.inputUrls || [source.url];
      for (const url of urls) {
        const a = link(urls.length > 1 ? (new URL(url).hostname.startsWith("m.") ? "모바일 목록 열기" : "PC 목록 열기") : "원문 열기",url,`source-${source.key}-${url}`);
        a.title = url; details.append(a);
      }
      first.append(details); if (source.message) first.append(create("p","finance-source-error",source.message)); tr.append(first);
      const pageCounts = source.pages || {}, resourceCounts = source.resources || {}, totalPages = Object.values(pageCounts).reduce((sum,value) => sum + value,0);
      for (const value of [`${num(pageCounts.done)} / ${num(totalPages)}`,source.expected === null || source.expected === undefined ? "—" : num(source.expected),num(source.found),num(source.saved),num((resourceCounts.error || 0) + (resourceCounts.unavailable || 0))]) tr.append(create("td",null,value));
      const td = create("td"), badge = create("span","finance-state",source.state === "ok" ? "확인 완료" : source.state === "error" ? "확인 필요" : a.onDemand ? "페이지에서 요약" : "수집·처리 중"); badge.dataset.state = source.state; td.append(badge); tr.append(td); rows.append(tr);
    }
    $("#source-status-body").replaceChildren(rows);
    const errors = document.createDocumentFragment();
    for (const error of a.errors || []) { const item = create("article","finance-error-item"); item.append(link(error.title,error.url,`error-${error.url}`,"finance-headline"),create("p",null,error.message)); errors.append(item); }
    if (!(a.errors || []).length) errors.append(create("p","finance-empty","현재 별도로 확인할 개별 자료가 없습니다."));
    $("#finance-error-list").replaceChildren(errors); $("#error-count").textContent = failed ? `${num(failed)}건 · 최근 내역 최대 50건 표시` : "0건";
    const optionKey = JSON.stringify(overview.sources.map(source => [source.key,source.name || source.source]));
    if (sourceChoices !== optionKey) { const select = $("#material-source"), selected = select.value; select.replaceChildren(new Option("전체 출처",""),...overview.sources.map(source => new Option(source.name || source.source,source.key))); select.value = selected; sourceChoices = optionKey; }
    if ($("#material-topic").options.length === 1) $("#material-topic").append(...overview.topics.map(topic => new Option(topic.label,topic.id)),new Option("기타","other"));
  }
  async function loadOverview() {
    const sequence = ++overviewSequence;
    clearTimeout(timer);
    try {
      const response = await financeFetch(`/api/finance-overview?days=${$("#analysis-days").value}`,{cache:"no-store"});
      if (!response.ok) throw Error("overview");
      const next = await response.json(); if (sequence !== overviewSequence) return;
      const fingerprint = JSON.stringify({...next,asOf:next.asOf.slice(0,10)}); overview = next;
      if (fingerprint !== lastFingerprint || $(".finance-status").dataset.error === "true") {
        preserveFocus(() => { renderBriefs(); renderProgress(); }); lastFingerprint = fingerprint;
        if (activeTab === "library") { if (hasWindow) loadPageRows(); else loadMaterials(); }
      }
      timer = setTimeout(loadOverview,overview.running ? 4000 : 60_000);
    } catch {
      if (sequence !== overviewSequence) return;
      notice("인사이트를 불러오지 못했습니다. 전체 자료 보기로 다시 확인해 주세요.",true); $(".finance-refresh").disabled = false;
      timer = setTimeout(loadOverview,15_000);
    }
  }
  function filters() {
    return new URLSearchParams({q:$("#material-query").value,topic:$("#material-topic").value,kind:$("#material-kind").value,source:$("#material-source").value,days:$("#material-days").value,state:$("#material-state").value,sort:$("#material-sort").value,page:materialPage,pageSize:10});
  }
  async function loadPageRows() {
    if (!windowUrls.length || activeTab !== "library") return;
    const sequence = materialSequence, query = new URLSearchParams();
    windowUrls.forEach(url => query.append("url",url));
    try {
      const response = await financeFetch(`/api/finance-insights/page?${query}`,{cache:"no-store"});
      if (!response.ok) throw Error("page-rows");
      const result = await response.json();
      if (sequence === materialSequence && activeTab === "library") paintRows(result.items);
    } catch { if (sequence === materialSequence) notice("현재 페이지의 요약 상태를 불러오지 못했습니다. 이 페이지 다시 확인을 눌러 주세요.",true); }
  }
  function paintRows(rows) {
      const fingerprint = JSON.stringify(rows);
      if (fingerprint !== lastMaterials) preserveFocus(() => {
        const fragment = document.createDocumentFragment();
        for (const row of rows) {
          const article = create("article","finance-item"), meta = create("div","finance-meta"); article.dataset.url = row.url;
          meta.append(create("span","finance-kind",row.kindLabel),create("span",null,row.source));
          if (row.publishedAt) { const date = create("time",null,dateLabel(row.publishedAt)); date.dateTime = row.publishedAt; meta.append(date); }
          const h3 = create("h3"); h3.append(link(row.title || row.url,row.url,`material-${row.url}`,"finance-headline")); article.append(meta,h3);
          if (row.workState === "done") article.append(create("p","finance-summary",row.summary));
          else article.append(create("p","finance-work-state",`${stateNames[row.workState] || "대기"}${row.workError ? ` · ${row.workError}` : " · 이 페이지의 자료를 요약하면 여기에 표시됩니다."}`));
          const footer = create("div","finance-item-footer"); footer.append(link("원문 보기",row.url,`original-${row.url}`),create("span","finance-summary-kind",row.workState === "done" ? "2~3문장 요약" : stateNames[row.workState] || "요약 대기")); article.append(footer); fragment.append(article);
        }
        $("#finance-items").replaceChildren(fragment); $("#library-empty").hidden = rows.length > 0; lastMaterials = fingerprint;
      });
  }
  async function loadMaterials() {
    const sequence = ++materialSequence;
    hasWindow = false; windowUrls = []; releasePage();
    $("#finance-items").setAttribute("aria-busy","true");
    try {
      const response = await financeFetch(`/api/finance-materials?${filters()}`,{cache:"no-store"});
      if (!response.ok) throw Error("materials");
      const result = await response.json(); if (sequence !== materialSequence || activeTab !== "library") return;
      pages = result.pages; materialPage = result.page;
      windowUrls = result.items.map(row => row.url); hasWindow = true; paintRows(result.items);
      $(".finance-count").textContent = `자료 ${num(result.total)}건`; $("#pagination-label").textContent = `${num(result.page)} / ${num(result.pages)}페이지`;
      $("#previous-page").disabled = result.page <= 1; $("#next-page").disabled = result.page >= result.pages;
      try {
        await selectPage(windowUrls);
        if (sequence === materialSequence) loadOverview();
      } catch { if (sequence === materialSequence) notice("자료는 불러왔지만 현재 페이지 요약을 시작하지 못했습니다. 이 페이지 다시 확인을 눌러 주세요.",true); }
    } catch { if (sequence === materialSequence) notice("자료를 불러오지 못했습니다. 검색 조건을 확인하거나 다시 검색해 주세요.",true); }
    finally { if (sequence === materialSequence) $("#finance-items").setAttribute("aria-busy","false"); }
  }
  $("#finance-filters").addEventListener("submit",event => { event.preventDefault(); materialPage = 1; loadMaterials(); });
  $("#material-query").addEventListener("input",() => { clearTimeout(searchTimer); searchTimer = setTimeout(() => { materialPage = 1; loadMaterials(); },250); });
  $("#finance-filters").querySelectorAll("select").forEach(select => select.addEventListener("change",() => { materialPage = 1; loadMaterials(); }));
  $(".finance-reset").addEventListener("click",() => { $("#finance-filters").reset(); materialPage = 1; loadMaterials(); $("#material-query").focus(); });
  $("#previous-page").addEventListener("click",() => { materialPage = Math.max(1,materialPage - 1); loadMaterials(); });
  $("#next-page").addEventListener("click",() => { materialPage = Math.min(pages,materialPage + 1); loadMaterials(); });
  $("#analysis-days").addEventListener("change",loadOverview);
  async function control(action) {
    if (controlling) return; controlling = true;
    const button = action === "pause" ? $(".finance-pause") : $(".finance-refresh"); button.disabled = true;
    try {
      if (action === "refresh") {
        if (activeTab !== "library" || !hasWindow) showTab("library",true);
        else { await selectPage(windowUrls); await loadOverview(); }
        return;
      }
      const response = await financeFetch(`/api/finance-insights/${action}`,{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
      if (!response.ok) throw Error("control");
      await loadOverview();
    } catch { notice(action === "pause" ? "요약을 일시정지하지 못했습니다. 다시 시도해 주세요." : "현재 페이지 요약을 시작하지 못했습니다. 이 페이지 다시 확인을 눌러 주세요.",true); button.disabled = false; }
    finally { controlling = false; button.disabled = false; }
  }
  $(".finance-refresh").addEventListener("click",() => control("refresh"));
  $("#retry-errors").addEventListener("click",() => { $("#material-state").value = "pending"; materialPage = 1; showTab("library",true); });
  $(".finance-pause").addEventListener("click",() => control("pause"));
  document.addEventListener("visibilitychange",() => { if (document.hidden && activeTab === "library") releasePage(); else if (!document.hidden) { if (activeTab === "library" && hasWindow && !overview?.archive?.paused) selectPage(windowUrls).then(loadOverview).catch(() => notice("현재 페이지 요약을 다시 시작하지 못했습니다. 이 페이지 다시 확인을 눌러 주세요.",true)); else loadOverview(); } });
  window.addEventListener("pagehide",() => { if (activeTab === "library") releasePage(); });
  loadOverview();
})();
