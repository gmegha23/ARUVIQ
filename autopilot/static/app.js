(function(){
  const root=document.getElementById("root");
  let data=null,userMode="login",active="dashboard",busy=false,dataLoading=true,dataError="",plannerTab="overview",placementTab="opportunities",inboxTab="all",inboxCategory="",settingsTab="profile",notificationFilter="all",sidebarCollapsed=false,searchQuery="",inboxFocusEmail=null;
  const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  async function api(path,body){
    const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
    const j=await r.json().catch(()=>({error:"Invalid server response"}));
    if(!r.ok){const error=new Error(j.error||"Request failed");error.status=r.status;throw error}
    return j;
  }
  function toast(msg){const el=document.createElement("div");el.className="toast";el.textContent=msg;document.body.appendChild(el);setTimeout(()=>el.remove(),2800)}
  async function load(){dataLoading=true;try{data=await api("/api/data");dataError="";document.body.classList.toggle("dark",(data.profile.theme==="dark"))}catch(e){data=null;dataError=e.status===401?"":e.message}finally{dataLoading=false;render()}}
  async function act(path,body){try{await api(path,body||{});await load();return true}catch(e){toast(e.message);return false}}
  function days(d){if(!d)return null;return Math.ceil((new Date(d.slice(0,10))-new Date(new Date().toDateString()))/86400000)}
  function val(v){return esc(v||"")}
  function auth(){
    const isReset=userMode==="reset";
    const isForgot=userMode==="forgot";
    root.innerHTML=`<div class="auth"><section class="auth-brand"><div class="brandmark"><i class="aruviq-mark">A</i><span>ARUVIQ</span></div><h1>Your Student Life,<br>Intelligently Connected.</h1><p>One grounded view of your academic life, college communications, deadlines and career opportunities.</p></section><section class="auth-form"><div class="auth-card"><h2>${userMode==="login"?"Welcome back":userMode==="register"?"Create your account":isForgot?"Recover your account":"Reset your password"}</h2><p>${userMode==="login"?"Sign in to continue":userMode==="register"?"Use this account across all your campus records":isForgot?"Enter your username to generate a local reset token":"Enter the reset token and choose a new password"}</p><form id="authform">${userMode==="register"?"":""}${!isReset?'<div class="field"><label>Username</label><input name="name" required minlength="3"></div>':""}${isReset?'<div class="field"><label>Reset token</label><input name="token" required></div>':""}${userMode==="login"||userMode==="register"||isReset?'<div class="field"><label>Password</label><input name="password" type="password" required minlength="8"></div>':""}<button class="primary wide">${userMode==="login"?"Sign in":userMode==="register"?"Create account":isForgot?"Request reset":"Reset password"}</button></form><div class="toplink">${userMode==="login"?'<button class="linkbtn" id="register">Create account</button> · <button class="linkbtn" id="forgot">Forgot password?</button>':'<button class="linkbtn" id="login">Back to sign in</button>'}${isForgot?' · <button class="linkbtn" id="reset">I have a reset token</button>':""}</div></div></section></div>`;
    if(dataError)root.insertAdjacentHTML("beforeend",`<div class="auth-error" role="alert">${esc(dataError)} <button id="retryLoad">Retry</button></div>`);
    document.getElementById("authform").onsubmit=async e=>{
      e.preventDefault();busy=true;const f=new FormData(e.target);
      try{
        if(userMode==="forgot"){const r=await api("/api/password/reset/request",{name:f.get("name")});if(r.reset_token){document.querySelector('input[name="name"]')?.setAttribute("disabled","");userMode="reset";auth();toast("Reset token created: "+r.reset_token)}else toast("If the account exists, a reset token was created.");}
        else if(userMode==="reset"){await api("/api/password/reset",{token:f.get("token"),password:f.get("password")});userMode="login";toast("Password reset successfully");auth();}
        else{await api(userMode==="register"?"/api/register":"/api/login",{name:f.get("name"),password:f.get("password")});await load();}
      }catch(x){toast(x.message)}busy=false;
    };
    document.getElementById("register")?.addEventListener("click",()=>{userMode="register";auth()});
    document.getElementById("login")?.addEventListener("click",()=>{userMode="login";auth()});
    document.getElementById("forgot")?.addEventListener("click",()=>{userMode="forgot";auth()});
    document.getElementById("reset")?.addEventListener("click",()=>{userMode="reset";auth()});
    document.getElementById("retryLoad")?.addEventListener("click",load);
  }
  const nav=[
    ["WORKSPACE",[
      ["dashboard","Overview","layout-dashboard"],["inbox","Smart Inbox","inbox"],
      ["ai","AI Companion","sparkles"],["planner","My Journey","calendar-days"],
      ["placements","Career Hub","briefcase-business"]
    ]],
    ["PERSONAL",[
      ["notifications","Notifications","bell"],["settings","Settings","settings"]
    ]]
  ];
  const routeAliases={overview:["dashboard"],"smart-inbox":["inbox","all"],companion:["ai"],journey:["planner","overview"],"career-hub":["placements","opportunities"],calendar:["planner","calendar"],tasks:["planner","tasks"],exams:["planner","examinations"],planner:["planner","overview"],"study-plans":["planner","study-plans"],jobs:["placements","opportunities"],interview:["placements","interview"],placements:["placements","opportunities"],"placement-calendar":["placements","calendar"],ai:["ai"],inbox:["inbox","all"],notifications:["notifications"],settings:["settings","profile"],integrations:["settings","gmail"],automation:["settings","automation"],audit:["settings","audit"],approvals:["inbox","approvals"],announcements:["inbox","academic"],help:["settings","help"]};
  function icon(name){
    const paths={
      "layout-dashboard":"<rect x='3' y='3' width='7' height='9' rx='1'/><rect x='14' y='3' width='7' height='5' rx='1'/><rect x='14' y='12' width='7' height='9' rx='1'/><rect x='3' y='16' width='7' height='5' rx='1'/>",
      inbox:"<rect x='3' y='4' width='18' height='16' rx='2'/><path d='M3 13h5l2 3h4l2-3h5'/>",
      sparkles:"<path d='m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z'/><path d='m19 14 1 2.5 2.5 1-2.5 1L19 21l-1-2.5-2.5-1 2.5-1L19 14Z'/>",
      "calendar-days":"<rect x='3' y='5' width='18' height='16' rx='2'/><path d='M16 3v4M8 3v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01'/>",
      "briefcase-business":"<rect x='3' y='7' width='18' height='14' rx='2'/><path d='M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M10 12v2h4v-2'/>",
      bell:"<path d='M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4'/>",
      settings:"<circle cx='12' cy='12' r='3'/><path d='m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.6.9l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.6-.9l-1.7.7-1.4-2.4 1.4-1.1a7 7 0 0 1 0-1.9l-1.4-1.1 1.4-2.4 1.7.7a8 8 0 0 1 1.6-.9l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.6.9l1.7-.7 1.4 2.4-1.4 1.1a7 7 0 0 1 0 1.9Z'/>"
    };
    return `<svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||""}</svg>`;
  }
  function routePath(page=active,tab){
    const sub=tab||(page==="planner"?plannerTab:page==="placements"?placementTab:page==="inbox"?inboxTab:page==="settings"?settingsTab:page==="notifications"?notificationFilter:"");
    return "#/"+page+(sub?"/"+sub:"");
  }
  function setRoute(page,tab,replace=false){
    active=page;
    if(page==="planner"&&tab)plannerTab=tab;
    if(page==="placements"&&tab)placementTab=tab;
    if(page==="inbox"&&tab)inboxTab=tab;
    if(page==="settings"&&tab)settingsTab=tab;
    if(page==="notifications"&&tab)notificationFilter=tab;
    const url=routePath(page,tab);
    if(replace)history.replaceState(null,"",url);else if(location.hash!==url)history.pushState(null,"",url);
    render();
  }
  function restoreRoute(){
    const parts=location.hash.replace(/^#\/?/,"").split("/").filter(Boolean);
    let page=parts[0]||"dashboard",tab=parts[1]||"";
    if(routeAliases[page]){
      const alias=routeAliases[page];page=alias[0];tab=tab||alias[1]||"";
    }
    if(!["dashboard","inbox","ai","planner","placements","notifications","settings"].includes(page))page="dashboard";
    active=page;
    if(page==="planner")plannerTab=["overview","timeline","deadlines","calendar","tasks","examinations","study-plans"].includes(tab)?tab:"overview";
    if(page==="placements")placementTab=["opportunities","matches","applications","readiness","interview","calendar"].includes(tab)?tab:"opportunities";
    if(page==="inbox")inboxTab=["all","important","placement","academic","assignment","examination","approvals"].includes(tab)?tab:"all";
    if(page==="settings")settingsTab=["profile","academic","gmail","calendar","sheets","telegram","ai","automation","audit","appearance","security","integrations","help"].includes(tab)?tab:"profile";
    if(page==="notifications"&&["all","unread","Placement","Examination","Assignment","Interview","Calendar","Academic","System"].includes(tab))notificationFilter=tab;
  }
  function shell(){
    document.body.classList.toggle("dark",(data.profile.theme==="dark"));
    const titles={dashboard:"Overview",inbox:"Smart Inbox",ai:"AI Companion",planner:"My Journey",placements:"Career Hub",notifications:"Notifications",settings:"Settings"};
    const title=titles[active]||"Dashboard";
    let side=`<aside class="sidebar" id="sidebar"><div class="brand"><span class="brand-badge aru-mark">A</span><span class="brand-word">ARUVIQ</span></div>`;
    nav.forEach(g=>{side+=`<div class="nav-section">${g[0]}</div>`;g[1].forEach(([id,label,ico])=>{side+=`<button class="nav-item ${active===id?"active":""}" data-page="${id}" title="${label}">${icon(ico)}<span>${label}</span>${id==="inbox"&&pendingCount()?`<small>${pendingCount()}</small>`:""}${id==="notifications"&&data.unread_notifications?`<small>${data.unread_notifications}</small>`:""}</button>`})});
    side+=`</aside>`;
    root.innerHTML=`<div class="shell ${sidebarCollapsed?"sidebar-collapsed":""}"><aside class="sidebar" id="sidebar"><div class="brand"><span class="brand-badge aru-mark">A</span><span class="brand-word">ARUVIQ</span></div>${side.slice(side.indexOf("<div class=\"nav-section\""))}</aside><div class="drawer-scrim" id="scrim"></div><main class="main"><header class="topbar"><button class="iconbtn mobile-menu" id="menu" aria-label="Toggle navigation">☰</button><button class="iconbtn collapse-menu" id="collapse" aria-label="Collapse sidebar">☷</button><div class="heading-wrap"><h2>${esc(title)}</h2><div class="breadcrumbs">${active==="planner"?esc(plannerTab.replace("-"," "))+" journey":active==="placements"?esc(placementTab.replace("-"," "))+" career":active==="settings"?esc(settingsTab.replace("-"," "))+" preferences":active==="inbox"?esc(inboxTab.replace("-"," "))+" emails":""}</div></div>${active==="dashboard"?'<div class="global-search"><input id="globalSearch" placeholder="Search your student life..." value="'+esc(searchQuery)+'"></div>':""}<div class="top-actions"><button class="iconbtn" id="bell" aria-label="Notifications">♢${data.unread_notifications?`<small class="notification-dot"></small>`:""}</button><button class="avatar" id="profile" title="${esc(data.profile.name||data.user.name||"Profile")}">${esc((data.profile.name||data.user.name||"U").slice(0,1).toUpperCase())}</button></div></header><div class="content" id="content"></div></main></div>`;
    document.querySelectorAll(".nav-item").forEach(b=>b.onclick=()=>{setRoute(b.dataset.page);document.getElementById("sidebar").classList.remove("open")});
    document.getElementById("menu").onclick=()=>document.getElementById("sidebar").classList.toggle("open");
    document.getElementById("collapse").onclick=()=>{sidebarCollapsed=!sidebarCollapsed;render()};
    document.getElementById("scrim").onclick=()=>document.getElementById("sidebar").classList.remove("open");
    document.getElementById("bell").onclick=()=>setRoute("notifications");
    document.getElementById("profile").onclick=()=>{
      const old=document.getElementById("profileMenu");if(old){old.remove();return}
      document.getElementById("profile").insertAdjacentHTML("afterend",`<div class="profile-menu" id="profileMenu"><b>${val(data.profile.name||data.user.name)}</b><button data-profile-action="settings">Profile & settings</button><button data-profile-action="logout">Log out</button></div>`);
      document.querySelector('[data-profile-action="settings"]').onclick=()=>setRoute("settings","profile");
      document.querySelector('[data-profile-action="logout"]').onclick=async()=>{await api("/api/logout",{});data=null;render()};
    };
    document.getElementById("content").innerHTML=pageHtml();
    bindPage();
    document.getElementById("globalSearch")?.addEventListener("input",e=>{searchQuery=e.target.value});
    document.getElementById("globalSearch")?.addEventListener("keydown",e=>{if(e.key==="Enter"&&searchQuery.trim()){inboxTab="all";setRoute("inbox","all")}});
  }
  function pendingCount(){return data.approvals.filter(a=>a.decision==="pending").length}
  function chip(s){const cls=/reject|quarant|overdue|disconnected/i.test(s||"")?"red":/complete|select|approved|connected|processed/i.test(s||"")?"green":"amber";return `<span class="chip ${cls}">${esc(s||"Unknown")}</span>`}
  function empty(text){return `<div class="empty">${esc(text)}</div>`}
  function panel(title,right="",body=""){return `<section class="panel"><div class="panel-head"><h3>${title}</h3>${right?`<div class="right">${right}</div>`:""}</div>${body}</section>`}
  function pageHtml(){
    if(active==="dashboard")return dashboard();
    if(active==="inbox")return inbox();
    if(active==="ai")return aiPage();
    if(active==="planner")return plannerPage();
    if(active==="placements")return placementsPage();
    if(active==="notifications")return notificationsPage();
    if(active==="settings")return settingsPage();
    return empty("Page not found");
  }
  function inbox(){
    const tabs=[["all","All emails"],["important","Important"],["placement","Placement"],["academic","Academic"],["assignment","Assignments"],["examination","Examinations"],["approvals","Pending approvals"]];
    const bar=`<div class="tabs page-tabs">${tabs.map(([id,label])=>`<button class="tab ${inboxTab===id?"active":""}" data-tab-page="inbox" data-tab-value="${id}">${label}${id==="approvals"&&pendingCount()?` (${pendingCount()})`:""}</button>`).join("")}</div>`;
    if(inboxTab==="approvals")return bar+approvalsPage();
    return bar+`<div class="toolbar"><input id="emailSearch" class="search" placeholder="Search subject or sender" value="${esc(searchQuery)}"><select id="emailFilter"><option value="">All email categories</option>${["placement","exam","assignment","club","other"].map(x=>`<option ${x===inboxCategory?"selected":""}>${x}</option>`).join("")}</select><input id="emailDate" type="date" title="Received on"><button class="primary" id="syncEmail">Sync Gmail</button></div><div id="emailList">${emailRows(searchQuery)}</div>`;
  }
  function emailRows(q){
    const cat=document.getElementById("emailFilter")?.value||inboxCategory; const date=document.getElementById("emailDate")?.value||""; const text=(q||"").toLowerCase();
    const tabMatch=e=>inboxTab==="important"?!!e.important:inboxTab==="placement"?e.category==="placement":inboxTab==="academic"?["exam","club"].includes(e.category):inboxTab==="assignment"?e.category==="assignment":inboxTab==="examination"?e.category==="exam":true;
    const rows=data.emails.filter(e=>tabMatch(e)&&(!cat||e.category===cat)&&(!date||(e.received_at||"").startsWith(date))&&(!text||(`${e.subject} ${e.sender} ${e.body}`).toLowerCase().includes(text))).map(e=>{
      let extracted={};try{extracted=JSON.parse(e.extracted||"{}")}catch(_){}
      return `<details class="panel" data-email-id="${e.id}" ${inboxFocusEmail===e.id?"open":""}><summary><b>${val(e.subject)}</b> ${e.important?'<span class="chip amber">Important</span>':""} ${chip(e.category||"General")} ${chip(e.status)}</summary><p class="muted">${val(e.sender)} · ${val(e.received_at||"Received date unavailable")}</p><pre style="white-space:pre-wrap">${val(e.body)}</pre><h4>AI summary</h4><p>${val(e.ai_summary||extracted.summary||"No summary available")}</p><p><b>Extracted confidence:</b> ${extracted.confidence==null?"Unavailable":Math.round(extracted.confidence*100)+"%"}</p>${extracted.deadline?`<p><b>Important date:</b> ${val(extracted.deadline)}</p>`:""}<p><b>Suggested action:</b> ${extracted.deadline?"Review the extracted deadline and approve or reject it":"No external action suggested"}</p><button class="ghost" data-email-important="${e.id}" data-important="${e.important?0:1}">${e.important?"Remove important":"Mark important"}</button> <button class="ghost" data-email-archive="${e.id}">Archive</button></details>`}).join("")||empty("No emails match this view.");
    return rows;
  }
  function aiPage(){return `<section class="panel chat"><div class="panel-head"><h3>Your student-life companion</h3></div><p class="muted">Answers are retrieved from your account's saved records. Source emails and records are shown with each answer; if evidence is missing, ARUVIQ says so.</p><div class="messages" id="messages"><div class="message ai">Ask about your deadlines, exams, placements, interviews or emails.</div></div><form class="chatbox" id="chatform"><input id="question" placeholder="Am I eligible for the Acme opportunity?" required><button class="primary">Ask ARUVIQ</button></form></section>`}
  function calendarPage(){
    const now=new Date(),year=now.getFullYear(),month=now.getMonth(),start=new Date(year,month,1),offset=start.getDay(),daysIn=new Date(year,month+1,0).getDate();
    const calendarEvents=[
      ...data.events.map(e=>({title:e.title,date:e.start_at,type:e.category||"Event",source:"event",id:e.id})),
      ...data.tasks.filter(t=>t.deadline).map(t=>({title:t.title,date:t.deadline,type:t.category||"Task",source:"task"})),
      ...data.examinations.filter(e=>e.exam_date).map(e=>({title:e.subject,date:e.exam_date,type:"Examination",source:"exam"})),
      ...data.items.filter(i=>i.deadline).map(i=>({title:i.company||i.title,date:i.deadline,type:i.category==="placement"?"Placement deadline":i.category,source:"placement"}))
    ];
    let cells="<div class='cal-head'>Sun</div><div class='cal-head'>Mon</div><div class='cal-head'>Tue</div><div class='cal-head'>Wed</div><div class='cal-head'>Thu</div><div class='cal-head'>Fri</div><div class='cal-head'>Sat</div>";
    for(let i=0;i<offset;i++)cells+="<div class='cal-day'></div>";
    for(let d=1;d<=daysIn;d++){const date=`${year}-${String(month+1).padStart(2,"0")}-${String(d).padStart(2,"0")}`;const ev=calendarEvents.filter(e=>(e.date||"").startsWith(date)).map(e=>`<span class="eventdot" title="${val(e.type)}">${val(e.title)}</span>`).join("");cells+=`<div class="cal-day"><b>${d}</b>${ev}</div>`}
    const list=calendarEvents.sort((a,b)=>(a.date||"").localeCompare(b.date||"")).map(e=>`<div class="list-row"><div class="row-main"><b>${val(e.title)}</b><small>${val(e.type)} · ${val(e.date)}</small></div><div class="row-actions">${e.source==="event"?`<button class="linkbtn" data-edit-event="${e.id}">Edit</button> <button class="linkbtn" data-delete-event="${e.id}">Delete</button>`:""}</div></div>`).join("")||empty("No calendar items scheduled.");
    return `<div class="toolbar"><button class="primary" data-modal="event">Add event</button><button class="ghost" id="downloadIcs">Download calendar</button></div><div class="panel-head"><h3>${now.toLocaleString(undefined,{month:"long",year:"numeric"})}</h3></div><div class="calendar-grid">${cells}</div><section class="panel" style="margin-top:14px"><div class="panel-head"><h3>Scheduled events</h3></div>${list}</section>`;
  }
  function tasksPage(){
    const statuses=["Not Started","In Progress","Completed"];
    const cols=statuses.map(s=>`<div class="kanban-col"><h4>${s}</h4>${data.tasks.filter(t=>t.status===s).map(t=>`<div class="task-card"><b>${val(t.title)}</b><p>${val(t.category)} · ${val(t.priority)}${t.deadline?" · "+val(t.deadline):""}</p><button class="linkbtn" data-edit-task="${t.id}">Edit</button> <button class="linkbtn" data-delete-task="${t.id}">Delete</button></div>`).join("")||`<div class="empty">Empty</div>`}</div>`).join("");
    return `<div class="toolbar"><input id="taskSearch" placeholder="Search tasks"><button class="primary" data-modal="task">Create task</button></div><div class="kanban">${cols}</div>`;
  }
  function examsPage(){return `<div class="toolbar"><button class="primary" data-modal="exam">Add examination</button></div>`+tablePanel("Upcoming examinations",["Subject","Type","Date","Venue","Status","Actions"],data.examinations.map(e=>`<tr><td>${val(e.subject)}</td><td>${val(e.exam_type)}</td><td>${val(e.exam_date)}</td><td>${val(e.venue)}</td><td>${chip(e.status)}</td><td><button class="linkbtn" data-edit-exam="${e.id}">Edit</button> <button class="linkbtn" data-delete-exam="${e.id}">Delete</button></td></tr>`).join("")) }
  function tablePanel(title,heads,rows,actions){
    return panel(title,"",`<div class="tablewrap"><table class="table"><thead><tr>${heads.map(h=>`<th>${h}</th>`).join("")}</tr></thead><tbody>${rows||`<tr><td colspan="${heads.length}">${esc("No records yet.")}</td></tr>`}</tbody></table></div>`);
  }
  function announcementsPage(){const emails=data.emails.filter(e=>/academic|event|workshop|hackathon|announcement/i.test((e.category+" "+e.subject)));return tablePanel("Academic announcements",["Subject","Sender","Category","Status"],emails.map(e=>`<tr><td>${val(e.subject)}</td><td>${val(e.sender)}</td><td>${chip(e.category)}</td><td>${chip(e.status)}</td></tr>`).join(""))}
  function plannerPage(){
    const tabs=[["overview","Overview"],["timeline","Smart Timeline"],["deadlines","Deadline Intelligence"],["calendar","Calendar"],["tasks","Tasks"],["examinations","Examinations"],["study-plans","Study Plans"]];
    let content=plannerTab==="timeline"?timelinePage():plannerTab==="deadlines"?deadlinePage():plannerTab==="calendar"?calendarPage():plannerTab==="tasks"?tasksPage():plannerTab==="examinations"?examsPage():plannerTab==="study-plans"?studyPlansPage():plannerOverview();
    return `<div class="tabs page-tabs">${tabs.map(([id,label])=>`<button class="tab ${plannerTab===id?"active":""}" data-tab-page="planner" data-tab-value="${id}">${label}</button>`).join("")}</div>${content}`;
  }
  function sourceEmailButton(id,label="Open source email"){
    return id?`<button class="linkbtn" data-open-email="${id}">${esc(label)}</button>`:"<span class='muted'>No linked source email</span>";
  }
  function priorityRows(title,items){
    const rows=(items||[]).map(item=>`<div class="priority-row"><div class="row-main"><b>${val(item.title)}</b><small>${val(item.due)} · ${val(item.reason)}</small>${item.source_email_id?`<small>${sourceEmailButton(item.source_email_id)}</small>`:""}</div><div class="priority-actions"><select aria-label="Set priority for ${val(item.title)}" data-priority-edit="${val(item.action_key)}"><option ${item.priority==="Low"?"selected":""}>Low</option><option ${item.priority==="Medium"?"selected":""}>Medium</option><option ${item.priority==="High"?"selected":""}>High</option></select><button class="linkbtn" data-priority-dismiss="${val(item.action_key)}">Dismiss</button></div></div>`).join("")||empty("No actions in this window.");
    return panel(title,"",rows);
  }
  function timelinePage(){
    const rows=(data.timeline||[]).map(item=>`<div class="timeline-entry"><div class="timeline-dot"></div><div class="timeline-main"><div class="timeline-meta">${val(item.when)} · ${val(item.type)}</div><b>${val(item.title)}</b>${item.detail?`<p>${val(item.detail)}</p>`:""}<div class="timeline-source">${item.verified?chip("Verified by source or student"):""}${item.source_confidence!=null?`<span class="muted">Extraction confidence ${Math.round(item.source_confidence*100)}%</span>`:""}${item.source_email_id?sourceEmailButton(item.source_email_id,item.source_subject||"View original email"):"<span class='muted'>Manually entered record</span>"}</div></div></div>`).join("")||empty("Your verified academic and career events will appear here as records are added or emails are processed.");
    return `<section class="panel"><div class="panel-head"><h3>Smart Life Timeline</h3><span class="muted">Verified records, linked to their source evidence</span></div><div class="timeline">${rows}</div></section>`;
  }
  function deadlinePage(){
    const intelligence=data.deadline_intelligence||{changes:[],conflicts:[],duplicates:[]};
    const changes=intelligence.changes.map(change=>`<article class="panel deadline-change"><div class="panel-head"><h3>${val(change.source_subject||"Deadline update")}</h3>${chip(change.decision)}</div><p><b>${val(change.previous_deadline||"No previous deadline")}</b> <span aria-hidden="true">→</span> <b>${val(change.proposed_deadline||"No proposed deadline")}</b></p><p>${val(change.reason)}</p>${sourceEmailButton(change.source_email_id)}</article>`).join("")||empty("No deadline changes are recorded.");
    const conflicts=intelligence.conflicts.map(conflict=>`<article class="panel conflict-card"><h3>${val(conflict.title)}</h3><p>Conflicting dates: ${conflict.deadlines.map(val).join(" · ")}</p>${conflict.announcements.map(change=>`<p>${val(change.source_subject||"Announcement")} — ${val(change.proposed_deadline)} · ${chip(change.decision)} ${sourceEmailButton(change.source_email_id,"Source")}</p>`).join("")}<button class="linkbtn" data-go="inbox" data-inbox-tab="approvals">Review pending changes</button></article>`).join("")||empty("No unresolved conflicting announcements.");
    const duplicates=intelligence.duplicates.map(item=>`<div class="list-row"><div class="row-main"><b>${val(item.subject||"Duplicate notice")}</b><small>Duplicate extraction was not added to your timeline.</small></div>${sourceEmailButton(item.email_id)}</div>`).join("")||empty("No duplicate notices detected.");
    return `<div class="grid2"><section><div class="panel-head"><h3>Conflicting announcements</h3></div>${conflicts}</section><section><div class="panel-head"><h3>Detected changes</h3></div>${changes}</section></div>${panel("Duplicate notices","",duplicates)}`;
  }
  function plannerOverview(){
    const today=new Date().toISOString().slice(0,10);
    const schedule=data.events.filter(e=>(e.start_at||"").startsWith(today));
    const upcoming=[...data.tasks.map(t=>({...t,date:t.deadline,type:"Task"})),...data.examinations.map(e=>({...e,date:e.exam_date,type:"Examination"})),...data.events.map(e=>({...e,date:e.start_at,type:e.category||"Event"}))]
      .filter(x=>x.date&&x.date.slice(0,10)>=today).sort((a,b)=>a.date.localeCompare(b.date)).slice(0,6);
    const upcomingHtml=upcoming.map(x=>`<div class="list-row"><div class="row-main"><b>${val(x.title||x.subject)}</b><small>${val(x.type)} · ${val(x.date)}</small></div></div>`).join("")||empty("No upcoming deadlines or events.");
    const todayHtml=schedule.map(e=>`<div class="list-row"><div class="row-main"><b>${val(e.title)}</b><small>${val(e.start_at)} · ${val(e.category)}</small></div></div>`).join("")||empty("Nothing scheduled for today.");
    const plan=data.daily_priority||{};
    const dismissed=(plan.all||[]).filter(item=>item.dismissed);
    const dismissedHtml=dismissed.map(item=>`<div class="list-row"><div class="row-main"><b>${val(item.title)}</b><small>${val(item.due)} · Dismissed suggestion</small></div><button class="linkbtn" data-priority-restore="${val(item.action_key)}">Restore</button></div>`).join("")||empty("No dismissed suggestions.");
    return `<div class="grid2">${panel("Today's schedule","",todayHtml)}${panel("Upcoming events","",upcomingHtml)}</div><div class="grid2 priority-grid">${priorityRows("Must do today",plan.must_do_today)}${priorityRows("Important this week",plan.important_this_week)}${priorityRows("Upcoming opportunities",plan.upcoming_opportunities)}${panel("Why these are prioritized","",`<p class="muted">${val(plan.basis||"Priorities use stored dates and the priorities you set.")}</p>`)}</div>${panel("Dismissed suggestions","",dismissedHtml)}<div class="toolbar" style="margin-top:14px"><button class="primary" data-modal="task">Add task</button><button class="ghost" data-modal="event">Add event</button><button class="ghost" data-modal="exam">Add examination</button><button class="ghost" data-modal="study">Plan study session</button></div>`;
  }
  function studyPlansPage(){return `<div class="toolbar"><button class="primary" data-modal="study">Create study plan</button></div>`+tablePanel("Study schedule",["Subject","Topic","Target","Date","Completed","Actions"],data.study_plans.map(s=>`<tr><td>${val(s.subject)}</td><td>${val(s.topic)}</td><td>${val(s.target)}</td><td>${val(s.date)}</td><td><button class="linkbtn" data-study-toggle="${s.id}" data-completed="${s.completed?0:1}">${chip(s.completed?"Completed":"In progress")}</button></td><td><button class="linkbtn" data-edit-study="${s.id}">Edit</button> <button class="linkbtn" data-delete-study="${s.id}">Delete</button></td></tr>`).join(""))}
  function placementsPage(){
    const tabs=[["opportunities","Opportunities"],["matches","Opportunity Matches"],["applications","My Applications"],["readiness","Career Readiness"],["interview","Interview Preparation"],["calendar","Placement Calendar"]];
    let content=placementTab==="matches"?placementMatchesPage():placementTab==="readiness"?readinessPage():placementTab==="interview"?interviewPage():placementTab==="calendar"?placementCalendarPage():placementListPage(placementTab==="applications");
    return `<div class="tabs page-tabs">${tabs.map(([id,label])=>`<button class="tab ${placementTab===id?"active":""}" data-tab-page="placements" data-tab-value="${id}">${label}</button>`).join("")}</div>${content}`;
  }
  function placementMatchesPage(){
    const matches=data.opportunity_matches||[];
    const rows=matches.map(match=>`<article class="panel match-card"><div class="panel-head"><div><h3>${val(match.company)}</h3><span class="muted">${val(match.role)}</span></div>${chip(match.status.replace("_"," "))}</div><div class="match-reasons">${match.reasons.map(reason=>`<p>${val(reason)}</p>`).join("")}${match.missing_information.map(reason=>`<p class="match-unknown">${val(reason)}</p>`).join("")}${match.skill_gaps.length?`<p class="match-gap">Skill gaps: ${match.skill_gaps.map(val).join(", ")}</p>`:""}</div><p class="muted">${match.deadline?`Registration deadline: ${val(match.deadline)}`:"No deadline extracted"} · ${match.source_confidence==null?"Confidence unavailable":`Extraction confidence ${Math.round(match.source_confidence*100)}%`}</p>${match.source_email_id?sourceEmailButton(match.source_email_id,match.source_verified?"View source notice":"Review source notice"):"<span class='muted'>No source email linked</span>"}</article>`).join("");
    return `<section class="panel"><div class="panel-head"><h3>Opportunity Match Engine</h3><span class="muted">Unknown profile or notice details remain unknown</span></div><p class="muted">Matches compare only extracted requirements with the academic details and skills you provide. Missing criteria are never treated as eligible.</p></section><div class="grid2">${rows||empty("No placement opportunities are stored yet.")}</div>`;
  }
  function readinessPage(){
    const readiness=data.career_readiness||{};
    const gaps=readiness.skill_gaps||[];
    const gapRows=gaps.map(skill=>`<div class="list-row"><div class="row-main"><b>${val(skill)}</b><small>Appears in connected opportunity requirements, but is not listed in your profile.</small></div><button class="linkbtn" data-study-skill="${val(skill)}">Add learning plan</button></div>`).join("")||empty("No verified skill gaps are available from stored opportunity notices.");
    const score=readiness.skill_coverage_percent==null?"—":`${readiness.skill_coverage_percent}%`;
    const aptitude=readiness.aptitude_preparation||{completed:0,total:0},coding=readiness.coding_preparation||{completed:0,total:0};
    return `<div class="grid2"><section class="panel readiness-score"><div class="eyebrow">EVIDENCE-BASED SKILL COVERAGE</div><div class="card-value">${score}</div><p>${val(readiness.score_unavailable_reason||"Coverage calculated from your reported skills and extracted role requirements.")}</p><p class="muted">${val(readiness.score_formula)}</p><p>${readiness.skills_matched||0} of ${readiness.skills_required||0} distinct stated skills listed</p></section><section class="panel"><h3>Overall interview preparation</h3><div class="card-value">${readiness.interview_items_completed||0} / ${readiness.interview_items_total||0}</div><p class="muted">Completed preparation items from your saved interview records.</p><button class="ghost" data-tab-page="placements" data-tab-value="interview">Open interview preparation</button></section></div><div class="grid3 readiness-tracks"><section class="panel"><h3>Aptitude preparation</h3><p>${aptitude.completed} / ${aptitude.total} items completed</p><button class="ghost" data-prep-topic="Aptitude">Add aptitude item</button></section><section class="panel"><h3>Coding preparation</h3><p>${coding.completed} / ${coding.total} items completed</p><button class="ghost" data-prep-topic="Coding">Add coding item</button></section><section class="panel"><h3>Interview roadmap</h3><p class="muted">Track preparation against your target companies and identified skill gaps.</p><button class="ghost" data-tab-page="placements" data-tab-value="interview">View preparation items</button></section></div><div class="grid2" style="margin-top:14px"><section class="panel"><h3>Skill gaps from stored opportunities</h3>${gapRows}</section><section class="panel"><h3>Learning roadmap</h3><p class="muted">Turn a skill gap into a dated study plan. The map uses only requirements found in your opportunity notices.</p><button class="primary" data-tab-page="planner" data-tab-value="study-plans">Open study plans</button></section></div>`;
  }
  function placementListPage(applications){
    const statuses=["Pending","Interested","Applied","Online Assessment","Technical Interview","HR Interview","Selected","Rejected"];
    const list=data.items.filter(i=>i.category==="placement"&&(applications?i.progress!=="Pending":true));
    const rows=list.map(i=>`<tr><td>${val(i.company||"Not stated")}</td><td>${val(i.title)}</td><td>${val(i.deadline||"Not stated")}</td><td>${val(i.eligibility||"Not stated")}</td><td><select data-placement-progress="${i.id}">${statuses.map(s=>`<option ${i.progress===s?"selected":""}>${s}</option>`).join("")}</select></td><td><button class="linkbtn" data-edit-placement="${i.id}">Edit</button> <button class="linkbtn" data-delete-placement="${i.id}">Delete</button></td></tr>`).join("");
    return `<div class="toolbar"><input id="placementSearch" placeholder="Search companies"><select id="placementStatus"><option value="">All statuses</option>${statuses.map(s=>`<option>${s}</option>`).join("")}</select>${!applications?'<button class="primary" data-modal="placement">Add opportunity</button>':""}</div><div id="placementList">${tablePanel(applications?"My applications":"Placement opportunities",["Company","Role","Registration deadline","Eligibility","Status","Actions"],rows)}</div>`;
  }
  function placementCalendarPage(){
    const entries=data.items.filter(i=>i.category==="placement"&&i.deadline).sort((a,b)=>a.deadline.localeCompare(b.deadline));
    return panel("Placement dates","",entries.length?entries.map(i=>`<div class="list-row"><div class="row-main"><b>${val(i.company||i.title)}</b><small>Registration deadline · ${val(i.deadline)}</small></div><div class="row-actions">${chip(i.progress)}</div></div>`).join(""):empty("No placement dates are available."));
  }
  function interviewPage(){return `<div class="toolbar"><button class="primary" data-modal="interview">Add preparation item</button></div>`+tablePanel("Interview preparation",["Company","Topic","Question","Status","Actions"],data.interview_prep.map(p=>`<tr><td>${val(p.company)}</td><td>${val(p.topic)}</td><td>${val(p.question)}</td><td><button class="linkbtn" data-interview-toggle="${p.id}" data-completed="${p.completed?0:1}">${chip(p.completed?"Completed":"In progress")}</button></td><td><button class="linkbtn" data-edit-interview="${p.id}">Edit</button> <button class="linkbtn" data-delete-interview="${p.id}">Delete</button></td></tr>`).join(""))}
  function automationPage(){const gmail=data.integrations.find(i=>i.provider==="Gmail");return `<div class="grid3"><section class="card"><div class="card-label">Gmail status</div><div class="card-value">${chip(gmail?.status||"Disconnected")}</div><button class="ghost" id="syncEmail">Sync now</button></section><section class="card"><div class="card-label">Emails fetched</div><div class="card-value">${data.emails.length}</div></section><section class="card"><div class="card-label">Awaiting processing</div><div class="card-value">${data.emails.filter(e=>e.status==="needs_approval").length}</div></section></div><div class="grid2" style="margin-top:14px"><section class="panel"><h3>Synchronization</h3><p class="muted">Automatic local worker runs every 5 minutes for connected Gmail accounts.</p><button class="primary" id="syncEmail">Manual synchronization</button> <button class="ghost" id="loadSamples">Load demo emails</button> <button class="ghost" data-go="integrations">Configure Gmail</button></section><section class="panel"><h3>Processing health</h3><p>Suspicious emails: ${data.emails.filter(e=>e.status==="quarantined").length}</p><p>Pending approvals: ${pendingCount()}</p></section></div>`}
  function approvalsPage(){const rows=data.approvals.map(a=>{let d={};try{d=JSON.parse(a.data||"{}")}catch(e){}return `<section class="panel"><div class="panel-head"><h3>${val(d.title||"Approval request")}</h3>${chip(a.decision)}</div><p>${val(a.reason)}</p>${d.deadline?`<p class="muted">Extracted deadline: ${val(d.deadline)}</p>`:""}${a.decision==="pending"?`<div class="field"><label>Edit extracted deadline before approval</label><input type="datetime-local" value="${val(d.deadline||"")}" id="approvalDate-${a.id}"></div><button class="primary" data-approval="${a.id}" data-ok="1">Approve</button> <button class="ghost" data-approval="${a.id}" data-ok="0">Reject</button>`:""}</section>`}).join("");return rows||empty("Nothing is waiting for approval.");}
  function auditPage(){return tablePanel("Activity and audit log",["Time","Action","Status","Details"],data.audit_logs.map(a=>`<tr><td>${val(a.created)}</td><td>${val(a.action)}</td><td>${chip(a.status)}</td><td>${val(a.details)}</td></tr>`).join(""))}
  function notificationsPage(){return `<div class="toolbar"><button class="primary" id="readAll">Mark all as read</button><button class="ghost" id="testNotification">Test notification</button></div>`+(data.notifications.map(n=>`<div class="list-row"><div class="row-main"><b>${val(n.title)}</b><small>${val(n.body)} · ${val(n.category)}</small></div><div class="row-actions">${n.read?"":'<button class="ghost" data-read-notification="'+n.id+'">Mark read</button>'} <button class="linkbtn" data-delete-notification="${n.id}">Delete</button></div></div>`).join("")||empty("No notifications."))}
  function integrationsPage(){const providers=["Gmail","Google Calendar","Google Sheets","Telegram","AI Provider"];return tablePanel("Integrations",["Provider","Status","Details"],providers.map(name=>{const i=data.integrations.find(x=>x.provider===name);return `<tr><td>${name}</td><td>${chip(i?.status||"Disconnected")}</td><td>${val(i?.detail||"No credentials configured")}</td></tr>`}).join(""))+`<div class="grid2" style="margin-top:14px"><section class="panel"><h3>College Gmail</h3><p class="muted">Official Gmail API OAuth 2.0 with the readonly scope. Google credentials and refresh tokens stay on the backend.</p><button class="primary" id="connectGmail">Connect College Gmail</button>${data.gmail_oauth?'<button class="ghost" id="disconnectGmail">Disconnect Gmail</button><button class="ghost" id="syncNow">Sync now</button>':""}</section><section class="panel"><h3>Telegram and AI</h3><p class="muted">Configure provider credentials through server environment variables. These values never appear in frontend code.</p><button class="ghost" id="testTelegram">Test Telegram</button> <button class="ghost" id="testNotification">Test in-app notification</button></section></div>`}
  function settingsPage(){const p=data.profile||{};return `<div class="tabs"><button class="tab active" data-setting-tab="profileSection">Profile</button><button class="tab" data-setting-tab="academicSection">Academic preferences</button><button class="tab" data-setting-tab="appearanceSection">Appearance</button></div><form id="profileForm"><section id="profileSection"><div class="form-grid"><div class="field"><label>Name</label><input name="name" value="${val(p.name||data.user.name)}"></div><div class="field"><label>Email</label><input name="email" value="${val(p.email||"")}"></div><div class="field"><label>College</label><input name="college" value="${val(p.college||"")}"></div></div></section><section id="academicSection"><div class="form-grid"><div class="field"><label>Department</label><input name="department" value="${val(p.department||"")}"></div><div class="field"><label>Semester</label><input name="semester" value="${val(p.semester||"")}"></div><div class="field"><label>Graduation year</label><input name="graduation_year" value="${val(p.graduation_year||"")}"></div><div class="field"><label>CGPA</label><input name="cgpa" value="${val(p.cgpa||"")}"></div></div></section><section id="appearanceSection"><div class="field"><label>Theme</label><select name="theme"><option ${p.theme==="light"?"selected":""}>light</option><option ${p.theme==="dark"?"selected":""}>dark</option></select></div></section><button class="primary">Save settings</button> <button type="button" class="ghost" id="logout">Log out</button></form><section class="panel" style="margin-top:14px"><h3>Account security</h3><form id="passwordForm"><div class="form-grid"><div class="field"><label>Current password</label><input name="current" type="password" required></div><div class="field"><label>New password</label><input name="password" type="password" minlength="8" required></div></div><button class="primary">Change password</button></form><button class="ghost" id="deleteAccount" style="margin-top:12px;color:var(--danger)">Delete account</button></section>`}
  function helpPage(){return `<div class="grid2"><section class="panel"><h3>Getting started</h3><p>1. Create or connect Gmail credentials.</p><p>2. Load or synchronize email data.</p><p>3. Review uncertain extraction in Approval Center.</p></section><section class="panel"><h3>Frequently asked questions</h3><p><b>Why was an email quarantined?</b><br><span class="muted">The Shield layer detected suspicious hidden instructions or malicious content.</span></p><p><b>Why is an extraction awaiting approval?</b><br><span class="muted">The date or confidence level was uncertain and requires explicit review.</span></p></section></div>`}
  function settingsPage(){
    const items=[["profile","Profile"],["academic","Academic Information"],["gmail","Gmail Integration"],["calendar","Google Calendar Integration"],["sheets","Google Sheets Integration"],["telegram","Telegram Integration"],["ai","AI Configuration"],["automation","Email Automation"],["audit","Activity & Audit Logs"],["appearance","Appearance"],["security","Account Security"],["help","Help & Support"]];
    let body="";
    if(settingsTab==="profile")body=`<form id="profileForm"><div class="form-grid"><div class="field"><label>Full name</label><input name="name" value="${val(data.profile.name||data.user.name)}"></div><div class="field"><label>Email</label><input name="email" value="${val(data.profile.email||"")}"></div><div class="field"><label>College</label><input name="college" value="${val(data.profile.college||"")}"></div></div><button class="primary">Save profile</button></form>`;
    else if(settingsTab==="academic")body=`<form id="academicForm"><div class="form-grid"><div class="field"><label>Department</label><input name="department" value="${val(data.profile.department||"")}"></div><div class="field"><label>Semester</label><input name="semester" value="${val(data.profile.semester||"")}"></div><div class="field"><label>Graduation year</label><input name="graduation_year" inputmode="numeric" value="${val(data.profile.graduation_year||"")}"></div><div class="field"><label>CGPA</label><input name="cgpa" inputmode="decimal" value="${val(data.profile.cgpa||"")}"></div><div class="field"><label>Active backlogs</label><input name="active_backlogs" inputmode="numeric" value="${val(data.profile.active_backlogs||"")}" placeholder="Leave blank if unknown"></div><div class="field"><label>Skills</label><textarea name="skills" placeholder="Comma-separated, e.g. Python, SQL, communication">${esc(data.profile.skills||"")}</textarea><small class="muted">Only skills you report here are used to compare against extracted role requirements.</small></div></div><button class="primary">Save academic information</button></form>`;
    else if(settingsTab==="gmail"){
      const gmail=data.integrations.find(x=>x.provider==="Gmail");
      const oauth=data.gmail_oauth;
      body=`<section class="panel"><h3>College Gmail connection</h3><p>${chip(gmail?.status||"Disconnected")} ${val(oauth?.email||data.user.gmail||"")}</p><p class="muted">ARUVIQ uses Google OAuth 2.0 and the <code>gmail.readonly</code> scope. Refresh tokens are encrypted by the backend and are never sent to frontend JavaScript.</p>${oauth?.last_sync?`<p class="muted">Last successful synchronization: ${val(oauth.last_sync)}</p>`:"<p class=\"muted\">No successful OAuth synchronization yet.</p>"}${oauth?.sync_error?`<p class="chip red">${val(oauth.sync_error)}</p>`:""}<div class="toolbar"><button class="primary" id="connectGmail">${oauth?"Reconnect College Gmail":"Connect College Gmail"}</button>${oauth?'<button class="ghost" id="syncNow">Sync now</button><button class="ghost" id="disconnectGmail">Disconnect Gmail</button>':""}</div></section>`;
    }
    else if(settingsTab==="calendar"){
      const calendar=data.integrations.find(x=>x.provider==="Google Calendar");
      const oauth=data.calendar_oauth;
      body=`<section class="panel"><h3>Google Calendar connection</h3><p>${chip(calendar?.status||"Disconnected")} ${val(oauth?.email||"")}</p><p class="muted">ARUVIQ uses Google OAuth 2.0 with the <code>calendar.events</code> scope. Refresh tokens are encrypted on the backend and never sent to this page.</p>${oauth?.last_sync?`<p class="muted">Last successful synchronization: ${val(oauth.last_sync)}</p>`:"<p class=\"muted\">No successful OAuth synchronization yet.</p>"}${oauth?.sync_error?`<p class="chip red">${val(oauth.sync_error)}</p>`:""}<div class="toolbar"><button class="primary" id="connectCalendar">${oauth?"Reconnect Google Calendar":"Connect Google Calendar"}</button>${oauth?'<button class="ghost" id="syncCalendar">Sync now</button><button class="ghost" id="disconnectCalendar">Disconnect Calendar</button>':""}<button class="ghost" id="downloadIcs">Download .ics calendar</button></div></section>`;
    }
    else if(settingsTab==="sheets")body=integrationSettings("Google Sheets","Google Sheets export is available only through the configured backend service account. No browser-side credential entry is provided.",'<span class="muted">Configure GOOGLE_SERVICE_ACCOUNT_FILE and GOOGLE_SHEET_ID on the server.</span>');
    else if(settingsTab==="telegram")body=integrationSettings("Telegram","Telegram uses server-side bot credentials. A test send verifies the configured connection.",'<button class="primary" id="testTelegram">Send test notification</button>');
    else if(settingsTab==="ai")body=integrationSettings("AI Provider","Extraction uses the backend-configured AI provider. API keys stay on the server.",'<span class="muted">Configure ANTHROPIC_API_KEY in the server environment.</span>');
    else if(settingsTab==="automation")body=automationPage();
    else if(settingsTab==="audit")body=auditPage();
    else if(settingsTab==="appearance")body=`<form id="appearanceForm"><div class="field"><label>Theme</label><select name="theme"><option value="light" ${data.profile.theme==="light"?"selected":""}>Light</option><option value="dark" ${data.profile.theme==="dark"?"selected":""}>Dark</option></select></div><button class="primary">Save appearance</button></form>`;
    else if(settingsTab==="security")body=`<section class="panel"><h3>Change password</h3><form id="passwordForm"><div class="form-grid"><div class="field"><label>Current password</label><input name="current" type="password" required></div><div class="field"><label>New password</label><input name="password" type="password" minlength="8" required></div></div><button class="primary">Change password</button></form><hr><button class="ghost" id="logout">Log out</button> <button class="ghost danger-button" id="deleteAccount">Delete account</button></section>`;
    else if(settingsTab==="help")body=helpPage();
    return `<div class="tabs page-tabs">${items.map(([id,label])=>`<button class="tab ${settingsTab===id?"active":""}" data-tab-page="settings" data-tab-value="${id}">${label}</button>`).join("")}</div>${body}`;
  }
  function integrationSettings(provider,description,actions){
    const integration=data.integrations.find(x=>x.provider===provider);
    return panel(provider,chip(integration?.status||"Disconnected"),`<p>${esc(description)}</p><p class="muted">${esc(integration?.detail||"No provider credentials are configured.")}</p>${actions}`);
  }
  function notificationsPage(){
    const prefsKey="campus-notification-prefs:"+data.user.name;
    let prefs={};try{prefs=JSON.parse(localStorage.getItem(prefsKey)||"{}")}catch(_){}
    const filtered=data.notifications.filter(n=>notificationFilter==="all"||(notificationFilter==="unread"?!n.read:(n.category||"").toLowerCase()===notificationFilter.toLowerCase()));
    const filters=["all","unread","Placement","Examination","Assignment","Interview","Calendar","Academic","System"];
    const rows=filtered.map(n=>`<div class="list-row notification-row ${n.read?"":"unread"}"><div class="row-main"><b>${val(n.title)}</b><small>${val(n.body)} · ${val(n.category)} · ${val(n.created)}</small></div><div class="row-actions">${n.read?"":`<button class="ghost" data-read-notification="${n.id}">Mark read</button>`} <button class="linkbtn" data-delete-notification="${n.id}">Delete</button></div></div>`).join("")||empty("No notifications in this filter.");
    return `<section class="panel"><div class="panel-head"><h3>Notification center</h3><div class="right"><button class="primary" id="readAll">Mark all as read</button></div></div><div class="tabs page-tabs">${filters.map(f=>`<button class="tab ${notificationFilter===f?"active":""}" data-notification-filter="${f}">${f==="all"?"All":f==="unread"?"Unread":f}</button>`).join("")}</div>${rows}</section><section class="panel" style="margin-top:14px"><div class="panel-head"><h3>Notification preferences</h3></div>${["deadline_reminders","placement_alerts","examination_alerts","assignment_alerts","telegram_alerts"].map((k,i)=>`<label class="preference-row"><span>${["Deadline reminders","Placement alerts","Examination alerts","Assignment alerts","Telegram alerts"][i]}</span><input type="checkbox" data-notification-pref="${k}" ${prefs[k]===false?"":"checked"}></label>`).join("")}<button class="ghost" id="saveNotificationPrefs">Save preferences</button></section>`;
  }
  function dashboard(){
    const now=new Date(),today=now.toISOString().slice(0,10);
    const openTasks=data.tasks.filter(t=>t.status!=="Completed");
    const deadlines=[
      ...openTasks.filter(t=>t.deadline).map(t=>({title:t.title,date:t.deadline,type:t.category||"Task"})),
      ...data.examinations.filter(x=>x.exam_date).map(x=>({title:x.subject,date:x.exam_date,type:"Examination"})),
      ...data.items.filter(x=>x.deadline&&x.state==="verified").map(x=>({title:x.company||x.title,date:x.deadline,type:x.category==="placement"?"Placement deadline":x.category})),
      ...data.events.filter(x=>x.start_at).map(x=>({title:x.title,date:x.start_at,type:x.category||"Event"}))
    ].filter(x=>days(x.date)>=0).sort((a,b)=>a.date.localeCompare(b.date)).slice(0,5);
    const todayRows=[
      ...data.events.filter(e=>(e.start_at||"").startsWith(today)).map(e=>({title:e.title,date:e.start_at,type:e.category||"Event"})),
      ...openTasks.filter(t=>(t.deadline||"").startsWith(today)).map(t=>({title:t.title,date:t.deadline,type:"Task"})),
      ...data.examinations.filter(x=>(x.exam_date||"").startsWith(today)).map(x=>({title:x.subject,date:x.exam_date,type:"Examination"}))
    ].sort((a,b)=>a.date.localeCompare(b.date));
    const lineRows=items=>items.map(x=>`<div class="list-row"><div class="row-main"><b>${val(x.title)}</b><small>${val(x.type)} · ${val(x.date)}</small></div></div>`).join("")||empty("Nothing scheduled.");
    const recent=data.emails.slice(0,5).map(e=>`<div class="list-row"><div class="row-main"><b>${val(e.subject)}</b><small>${val(e.sender)} · ${val(e.received_at||"Date unavailable")}</small></div><div class="row-actions">${chip(e.category||"General")}</div></div>`).join("")||empty("No emails yet.");
    const announcements=data.emails.filter(e=>["exam","club"].includes(e.category)).slice(0,4).map(e=>`<div class="list-row"><div class="row-main"><b>${val(e.subject)}</b><small>${val(e.category)} · ${val(e.status)}</small></div></div>`).join("")||empty("No announcements found in stored emails.");
    const placements=data.items.filter(i=>i.category==="placement"&&i.state==="verified").slice(0,4).map(i=>`<div class="list-row"><div class="row-main"><b>${val(i.company||i.title)}</b><small>${val(i.title)} · Deadline ${val(i.deadline||"not stated")}</small></div><div class="row-actions">${chip((data.opportunity_matches.find(m=>m.item_id===i.id)||{}).status||"Needs profile")}</div></div>`).join("")||empty("No verified placement opportunities stored.");
    const activities=data.audit_logs.slice(0,5).map(a=>`<div class="list-row"><div class="row-main"><b>${val(a.action)}</b><small>${val(a.created)} · ${val(a.details)}</small></div>${chip(a.status)}</div>`).join("")||empty("No activity recorded yet.");
    const daily=data.daily_priority||{};
    return `<section class="dashboard-welcome"><div><p class="eyebrow">ARUVIQ · YOUR STUDENT LIFE, INTELLIGENTLY CONNECTED</p><h1>Good ${now.getHours()<12?"morning":now.getHours()<18?"afternoon":"evening"}, ${val(data.profile.name||data.user.name)}.</h1><p class="muted">${now.toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric",year:"numeric"})}</p></div><div class="quick-actions"><button class="primary" data-modal="task">＋ Add task</button><button class="ghost" data-modal="event">＋ Add event</button><button class="ghost" data-go="placements">Explore Career Hub</button><button class="ghost" data-go="settings" data-settings-tab="gmail">Connect Gmail</button></div></section><div class="cards dashboard-stats"><section class="card"><div class="card-label">Emails processed</div><div class="card-value">${data.emails.filter(e=>e.status==="processed").length}</div><div class="card-sub">of ${data.emails.length} received</div></section><section class="card"><div class="card-label">Upcoming deadlines</div><div class="card-value">${deadlines.length}</div><div class="card-sub">tasks, exams, events and placements</div></section><section class="card"><div class="card-label">Pending tasks</div><div class="card-value">${openTasks.length}</div><div class="card-sub">not marked complete</div></section><section class="card"><div class="card-label">Eligible opportunities</div><div class="card-value">${data.opportunity_matches.filter(m=>m.status==="eligible").length}</div><div class="card-sub">only where profile and notice evidence is sufficient</div></section></div><div class="grid2 priority-grid">${priorityRows("Must do today",daily.must_do_today)}${priorityRows("Important this week",daily.important_this_week)}${priorityRows("Upcoming opportunities",daily.upcoming_opportunities)}${panel("Priority method","",`<p class="muted">${val(daily.basis||"Stored dates and user-set priorities; no unsupported score.")}</p>`)}</div><div class="grid2 dashboard-grid">${panel("Today's schedule","",lineRows(todayRows))}${panel("Upcoming deadlines","",lineRows(deadlines))}${panel("Recent emails",'<button class="linkbtn" data-go="inbox">View all</button>',recent)}${panel("Important announcements","",announcements)}${panel("Upcoming placement drives",'<button class="linkbtn" data-go="placements">View Career Hub</button>',placements)}${panel("Recent activities",'<button class="linkbtn" data-go="settings" data-settings-tab="audit">View audit log</button>',activities)}</div>`;
  }
  function bindPage(){
    const content=document.getElementById("content");
    content.onclick=e=>{
      const tab=e.target.closest("[data-tab-page]");
      if(tab){setRoute(tab.dataset.tabPage,tab.dataset.tabValue);return}
      const notif=e.target.closest("[data-notification-filter]");
      if(notif){notificationFilter=notif.dataset.notificationFilter;setRoute("notifications",notificationFilter);return}
      const go=e.target.closest("[data-go]");
      if(go){const page=go.dataset.go==="integrations"?"settings":go.dataset.go;const tab=go.dataset.settingsTab||go.dataset.inboxTab||(page==="settings"?"gmail":undefined);setRoute(page,tab);return}
      const source=e.target.closest("[data-open-email]");
      if(source){inboxFocusEmail=Number(source.dataset.openEmail);inboxTab="all";searchQuery="";setRoute("inbox","all");return}
      const important=e.target.closest("[data-email-important]");
      if(important){act("/api/emails/action",{id:important.dataset.emailImportant,important:important.dataset.important==="1"});return}
      const archive=e.target.closest("[data-email-archive]");
      if(archive){act("/api/emails/action",{id:archive.dataset.emailArchive,archived:true})}
    };
    document.querySelectorAll("[data-modal]").forEach(b=>b.onclick=()=>openModal(b.dataset.modal));
    document.querySelectorAll("[data-delete-task]").forEach(b=>b.onclick=()=>{if(confirm("Delete this task?"))act("/api/tasks/delete",{id:b.dataset.deleteTask})});
    document.querySelectorAll("[data-edit-task]").forEach(b=>b.onclick=()=>openModal("task",data.tasks.find(t=>t.id==b.dataset.editTask)));
    document.querySelectorAll("[data-edit-event]").forEach(b=>b.onclick=()=>openModal("event",data.events.find(x=>x.id==b.dataset.editEvent)));
    document.querySelectorAll("[data-delete-event]").forEach(b=>b.onclick=()=>{if(confirm("Delete this event?"))act("/api/events/delete",{id:b.dataset.deleteEvent})});
    document.querySelectorAll("[data-edit-exam]").forEach(b=>b.onclick=()=>openModal("exam",data.examinations.find(x=>x.id==b.dataset.editExam)));
    document.querySelectorAll("[data-delete-exam]").forEach(b=>b.onclick=()=>{if(confirm("Delete this examination?"))act("/api/examinations/delete",{id:b.dataset.deleteExam})});
    document.querySelectorAll("[data-edit-study]").forEach(b=>b.onclick=()=>openModal("study",data.study_plans.find(x=>x.id==b.dataset.editStudy)));
    document.querySelectorAll("[data-delete-study]").forEach(b=>b.onclick=()=>{if(confirm("Delete this study plan?"))act("/api/study/delete",{id:b.dataset.deleteStudy})});
    document.querySelectorAll("[data-study-toggle]").forEach(b=>b.onclick=()=>{const s=data.study_plans.find(x=>x.id==b.dataset.studyToggle);act("/api/study/save",{...s,completed:b.dataset.completed==="1"})});
    document.querySelectorAll("[data-edit-interview]").forEach(b=>b.onclick=()=>openModal("interview",data.interview_prep.find(x=>x.id==b.dataset.editInterview)));
    document.querySelectorAll("[data-delete-interview]").forEach(b=>b.onclick=()=>{if(confirm("Delete this preparation item?"))act("/api/interview/delete",{id:b.dataset.deleteInterview})});
    document.querySelectorAll("[data-interview-toggle]").forEach(b=>b.onclick=()=>{const p=data.interview_prep.find(x=>x.id==b.dataset.interviewToggle);act("/api/interview/save",{...p,completed:b.dataset.completed==="1"})});
    document.querySelectorAll("[data-priority-edit]").forEach(s=>s.onchange=()=>act("/api/priority/action",{action_key:s.dataset.priorityEdit,priority:s.value}));
    document.querySelectorAll("[data-priority-dismiss]").forEach(b=>b.onclick=()=>act("/api/priority/action",{action_key:b.dataset.priorityDismiss,dismissed:true}));
    document.querySelectorAll("[data-priority-restore]").forEach(b=>b.onclick=()=>act("/api/priority/action",{action_key:b.dataset.priorityRestore,dismissed:false}));
    document.querySelectorAll("[data-study-skill]").forEach(b=>b.onclick=()=>openModal("study",{subject:"Career preparation",topic:b.dataset.studySkill,target:"",date:""}));
    document.querySelectorAll("[data-prep-topic]").forEach(b=>b.onclick=()=>openModal("interview",{company:"",topic:b.dataset.prepTopic,question:"",answer:""}));
    document.querySelectorAll("[data-edit-placement]").forEach(b=>b.onclick=()=>openModal("placement",data.items.find(x=>x.id==b.dataset.editPlacement)));
    document.querySelectorAll("[data-delete-placement]").forEach(b=>b.onclick=()=>{if(confirm("Delete this placement?"))act("/api/delete",{id:b.dataset.deletePlacement})});
    document.querySelectorAll("[data-placement-progress]").forEach(s=>s.onchange=()=>act("/api/progress",{id:s.dataset.placementProgress,progress:s.value}));
    document.querySelectorAll("[data-approval]").forEach(b=>b.onclick=()=>{
      const id=b.dataset.approval,ok=b.dataset.ok==="1";
      const date=document.getElementById("approvalDate-"+id)?.value||"";
      act("/api/approve",{id,ok,deadline:date});
    });
    document.querySelectorAll("[data-read-notification]").forEach(b=>b.onclick=()=>act("/api/notifications/read",{id:b.dataset.readNotification}));
    document.querySelectorAll("[data-delete-notification]").forEach(b=>b.onclick=()=>act("/api/notifications/delete",{id:b.dataset.deleteNotification}));
    document.getElementById("readAll")?.addEventListener("click",()=>act("/api/notifications/read",{all:true}));
    document.querySelectorAll("#testNotification").forEach(b=>b.onclick=()=>act("/api/notifications/test"));
    document.getElementById("testTelegram")?.addEventListener("click",()=>act("/api/integrations/test",{provider:"Telegram"}));
    document.querySelectorAll("#syncEmail").forEach(b=>b.onclick=()=>act("/api/sync",{}));
    document.getElementById("loadSamples")?.addEventListener("click",()=>act("/api/sync",{samples:true}));
    document.getElementById("downloadIcs")?.addEventListener("click",()=>window.open("/calendar.ics","_blank"));
    document.getElementById("emailSearch")?.addEventListener("input",e=>{searchQuery=e.target.value;document.getElementById("emailList").innerHTML=emailRows(e.target.value)});
    document.getElementById("emailFilter")?.addEventListener("change",e=>{inboxCategory=e.target.value;document.getElementById("emailList").innerHTML=emailRows(document.getElementById("emailSearch").value)});
    document.getElementById("emailDate")?.addEventListener("change",()=>document.getElementById("emailList").innerHTML=emailRows(document.getElementById("emailSearch").value));
    document.getElementById("taskSearch")?.addEventListener("input",e=>{
      const q=e.target.value.toLowerCase();
      document.querySelectorAll(".task-card").forEach(card=>card.style.display=card.textContent.toLowerCase().includes(q)?"":"none");
    });
    const filterPlacements=()=>{
      const q=(document.getElementById("placementSearch")?.value||"").toLowerCase();
      const status=document.getElementById("placementStatus")?.value||"";
      document.querySelectorAll("#placementList tbody tr").forEach(row=>{
        const rowText=row.textContent.toLowerCase();
        row.style.display=(!q||rowText.includes(q))&&(!status||rowText.includes(status.toLowerCase()))?"":"none";
      });
    };
    document.getElementById("placementSearch")?.addEventListener("input",filterPlacements);
    document.getElementById("placementStatus")?.addEventListener("change",filterPlacements);
    document.querySelectorAll("[data-notification-pref]").forEach(i=>{
      let prefs={};try{prefs=JSON.parse(localStorage.getItem("campus-notification-prefs:"+data.user.name)||"{}")}catch(_){}
      if(Object.prototype.hasOwnProperty.call(prefs,i.dataset.notificationPref))i.checked=!!prefs[i.dataset.notificationPref];
    });
    document.getElementById("chatform")?.addEventListener("submit",async e=>{
      e.preventDefault();const input=document.getElementById("question"),messages=document.getElementById("messages"),q=input.value.trim();if(!q)return;
      messages.insertAdjacentHTML("beforeend",`<div class="message user">${esc(q)}</div>`);input.value="";
      try{
        const r=await api("/api/assistant",{question:q});
        const citations=(r.references||[]).map(ref=>ref.source_email_id
          ?`<button class="linkbtn" data-open-email="${ref.source_email_id}">${val(ref.source_subject||ref.title)} · source email</button>`
          :`<span class="ai-citation">${val(ref.type)} #${val(ref.id)} · ${val(ref.title)}</span>`).join("");
        messages.insertAdjacentHTML("beforeend",`<div class="message ai grounded-answer">${esc(r.answer)}${citations?`<div class="ai-citations"><b>Evidence</b>${citations}</div>`:""}</div>`);
      }catch(x){messages.insertAdjacentHTML("beforeend",`<div class="message ai">${esc(x.message)}</div>`)}
      messages.scrollTop=messages.scrollHeight;
    });
    document.getElementById("profileForm")?.addEventListener("submit",e=>{e.preventDefault();act("/api/profile/save",{...data.profile,...Object.fromEntries(new FormData(e.target))})});
    document.getElementById("academicForm")?.addEventListener("submit",e=>{e.preventDefault();act("/api/profile/save",{...data.profile,...Object.fromEntries(new FormData(e.target))})});
    document.getElementById("appearanceForm")?.addEventListener("submit",e=>{e.preventDefault();act("/api/profile/save",{...data.profile,...Object.fromEntries(new FormData(e.target))})});
    document.getElementById("passwordForm")?.addEventListener("submit",e=>{e.preventDefault();act("/api/password/change",Object.fromEntries(new FormData(e.target)))});
    document.getElementById("deleteAccount")?.addEventListener("click",async()=>{
      if(!confirm("Delete your account and all stored campus data?"))return;
      if(await act("/api/account/delete",{})){data=null;render()}
    });
    document.getElementById("logout")?.addEventListener("click",async()=>{await api("/api/logout",{});data=null;render()});
    document.getElementById("connectGmail")?.addEventListener("click",async()=>{
      try{
        const r=await api("/api/gmail/oauth/start", {});
        window.location.assign(r.authorization_url);
      }catch(e){toast(e.message)}
    });
    document.getElementById("connectCalendar")?.addEventListener("click",async()=>{
      try{
        const r=await api("/api/calendar/oauth/start", {});
        window.location.assign(r.authorization_url);
      }catch(e){toast(e.message)}
    });
    document.getElementById("syncCalendar")?.addEventListener("click",async()=>{
      try{
        const r=await api("/api/calendar/sync", {});
        toast(`Calendar sync complete: ${r.created} created, ${r.updated} updated, ${r.deleted} deleted`);
        await load();
      }catch(e){toast(e.message)}
    });
    document.getElementById("disconnectCalendar")?.addEventListener("click",()=>{
      if(confirm("Disconnect Google Calendar?")){
        act("/api/calendar/disconnect", {}).then(ok=>{if(ok)toast("Google Calendar disconnected")});
      }
    });
    document.getElementById("disconnectGmail")?.addEventListener("click",()=>{if(confirm("Disconnect this Google Gmail account?"))act("/api/gmail/disconnect",{})});
    document.getElementById("syncNow")?.addEventListener("click",()=>act("/api/sync",{}));
    document.getElementById("saveNotificationPrefs")?.addEventListener("click",()=>{
      const prefs={};document.querySelectorAll("[data-notification-pref]").forEach(i=>prefs[i.dataset.notificationPref]=i.checked);
      localStorage.setItem("campus-notification-prefs:"+data.user.name,JSON.stringify(prefs));toast("Notification preferences saved");
    });
  }
  function openModal(type,record){
    const r=record||{};
    const fields={
      task:[["title","Title"],["description","Description"],["category","Category"],["status","Status"],["priority","Priority"],["deadline","Deadline"]],
      event:[["title","Title"],["description","Description"],["category","Category"],["start_at","Start"],["end_at","End"],["reminder","Reminder"]],
      exam:[["subject","Subject"],["exam_type","Exam type"],["exam_date","Date"],["venue","Venue"],["instructions","Instructions"],["status","Status"]],
      study:[["subject","Subject"],["topic","Topic"],["target","Daily target"],["date","Date"]],
      placement:[["title","Role"],["company","Company"],["deadline","Registration deadline"],["eligibility","Eligibility"],["package","Package"],["link","Application link"],["summary","Summary"],["progress","Status"]],
      interview:[["company","Company"],["topic","Topic"],["question","Question"],["answer","Notes"]]
    };
    const opts={category:["Assignment","Project","Examination","Placement Preparation","Personal","Other"],status:["Not Started","In Progress","Completed"],priority:["Low","Medium","High"],exam_type:["Examination","Quiz","Viva","Practical"],progress:["Pending","Interested","Applied","Online Assessment","Technical Interview","HR Interview","Selected","Rejected"]};
    let html=`<div class="modal-backdrop"><form class="modal" id="modalForm"><div class="modal-head"><h3>${r.id?"Edit":"Add"} ${type}</h3><button type="button" class="ghost" id="closeModal">Close</button></div><div class="form-grid">`;
    fields[type].forEach(([name,label])=>{
      const v=r[name]||"";let input;
      let choices=opts[name];
      if(name==="category"&&type==="event")choices=["Examination","Assignment","Placement drive","Interview","Workshop","Hackathon","Personal"];
      if(name==="status"&&type==="exam")choices=["Upcoming","Completed","Cancelled"];
      if(choices)input=`<select name="${name}">${choices.map(x=>`<option ${v===x?"selected":""}>${x}</option>`).join("")}</select>`;
      else if(["description","instructions","summary","answer","question"].includes(name))input=`<textarea name="${name}">${esc(v)}</textarea>`;
      else if(name.includes("date")||name==="deadline"||name.includes("at"))input=`<input name="${name}" type="${name==="deadline"||name==="exam_date"?"datetime-local":"datetime-local"}" value="${esc(v)}">`;
      else input=`<input name="${name}" value="${esc(v)}">`;
      html+=`<div class="field"><label>${label}</label>${input}</div>`;
    });
    html+=`</div><button class="primary">Save</button></form></div>`;document.body.insertAdjacentHTML("beforeend",html);
    document.getElementById("closeModal").onclick=()=>document.querySelector(".modal-backdrop").remove();
    document.getElementById("modalForm").onsubmit=async e=>{e.preventDefault();const body=Object.fromEntries(new FormData(e.target));if(r.id)body.id=r.id;
      const path={task:"/api/tasks/save",event:"/api/events/save",exam:"/api/examinations/save",study:"/api/study/save",placement:"/api/placements/save",interview:"/api/interview/save"}[type];
      if(await act(path,body))document.querySelector(".modal-backdrop").remove();
    };
  }
  async function render(){
    if(dataLoading&&!data){root.innerHTML='<div class="loading-state"><span class="spinner"></span><span>Loading your workspace…</span></div>';return}
    if(!data){auth();return}shell();
  }
  window.addEventListener("popstate",()=>{restoreRoute();render()});
  window.addEventListener("hashchange",()=>{restoreRoute();render()});
  restoreRoute();
  load();
})();
