// Run after the generated page loads. Returns a count or throws the first failing check.
function checkReport() {
  const find = selector => document.querySelector(selector);
  const all = selector => [...document.querySelectorAll(selector)];
  const data = JSON.parse(find('#data').textContent);
  const ids = () => all('tbody tr[data-id]').map(tr => tr.dataset.id);
  const set = (selector,value) => {
    const node = find(selector);
    node.value = value;
    node.dispatchEvent(new Event(selector==='#search'?'input':'change',{bubbles:true}));
  };
  let checks = 0;
  function expect(yes,why) {
    if (!yes) throw Error(why);
    checks++;
  }
  const aligned = rows => JSON.stringify(ids())===JSON.stringify(rows.map(r=>r.id));
  expect(data.length===108 && aligned(data),'initial order');
  expect(document.body.scrollWidth<=innerWidth,'no page overflow');
  expect(find('.results').scrollWidth<=find('.results').clientWidth+1,'no table overflow');
  expect(find('.bar').scrollWidth<=find('.bar').clientWidth+1,'no summary overflow');
  for (const status of ['FAIL','PASS','ERROR','NOT_TESTED']) {
    set('#status',status);
    expect(aligned(data.filter(r=>r.status===status)),status);
  }
  set('#status','FAIL');
  set('#search','AUdio · Baseline');
  expect(aligned(data.filter(r=>r.status==='FAIL'&&r.suite.startsWith('Audio'))),'combined filters');
  set('#search','totally absent name 12345');
  expect(!ids().length && !find('.blank').hidden,'empty');
  find('#reset').click();
  expect(aligned(data),'reset');
  for (const order of ['duration-asc','duration-desc']) {
    set('#sort',order);
    const sign=order==='duration-asc'?1:-1;
    const sorted=data.slice().sort((a,b)=>a.ms===null || b.ms===null ?
      Number(a.ms===null)-Number(b.ms===null) : sign*(Number(a.ms)-Number(b.ms)));
    expect(aligned(sorted),order);
  }
  set('#sort','name');
  expect(aligned(data.slice().sort((a,b)=>a.name.toLowerCase()<b.name.toLowerCase()?-1:
        a.name.toLowerCase()>b.name.toLowerCase()?1:0)),'name');
  find('#reset').click();
  find('tbody tr[data-id] button').click();
  expect(find('tbody pre').textContent===data[0].detail,'exact reason');
  expect(document.body.scrollWidth<=innerWidth,'expanded overflow');
  find('tbody tr[data-id] button').click();
  expect(!find('tbody pre'),'close');
  find('#expand').click();
  expect(all('tbody pre').length===data.length,'expand all');
  find('#expand').click();
  expect(!find('tbody pre'),'collapse all');
  for (const option of ['Verified','Baseline','All']) {
    const button=all('button').find(e=>e.textContent.trim().startsWith(option));
    expect(!!button,'switch '+option);
    button.click();
    const expected=data.filter(row=>option==='All'||row.suite.endsWith(option));
    expect(aligned(expected),'phase '+option);
  }
  find('#reset').click();
  return checks;
}
