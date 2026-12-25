{
  const $ = id => document.getElementById(id);
  const { years, groups, shapes, paid, top, scores, examples, build } = DATA;
  const STEPS = [1000, 5000, 15000, 30000]; // thousands of dollars; the same for every year
  const SCALE = ['Nothing', 'Under $1M', '$1M to $5M', '$5M to $15M', '$15M to $30M', 'Over $30M'];
  const counties = Object.keys(shapes);
  let year = years.indexOf(2020);
  let cause = -1; // -1 is every cause, otherwise an index into groups

  const sum = list => list.reduce((a, b) => a + b, 0);
  const amount = (county, y) => cause < 0 ? sum(paid[county][y]) : paid[county][y][cause];
  const stateTotals = years.map((_, y) => groups.map((_, g) => sum(Object.values(paid).map(c => c[y][g]))));
  const money = k => {
    if (Math.abs(k) >= 1e6) return `$${(k / 1e6).toFixed(2)} billion`;
    if (Math.abs(k) >= 1000) return `$${(k / 1000).toFixed(k >= 1e5 ? 0 : 1)} million`;
    return `$${Math.round(k * 1000).toLocaleString('en-US')}`;
  };
  const step = k => k <= 0 ? 0 : 1 + STEPS.filter(s => k >= s).length;
  const make = (tag, props = {}, ...kids) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  };
  const table = (head, rows) => make('table', {},
    make('thead', {}, make('tr', {}, ...head.map(h => make('th', { scope: 'col' }, h)))),
    make('tbody', {}, ...rows.map(r => make('tr', {}, ...r.map(c => make('td', {}, c))))));

  const tip = $('tip');
  const showTip = (event, lines) => {
    tip.replaceChildren(make('b', {}, lines[0]), ...lines.slice(1).map(l => make('div', {}, l)));
    tip.hidden = false;
    const x = Math.min(event.clientX + 14, innerWidth - tip.offsetWidth - 8);
    const y = event.clientY + tip.offsetHeight + 24 > innerHeight ? event.clientY - tip.offsetHeight - 14 : event.clientY + 16;
    tip.style.left = `${Math.max(8, x)}px`;
    tip.style.top = `${y}px`;
  };
  const hideTip = () => { tip.hidden = true; };

  const paths = Object.fromEntries(counties.map(name => {
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', shapes[name]);
    p.addEventListener('pointermove', e => {
      p.classList.add('on');
      p.parentNode.append(p);
      showTip(e, [`${name} County`, money(amount(name, year))]);
    });
    p.addEventListener('pointerleave', () => { p.classList.remove('on'); hideTip(); });
    $('map').append(p);
    return [name, p];
  }));

  $('cause').append(make('option', { value: -1 }, 'Every cause'), ...groups.map((g, i) => make('option', { value: i }, g)));
  $('cause').addEventListener('change', e => { cause = +e.target.value; draw(); });
  SCALE.forEach((label, i) => {
    const li = make('li', {}, label);
    li.style.setProperty('--c', `var(--m${i})`);
    $('scale').append(li);
  });

  const tallest = Math.max(...stateTotals.map(sum));
  const buttons = years.map((y, i) => {
    const stack = make('div', { className: 'stack' });
    const button = make('button', { type: 'button' }, stack, make('span', {}, `’${String(y).slice(2)}`));
    button.setAttribute('aria-label', `${y}: ${money(sum(stateTotals[i]))}`);
    button.addEventListener('click', () => { year = i; draw(); });
    button.addEventListener('pointermove', e => showTip(e, [String(y),
      ...groups.map((g, s) => `${g}: ${money(stateTotals[i][s])}`)]));
    button.addEventListener('pointerleave', hideTip);
    $('bars').append(button);
    return button;
  });

  function drawBars() {
    const shown = cause < 0 ? groups.map((_, g) => g) : [cause];
    const most = cause < 0 ? tallest : Math.max(...stateTotals.map(t => t[cause]));
    const peak = stateTotals.map(t => sum(shown.map(g => t[g]))).indexOf(Math.max(...stateTotals.map(t => sum(shown.map(g => t[g])))));
    buttons.forEach((button, i) => {
      const stack = button.firstChild;
      stack.replaceChildren();
      if (i === peak || i === year) {
        const total = sum(shown.map(g => stateTotals[i][g]));
        stack.append(make('b', {}, total >= 1e6 ? `$${(total / 1e6).toFixed(1)}B` : `$${Math.round(total / 1000)}M`));
      }
      [...shown].reverse().forEach(g => {
        const height = Math.max(0, stateTotals[i][g]) / most * 175;
        if (height < 1) return;
        const bar = make('i');
        bar.style.height = `${height}px`;
        bar.style.setProperty('--c', `var(--s${g})`);
        stack.append(bar);
      });
      button.setAttribute('aria-pressed', i === year);
    });
    $('legend').replaceChildren(...shown.map(g => {
      const li = make('li', {}, groups[g]);
      li.style.setProperty('--c', `var(--s${g})`);
      return li;
    }));
  }

  function draw() {
    counties.forEach(name => { paths[name].style.fill = `var(--m${step(amount(name, year))})`; });
    const ranked = [...counties].sort((a, b) => amount(b, year) - amount(a, year));
    $('leaders').replaceChildren(...ranked.slice(0, 5).map(n =>
      make('li', {}, make('span', {}, n), make('span', {}, money(amount(n, year))))));
    const total = sum(stateTotals[year]);
    const [name, cost] = top[year];
    $('sentence').textContent = cause < 0
      ? `In crop year ${years[year]}, insurance paid ${money(total)} for losses in Iowa. The costliest cause was ${name.toLowerCase()}, at ${money(cost)}${years[year] === 2020 ? ', most of it in August, the month of the derecho' : ''}.`
      : `In crop year ${years[year]}, ${money(stateTotals[year][cause])} of Iowa's ${money(total)} was for the group “${groups[cause]}”.`;
    drawBars();
  }

  $('table').append(table(['Crop year', ...groups, 'Total'],
    years.map((y, i) => [String(y), ...stateTotals[i].map(money), money(sum(stateTotals[i]))])));

  const cell = v => typeof v === 'number' ? v.toLocaleString('en-US', { maximumFractionDigits: 0 }) : v;
  examples.forEach(({ ask, says, sql, table: found }) => {
    const box = make('article', { className: 'example' }, make('h3', {}, ask));
    if (!sql) box.append(make('p', { className: 'no' }, 'It declined to answer.'));
    box.append(make('p', {}, says));
    if (found) box.append(make('div', { className: 'wide' }, table(found.columns.map(c => c.replaceAll('_', ' ')), found.rows.map(r => r.map(cell)))));
    if (sql) box.append(make('details', {}, make('summary', {}, 'See the query it wrote'), make('pre', {}, sql)));
    $('examples').append(box);
  });

  const find = (set, model, rules) => scores.find(s => s.set === set && s.model === model && s.rules === rules);
  const both = s => [s.answered_correctly, s.declined_correctly].map(t => t.split('/').map(Number)).reduce((a, b) => [a[0] + b[0], a[1] + b[1]]);
  const percent = s => { const [a, b] = both(s); return a === b ? '100%' : `${(a / b * 100).toFixed(1)}%`; };
  const models = { haiku: 'Small model (Haiku)', opus: 'Large model (Opus)' };
  const sets = { holdout: 'questions by an agent that hadn’t seen the rules', main: 'questions by the author of the rules' };
  $('scores').append(...table(['', 'Column names only', 'With the written rules'],
    Object.entries(sets).flatMap(([set, about]) => Object.entries(models).map(([model, label]) =>
      [`${label}, ${about}`, percent(find(set, model, false)), percent(find(set, model, true))]))).childNodes);
  $('scores').querySelectorAll('td:last-child').forEach(td => td.classList.add('best'));
  $('scores').querySelectorAll('td:first-child').forEach(td => { td.style.whiteSpace = 'normal'; });
  $('result').textContent = `A short written catalog tells the assistant what each column means and what the data can't show. On the independent questions, the small model went from ${percent(find('holdout', 'haiku', false))} to ${percent(find('holdout', 'haiku', true))} with the rules.`;

  const n = x => x.toLocaleString('en-US');
  const steps = [
    ['Keep the original', `${n(build.rows.bronze)} Iowa rows from USDA's yearly files are stored exactly as they arrived.`],
    ['Clean it once', `USDA spells one cause nine ways and splits one county in two. Names and types are fixed here, and dates that can't be right are left blank and counted.`],
    ['Check before replacing', `${build.checks.length} checks run on every build. Dollars must match at each step, all 99 counties must appear, and the largest wind loss must be August 2020. If one fails, the old tables stay.`],
    ['Limit the assistant', `Its query may only read three finished tables, in a database with no access to files or the internet. Anything else is refused before it runs.`],
  ];
  $('steps').append(...steps.map(([t, d]) => make('div', {}, make('dt', {}, t), make('dd', {}, d))));
  draw();
}
