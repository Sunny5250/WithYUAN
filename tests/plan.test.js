const test = require("node:test");
const assert = require("node:assert/strict");
const helpers = import("../frontend/plan-utils.mjs");

const plan = {
  uid:"maoyan-19", title:"巡演", date:"2026-12-28", time:"19:00",
  city:"杭州", venue:"体育中心", status:"想去", artistNames:["张远"],
  seat:"贵宾区第一排", price:"1288", note:"集合口令",
};

test("local plan records keep their own fields and survive a source date change or disappearance", async () => {
  const { reconcile } = await helpers;
  const live = { date:"2027-01-02", time:"19:30", city:"苏州", saleStatus:"补票" };
  const changed = reconcile(plan, live);
  assert.deepEqual(changed, { ...plan, ...live });
  assert.deepEqual(reconcile(changed), changed);
  assert.equal(reconcile({ ...plan, overrides:["time"] }, live).time, "19:00");
  const attended = { ...plan, status:"已参加" };
  assert.deepEqual(reconcile(attended, live), attended);
  const sale = reconcile(plan, { ...live, saleOnly:true });
  assert.equal(sale.date, plan.date);
  assert.equal(sale.saleStatus, "补票");
});

test("countdowns and conflicts compare calendar dates and exclude cancelled, postponed and past visits", async () => {
  const { daysUntil, conflictsFor, validDate } = await helpers;
  assert.equal(daysUntil("2027-01-01","2026-12-31"),1);
  assert.equal(daysUntil("2028-03-01","2028-02-28"),2);
  assert.equal(validDate("2026-02-29"),false);
  const second = { ...plan, uid:"other", time:"17:00", status:"已购票" };
  const records = [
    plan, second, { ...second, uid:"other-day", date:"2026-12-29" },
    { ...second, uid:"cancelled", saleStatus:"已取消" }, { ...second, uid:"delay", saleStatus:"延期" },
    { ...second, uid:"seen", status:"已参加" },
  ];
  assert.deepEqual(conflictsFor(plan, records, "2026-12-28"), [second]);
  assert.deepEqual(conflictsFor(plan, records, "2026-12-29"), []);
});

test("annual review aggregates attended dates only, and its poster contains no private details", async () => {
  const { summarize, shareData, splitArtists } = await helpers;
  const first = { ...plan, status:"已参加" };
  const second = { ...first, city:"杭州市", uid:"second", artistNames:splitArtists("张远、苏醒，张远, 陆虎") };
  assert.deepEqual(splitArtists("0713 / 厚米团、十个勤天"),["0713 / 厚米团","十个勤天"]);
  const rows = [plan, first, second, { ...first, uid:"prev", date:"2025-12-28" },
    { ...first, uid:"future", date:"2026-12-31" }];
  const summary = summarize(rows, "2026", "2026-12-28");
  assert.deepEqual(summary.upcoming,[plan]);
  assert.deepEqual(summary.artists,["张远","苏醒","陆虎"]);
  assert.deepEqual(summary.cities,["杭州"]);
  assert.equal(summary.days.get(first.date),2);
  const output = shareData(summary, "2026");
  assert.deepEqual(output, {
    year:"2026", shows:2, cities:1, artists:3, months:[0,0,0,0,0,0,0,0,0,0,0,2],
  });
});

test("venue links contain only map parameters, and non-physical venues have no map", async () => {
  const { venueMap } = await helpers;
  const name = "剧院 #2 & 城市广场";
  const url = new URL(venueMap({ ...plan, venue:name }));
  assert.equal(url.host,"uri.amap.com");
  assert.equal(url.searchParams.get("keyword"),name);
  assert.equal(url.searchParams.get("city"),plan.city);
  assert.equal(url.searchParams.has("seat"),false);
  assert.equal(venueMap({ ...plan, city:"线上" }),"");
  assert.equal(venueMap({ ...plan, venue:"大麦" }),"");
});

test("edits use the stable UID, keep other concerts, and never overwrite unreadable storage", async () => {
  const { readPlans, writePlan, PLAN_KEY } = await helpers;
  const storage = { getItem:k=>storage[k] ?? null, setItem:(k,v)=>{storage[k]=v;} };
  const other = { ...plan, uid:"other" };
  writePlan(storage,plan);
  writePlan(storage,other);
  const changed = { ...plan, status:"已购票", price:"699" };
  writePlan(storage,changed);
  assert.deepEqual(readPlans(storage),[other,changed]);
  writePlan(storage,other,true);
  assert.deepEqual(readPlans(storage),[changed]);
  storage[PLAN_KEY] = "!corrupt";
  assert.throws(()=>writePlan(storage,plan));
  assert.equal(storage[PLAN_KEY],"!corrupt");
});
