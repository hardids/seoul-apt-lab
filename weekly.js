// All text and data remain in the static document. Enhance navigation only.
(() => {
  'use strict';
  const rows = document.getElementById('districtRows');
  const districts = [...rows.querySelectorAll('details')];
  const select = document.getElementById('sort');
  const readout = document.getElementById('readout');
  const instruction = readout.textContent;

  const reveal = hash => {
    const match = districts.find(d => '#' + d.id === hash);
    if (!match) return;
    match.open = true;
    match.querySelector('summary').focus({preventScroll:true});
    match.scrollIntoView({block:'start'});
  };
  window.addEventListener('hashchange', () => reveal(location.hash));
  if (location.hash) reveal(location.hash);

  document.querySelectorAll('.seoul a').forEach(link => {
    const show = () => {readout.textContent = link.dataset.place + '  ·  자세히 보기 ↓';};
    const reset = () => {readout.textContent = instruction;};
    link.addEventListener('pointerenter', show);
    link.addEventListener('focus', show);
    link.addEventListener('pointerleave', reset);
    link.addEventListener('blur', reset);
    link.addEventListener('click', () => {
      // A repeated selection of the same district does not fire hashchange.
      if (location.hash === link.getAttribute('href')) reveal(location.hash);
    });
  });
  select.parentElement.hidden = false;
  const sort = () => {
    const dir = {name:0, high:-1, low:1}[select.value];
    const list = [...districts].sort((a, b) => dir * (Number(a.dataset.rate) - Number(b.dataset.rate)));
    rows.append(...list);
  };
  select.addEventListener('change', sort);
  sort();
})();
