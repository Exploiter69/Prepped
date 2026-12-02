(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  let entries = [];
  let loaded = false;
  let selectedKey = null;
  const labels = { lesson:"Lesson", practice:"Project practice", interview:"Career studio", review:"Memory review" };
  const symbols = { lesson:"L", practice:"P", interview:"C", review:"M" };
  function el(tag, cls, text) { const n=document.createElement(tag); if(cls)n.className=cls; if(text!==undefined)n.textContent=String(text); return n; }
  async function loadTimeline() {
    const list=$("#history-timeline-list"), note=$("#history-timeline-note");
    if(!list||!note)return;
    list.replaceChildren(); note.textContent="Loading saved activity…";
    try {
      const response=await fetch("/api/progress/overview",{cache:"no-store"});
      const data=await response.json();
      if(!response.ok)throw new Error(data.detail||"Could not load history.");
      entries=Array.isArray(data.recent_activity)?data.recent_activity:[];
      loaded=true; render();
    } catch(error) { note.textContent=error.message; note.classList.add("error"); }
  }
  function render() {
    const list=$("#history-timeline-list"), note=$("#history-timeline-note");
    if(!list||!note)return;
    list.replaceChildren();
    const query=$("#history-search").value.trim().toLocaleLowerCase();
    const filter=$("#history-filter").value;
    const dateVal=($("#history-date-filter")?.value||"").trim();
    const filtered=entries.filter(item=>(filter==="all"||item.type===filter)&&(!dateVal||String(item.occurred_at||"").slice(0,10)===dateVal)&&(!query||String(item.title+" "+(labels[item.type]||item.type)).toLocaleLowerCase().includes(query)));
    note.classList.remove("error");
    note.textContent=filtered.length+" of "+entries.length+" saved activities · records of practice, not a score.";
    if(!filtered.length){
      list.append(el("p","history-empty",entries.length?"No activity matches this search and filter.":"Your completed lessons, practice, interviews, and memory reviews will appear here as you use Prepped."));
      renderDetail(null);
      return;
    }
    const itemKey=(it)=>String(it.type)+":"+String(it.id||it.occurred_at||it.title);
    let activeItem=filtered.find(it=>itemKey(it)===selectedKey)||filtered[0];
    selectedKey=itemKey(activeItem);
    for(const item of filtered) {
      const key=itemKey(item);
      const row=el("article","history-timeline-entry"+(key===selectedKey?" is-selected":""));
      row.dataset.historyKey=key;
      row.tabIndex=0;
      row.append(el("span","history-timeline-symbol",symbols[item.type]||"•"));
      const copy=el("div");
      copy.append(el("h4","",item.title),el("p","",(labels[item.type]||"Activity")+" · "+(item.occurred_at?new Date(item.occurred_at).toLocaleString():"Date unavailable")));
      row.append(copy);
      const action=el("button","button button-quiet",item.type==="practice"?"Open session":item.type==="interview"?"Open Career":item.type==="review"?"Open Memory":"Open Learn");
      action.type="button";
      action.addEventListener("click",(e)=>{e.stopPropagation();open(item);});
      row.addEventListener("click",()=>{
        selectedKey=key;
        for(const r of list.querySelectorAll(".history-timeline-entry.is-selected")) r.classList.remove("is-selected");
        row.classList.add("is-selected");
        renderDetail(item);
      });
      row.addEventListener("keydown",(e)=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();row.click();}});
      row.append(action); list.append(row);
    }
    renderDetail(activeItem);
  }
  async function renderDetail(item) {
    const pane=$("#history-detail-pane");
    if(!pane)return;
    pane.replaceChildren();
    if(!item) {
      pane.append(
        el("span","meta-label","SESSION INSPECTOR & ATTEMPT COMPARISON"),
        el("h3","history-detail-heading","No activity selected"),
        el("p","section-help","Complete a speaking turn, lesson, interview, or memory review to inspect its evidence and compare retries side by side.")
      );
      return;
    }
    const kicker=el("span","meta-label",(labels[item.type]||"Activity").toUpperCase()+" · LOCAL RECORD");
    const h3=el("h3","history-detail-heading",item.title||"Saved activity");
    h3.id="history-detail-title";
    const meta=el("p","section-help",(item.occurred_at?new Date(item.occurred_at).toLocaleString():"Date unavailable")+" · Records of practice, not a score.");
    const actions=el("div","history-detail-actions");
    const openBtn=el("button","button button-primary",item.type==="practice"?"Open Full Feedback →":item.type==="interview"?"Open in Career →":item.type==="review"?"Open Memory →":"Open in Learn →");
    openBtn.type="button";
    openBtn.addEventListener("click",()=>open(item));
    actions.append(openBtn);
    pane.append(kicker,h3,meta);

    if(item.type==="practice" && item.id) {
      const body=el("div","history-compare-stage");
      body.append(el("p","section-help","Loading session evidence & attempt comparison…"));
      pane.append(body,actions);
      try {
        const [sessionResp, fbResp, listResp]=await Promise.all([
          fetch("/api/sessions/"+encodeURIComponent(item.id),{cache:"no-store"}),
          fetch("/api/sessions/"+encodeURIComponent(item.id)+"/feedback",{cache:"no-store"}),
          fetch("/api/sessions",{cache:"no-store"}),
        ]);
        if(selectedKey!==String(item.type)+":"+String(item.id||item.occurred_at||item.title)) return;
        body.replaceChildren();
        if(!fbResp.ok) {
          body.append(el("p","section-help","This session is still in progress. Open it to finish remaining prompts and generate evidence feedback."));
          return;
        }
        const session=sessionResp.ok?await sessionResp.json():null;
        const fb=await fbResp.json();
        const allSessions=listResp.ok?(await listResp.json()).sessions||[]:[];
        const groupId=session?session.attempt_group_id:fb.session_id;
        const prior=allSessions
          .filter(s=>s.attempt_group_id===groupId && s.status==="completed" && s.attempt_number<fb.attempt_number)
          .sort((a,b)=>b.attempt_number-a.attempt_number)[0];
        let priorFb=null;
        if(prior) {
          const pf=await fetch("/api/sessions/"+encodeURIComponent(prior.id)+"/feedback",{cache:"no-store"});
          if(pf.ok) priorFb=await pf.json();
        }
        const badgeRow=el("div","history-detail-badges");
        badgeRow.append(el("span","chip t","Attempt "+(fb.attempt_number||1)));
        if(prior) badgeRow.append(el("span","chip a","Compared vs Attempt "+prior.attempt_number));
        badgeRow.append(el("span","chip g","Completed"));
        body.append(badgeRow);

        const table=el("table","history-compare-table");
        const thead=el("thead");
        const hr=el("tr");
        hr.append(el("th","","Rubric Signal"));
        if(priorFb) hr.append(el("th","","Attempt "+prior.attempt_number));
        hr.append(el("th","","Attempt "+(fb.attempt_number||1)));
        thead.append(hr);
        const tbody=el("tbody");
        const oldMap=new Map((priorFb?.rubric_feedback||[]).map(r=>[r.criterion_id,r]));
        for(const cur of (fb.rubric_feedback||[]).slice(0,6)) {
          const tr=el("tr");
          tr.append(el("td","",cur.label));
          if(priorFb) {
            const old=oldMap.get(cur.criterion_id);
            tr.append(el("td","cmp-old",old?old.status.replaceAll("_"," "):"—"));
          }
          const curStatus=cur.status.replaceAll("_"," ");
          tr.append(el("td","cmp-cur"+(cur.status==="evidence_found"?" is-found":""),curStatus));
          tbody.append(tr);
        }
        table.append(thead,tbody);
        body.append(table);

        const firstResp=(fb.question_feedback||[]).find(q=>q.answer_text);
        if(firstResp) {
          const excerpt=el("blockquote","history-detail-excerpt");
          excerpt.append(el("span","meta-label","TRANSCRIPT EXCERPT"),el("p","","“"+String(firstResp.answer_text).slice(0,220)+(firstResp.answer_text.length>220?"…":"")+"”"));
          body.append(excerpt);
        }
      } catch {
        body.replaceChildren(el("p","section-help","Open the full session view to inspect saved responses and rubric feedback."));
      }
      return;
    }

    if(item.type==="interview" && item.id) {
      const body=el("div","history-compare-stage");
      body.append(el("p","section-help","Loading local interview details…"));
      pane.append(body,actions);
      try {
        const isMock=item.subtype==="mock";
        const resp=await fetch(isMock?"/api/career/mocks":"/api/career/sessions",{cache:"no-store"});
        if(selectedKey!==String(item.type)+":"+String(item.id||item.occurred_at||item.title)) return;
        body.replaceChildren();
        const data=resp.ok?await resp.json():{};
        const listData=isMock?(data.mocks||[]):(data.sessions||[]);
        const rec=listData.find(x=>String(x.id)===String(item.id));
        if(rec) {
          const badgeRow=el("div","history-detail-badges");
          badgeRow.append(el("span","chip t",isMock?"Timed Mock / Drill":"Career Studio"));
          if(rec.status) badgeRow.append(el("span","chip "+(rec.status==="completed"?"g":"a"),String(rec.status).replaceAll("_"," ")));
          if(rec.difficulty) badgeRow.append(el("span","chip",String(rec.difficulty)+" pace"));
          if(rec.attempt_number) badgeRow.append(el("span","chip","Attempt "+rec.attempt_number));
          body.append(badgeRow);
          const grid=el("div","history-meta-grid");
          if(isMock) {
            grid.append(
              el("div","history-meta-cell","Prompts answered: "+Number(rec.answered_count||0)+" / "+Number(rec.question_count||0)),
              el("div","history-meta-cell","Time used: "+Math.floor(Number(rec.elapsed_seconds||0)/60)+"m "+String(Number(rec.elapsed_seconds||0)%60).padStart(2,"0")+"s")
            );
          } else {
            grid.append(
              el("div","history-meta-cell","Questions answered: "+Number(rec.answered_primary_count||0)+" / "+Number(rec.primary_question_count||0)),
              el("div","history-meta-cell","Studio: "+(rec.studio_title||item.title))
            );
          }
          body.append(grid);
        } else {
          body.append(el("p","section-help",item.detail||"Saved locally on this device. Open Career to inspect full prompts and debrief."));
        }
      } catch {
        body.replaceChildren(el("p","section-help","Open Career to review saved responses and debrief."));
      }
      return;
    }

    const summaryCard=el("div","history-detail-summary-card");
    summaryCard.append(
      el("p","",item.detail||"Saved locally on this device. Open the workspace to continue or review.")
    );
    pane.append(summaryCard,actions);
  }
  async function open(item) {
    if(item.type==="practice") {
      window.PreppedUI?.setHistoryTab?.("sessions");
      const button=await wait("#history-list [data-session-id]",item.id);
      button?.click(); return;
    }
    if(item.type==="interview") {
      $("#career-toggle").click();
      if(item.subtype==="mock" && window.PreppedOpenMockById) {
        window.PreppedOpenMockById(item.id);
        return;
      }
      window.PreppedCareerStage?.("history");
      const button=await wait("#career-history-list [data-session-id]",item.id);
      button?.click(); return;
    }
    if(item.type==="review") { $("#memory-toggle")?.click(); return; }
    $("#learning-toggle").click();
    $("#learning-resume-list")?.scrollIntoView({behavior:"smooth",block:"start"});
  }
  async function wait(selector,id) {
    for(let i=0;i<180;i++){const b=[...document.querySelectorAll(selector)].find(x=>x.dataset.sessionId===id);if(b)return b;await new Promise(r=>requestAnimationFrame(r));}
    return null;
  }
  document.addEventListener("DOMContentLoaded",()=>{
    $("#history-toggle")?.addEventListener("click",()=>{if(!loaded)loadTimeline();});
    $("#history-timeline-refresh")?.addEventListener("click",loadTimeline);
    $("#history-search")?.addEventListener("input",render);
    $("#history-filter")?.addEventListener("change",render);
    $("#history-date-filter")?.addEventListener("change",render);
    window.PreppedFilterHistoryDate=(isoDate)=>{if($("#history-date-filter"))$("#history-date-filter").value=isoDate||"";$("#history-toggle")?.click();window.PreppedUI?.setHistoryTab?.("timeline");if(!loaded)loadTimeline();else render();};
  });
})();