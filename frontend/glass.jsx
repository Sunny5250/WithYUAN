import { useLayoutEffect, useRef, useState } from "react";
import {createRoot} from "react-dom/client";
import {flushSync} from "react-dom";
import {Button, Glass, SearchField, SegmentedControl, TabBar} from "glisse";
import {Plan, openPlanEditor, hasPlan} from "./plan";
import {CalendarDialog} from "./calendar";
import {Preferences} from "./preferences";

const roots = new Map();
const get = id => document.getElementById(id);
function mount(node, component) {
  if (!node) return;
  let root = roots.get(node);
  if (!root) {
    root = createRoot(node);
    roots.set(node,root);
  }
  root.render(component);
}
function release() {
  for (const [element,root] of roots) if (!element.isConnected) {
    root.unmount();
    roots.delete(element);
  }
}

function Glyph({name}) {
  return <svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.85" fill="none"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
const entries = [["home","我的","heart"],["schedule","日程","list"],["feed","动态","radio"],
  ["tickets","票务","ticket"],["calendar","日历","calendar"],["accounts","账号","users"]];
function NavLink({href,...props}) {
  return <a {...props} data-view={href.slice(1)} href={href}/>;
}
function Navigation({view,compact}) {
  const items = entries.filter(([key])=>key!=="accounts" || !compact).map(([value,label,name])=>({
    value, href:"#"+value, label, icon:compact ? <Glyph name={name}/> : undefined,
  }));
  return <TabBar items={items} aria-label="主导航" link={NavLink}
    style={{width:"100%", "--lg-tab-width": `calc((100cqw - 2 * var(--lg-tab-inset)) / ${items.length})`}}
    value={items.some(t=>t.value===view)?view:"home"}
    onValueChange={v=>{if(v && location.hash!=="#"+v) location.hash=v;}}/>;
}

function Actions({small,staticSite,loaded,view,refreshing,query}) {
  const [expanded,expand] = useState(false);
  const input = useRef(null);
  const show = (open) => {
    expand(open);
    if (open) requestAnimationFrame(()=>input.current?.focus());
  };
  useLayoutEffect(()=>{
    window.WithGlass.expand = show;
  });
  const action=staticSite ? "检查更新" : "立即同步";
  return <>
    <Button id="mobileSearch" size="lg" aria-label={expanded?"取消搜索":"搜索"}
      aria-expanded={expanded} icon={<Glyph name={expanded?"x":"search"}/>}
      onClick={()=>{if(expanded) searchFor("");show(!expanded);}}/>
    <div id="searchBox" className={expanded?"glass-search expanded":"glass-search"}>
      <SearchField id="searchInput" aria-label="搜索" autoComplete="off" size="lg" ref={input}
        value={query} onValueChange={searchFor}
        placeholder={view==="accounts"?"搜索成员、账号、平台":"搜索艺人、城市、活动"}/>
    </div>
    <Button icon={<Glyph name="refresh"/>} id="refreshBtn" title={action} size="lg" loading={refreshing}
      aria-label={action} onClick={()=>triggerRefresh()}/>
    <Button icon={<Glyph name="settings"/>} size="lg" id="settingsBtn" hidden={staticSite} aria-label="同步设置" title="同步设置"/>
    <Button id="addEventBtn" disabled={!loaded} icon={<Glyph name="plus"/>} variant="filled"
      size="lg" aria-label="记日程" onClick={()=>openEventForm()}>{small ? undefined : "记日程"}</Button>
  </>;
}
function Options({items,value,change,name,attribute}) {
  const ref=useRef(null);
  useLayoutEffect(()=>{
    if(attribute) ref.current.querySelectorAll('button[role="radio"]').forEach((button,i)=>{
      button.setAttribute('data-'+attribute,items[i].value);
    });
  },[items,attribute]);
  return <SegmentedControl aria-label={name} ref={ref} items={items}
    value={value} onValueChange={change} style={{width:"100%", "--lg-tab-width":`calc(100cqw / ${items.length})`}}/>;
}
function segments(node,items,value,change,name,attribute) {
  if (!node) return;
  node.classList.add("glass-options");
  mount(node,<Options {...{items,value,change,name,attribute}}/>);
}
const options = list=>list.map(([value,label=value])=>({value,label}));
const groups=options([["全部"],["0713"],["十个勤天"],["个人艺人"]]);
const times=options([["upcoming","近期"],["all","全部"],["saved","收藏"]]);
const ranges=options([["全部"],["即将开票"],["售票中"],["缺货登记"],["其他"]]);
function shell(app) {
  const compact=window.innerWidth<=960;
  mount(get("navigation"),<Navigation view={app.view} compact={compact}/>);
  mount(get("actions"),<Actions query={app.rawQuery ?? app.query} refreshing={app.refreshing}
    small={window.innerWidth<=1120} staticSite={app.isStatic} loaded={app.loaded} view={app.view}/>);
  segments(get("groupFilters"),groups,app.group,chooseGroup,"团体与艺人","group");
  segments(get("timeRangeToggle"),times,app.timeRange,timeRange=>updateFilters({timeRange}),"日程范围","range");
}
function mountSurface(panel) {
  if (!panel || panel.firstElementChild?.classList.contains("glass-layer")) return;
  const layer=document.createElement("div");
  layer.className="glass-layer";
  layer.setAttribute("aria-hidden","true");
  panel.prepend(layer);
  panel.classList.add("has-lens");
  mount(layer,<Glass variant="regular" style={{width:"100%",height:"100%",borderRadius:"inherit"}}/>);
}
function update(app) {
  release();
  shell(app);
  const planning=app.view==="plan" || app.view==="year";
  const node=get("view-plan");
  if (planning || roots.has(node)) mount(node,planning ? <Plan state={app} mode={app.view}/> : null);
  if(!app.loaded) return;
  const page = document.querySelector(".view:not([hidden])");
  if(!page) return;
  mountSurface(page.querySelector(".daily-brief"));
  mountSurface(page.querySelector(".calendar-panel"));
  const tickets=page.querySelector("#ticketScope");
  if(tickets) segments(tickets,ranges,app.ticketType,ticketType=>updateFilters({ticketType}),"票务状态","ticket-type");
}

window.openPlanEditor=openPlanEditor;
window.openPreferences=artist=>{
  const node=get("modalRoot");
  mount(node,<Preferences key={artist.id} state={state} artist={artist}
    onClose={()=>{mount(node,null);render();}}/>);
};
window.WithGlass={
  init(app) {
    document.documentElement.classList.add("liquid");
    get("navigation").classList.remove("nav-tabs");
    get("groupFilters").classList.remove("group-tabs");
    get("timeRangeToggle").classList.remove("segmented");
    flushSync(()=>shell(app));
    let prev=window.innerWidth;
    window.addEventListener("resize",()=>{
      if(prev!==window.innerWidth){prev=window.innerWidth;shell(app);}
    });
  },
  calendar(props) {
    const node=get("modalRoot");
    mount(node,<CalendarDialog {...props} artists={state.artists} artist={state.artist} close={()=>mount(node,null)}/>);
  },
  update,segments,shell,hasPlan,
};
