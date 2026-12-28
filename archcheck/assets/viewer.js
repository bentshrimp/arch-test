(() => {
  const { models } = JSON.parse(document.getElementById('data').textContent);
  const $ = id => document.getElementById(id);
  const make = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const STATUS = { modified: '수정', affected: '영향받음', added: '추가', removed: '삭제' };
  const TINT = { modified: 0xe08a1a, affected: 0xf0d3ab, added: 0x2a9d6a, removed: 0xd9595e };
  let model, mode = 'both', picked = null;

  // 3D
  let renderer, scene, camera, controls, parts = [], room;
  const host = $('model');
  const decode = (text, Type) => new Type(Uint8Array.from(atob(text), c => c.charCodeAt(0)).buffer);

  function start3d() {
    renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(devicePixelRatio);
    renderer.setClearColor(0xe6ebee);
    host.append(renderer.domElement);
    scene = new THREE.Scene();
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(-4, -8, 12);
    scene.add(new THREE.HemisphereLight(0xffffff, 0xaab4bb, 2), sun);
    camera = new THREE.PerspectiveCamera(38, 1, 0.1, 2000);
    camera.up.set(0, 0, 1);
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.addEventListener('change', render);
    const fit = () => {
      const { clientWidth: w, clientHeight: h } = host;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      render();
    };
    fit();
    new ResizeObserver(fit).observe(host);
    let down;
    renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
    renderer.domElement.addEventListener('click', e => {
      if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
      const box = renderer.domElement.getBoundingClientRect();
      const at = new THREE.Vector2((e.clientX - box.left) / box.width * 2 - 1, 1 - (e.clientY - box.top) / box.height * 2);
      const ray = new THREE.Raycaster();
      ray.setFromCamera(at, camera);
      const hit = ray.intersectObjects(parts.filter(p => p.group.visible && !p.ghost).map(p => p.mesh))[0];
      pick(hit ? hit.object.userData.guid : null, false);
    });
  }
  const render = () => renderer && renderer.render(scene, camera);

  function addPart(object, side, data) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(decode(data.v, Float32Array), 3));
    geometry.setIndex(new THREE.BufferAttribute(decode(data.f, Uint32Array), 1));
    const flat = geometry.toNonIndexed();
    flat.computeVertexNormals();
    let from = 0;
    const materials = data.c.map(([r, g, b, faces], i) => {
      flat.addGroup(from, faces * 3, i);
      from += faces * 3;
      const color = new THREE.Color().setRGB(r, g, b, 'srgb');
      return Object.assign(new THREE.MeshLambertMaterial({ color, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: side === 'before' ? 6 : 1, polygonOffsetUnits: 1 }), { userData: { color: color.clone() } });
    });
    const mesh = new THREE.Mesh(flat, materials);
    mesh.userData.guid = object.guid;
    const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 20), new THREE.LineBasicMaterial({ color: 0x53636f }));
    const group = new THREE.Group();
    group.add(mesh, edges);
    scene.add(group);
    parts.push({ object, side, group, mesh, edges, materials });
  }

  function load3d() {
    for (const p of parts) {
      scene.remove(p.group);
      p.mesh.geometry.dispose(); p.edges.geometry.dispose(); p.edges.material.dispose();
      p.materials.forEach(m => m.dispose());
    }
    parts = [];
    for (const object of model.objects)
      for (const side of ['both', 'before', 'after']) if (object[side]) addPart(object, side, object[side]);
    const box = new THREE.Box3();
    parts.forEach(p => box.expandByObject(p.group));
    room = box.isEmpty() ? null : box;
    $('roof').hidden = !model.objects.some(o => o.roof);
    $('roof').firstChild.checked = model.objects.some(o => o.roof && o.status);
    look(room);
  }

  function look(box, direction = new THREE.Vector3(-0.55, -1, 0.95)) {
    if (!box) return;
    const center = box.getCenter(new THREE.Vector3());
    const radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 0.8);
    const angle = camera.fov * Math.PI / 360;
    const distance = radius / Math.sin(Math.min(angle, Math.atan(Math.tan(angle) * camera.aspect)));
    controls.target.copy(center);
    camera.position.copy(center).addScaledVector(direction.normalize(), distance);
    controls.update();
    render();
  }

  function paint3d() {
    const roof = $('roof').firstChild.checked;
    for (const p of parts) {
      const { status, roof: isRoof } = p.object;
      // 겹쳐 보기에서 이전 형상은 반투명 빨강으로 남긴다. 개구부만 달라진 벽은 새 형상만 보인다.
      p.ghost = mode === 'both' && p.side === 'before' && status !== 'removed';
      p.group.visible = (roof || !isRoof) &&
        (p.side === 'both' || mode === p.side || (mode === 'both' && (p.side === 'after' || status !== 'affected')));
      const chosen = p.object.guid === picked;
      p.materials.forEach(m => {
        m.color.copy(m.userData.color);
        if (status) m.color.set(p.ghost ? TINT.removed : TINT[status]);
        m.emissive.set(chosen && !p.ghost ? 0x0d3b5e : 0);
        m.transparent = p.ghost || (mode === 'both' && status === 'removed');
        m.opacity = p.ghost ? 0.18 : m.transparent ? 0.3 : 1;
        m.depthWrite = !m.transparent;
      });
      p.edges.material.color.set(chosen ? 0x1668a8 : p.ghost ? TINT.removed : 0x53636f);
    }
    render();
  }

  // 평면도
  let frame = null; // 확대한 범위 [x, y, 폭, 높이]. null이면 전체
  const sheets = () => [...document.querySelectorAll('#plan svg')];
  const whole = () => sheets()[0].dataset.whole.split(' ').map(Number);
  function applyFrame() {
    for (const svg of sheets()) {
      svg.dataset.whole ||= svg.getAttribute('viewBox');
      svg.setAttribute('viewBox', frame ? frame.join(' ') : svg.dataset.whole);
    }
  }
  function zoomPlan(guid) {
    const target = document.querySelector(`#plan svg:not(.ghost) [data-guid="${CSS.escape(guid)}"]`);
    if (!target) return;
    const box = target.getBBox(), size = Math.max(box.width, box.height, 150) * 4;
    frame = [box.x + box.width / 2 - size / 2, box.y + box.height / 2 - size / 2, size, size];
    const [, , w, h] = whole();
    if (size > Math.max(w, h)) frame = null;
    applyFrame();
  }
  let dragged = false;
  function startPlan() {
    const box = $('plan');
    const unit = () => { const m = sheets()[0].getScreenCTM(); return 1 / m.a; };
    box.addEventListener('wheel', e => {
      if (!sheets().length) return;
      e.preventDefault();
      const [x, y, w, h] = frame || whole();
      const at = new DOMPoint(e.clientX, e.clientY).matrixTransform(sheets()[0].getScreenCTM().inverse());
      const k = Math.exp(Math.max(-60, Math.min(60, e.deltaY)) * 0.004);
      frame = w * k > whole()[2] * 1.05 ? null : [at.x - (at.x - x) * k, at.y - (at.y - y) * k, w * k, h * k];
      applyFrame();
    }, { passive: false });
    let last = null;
    box.addEventListener('pointerdown', e => { last = [e.clientX, e.clientY]; dragged = false; });
    window.addEventListener('pointerup', () => { last = null; });
    window.addEventListener('pointercancel', () => { last = null; });
    window.addEventListener('pointermove', e => {
      if (!last || !frame || !sheets().length) return;
      const dx = e.clientX - last[0], dy = e.clientY - last[1];
      if (!dragged && Math.hypot(dx, dy) < 4) return;
      dragged = true;
      const k = unit();
      frame = [frame[0] - dx * k, frame[1] - dy * k, frame[2], frame[3]];
      last = [e.clientX, e.clientY];
      applyFrame();
    });
  }
  function paintPlan() {
    const plan = model.plans[$('storeys').selectedIndex];
    const box = $('plan');
    box.replaceChildren();
    if (!plan) return box.append(make('p', { className: 'message', textContent: '그릴 수 있는 층이 없습니다.' }));
    const main = mode === 'before' ? plan.before : plan.after || (mode === 'both' && plan.before);
    if (!main) return box.append(make('p', { className: 'message', textContent: `이 층은 ${mode === 'before' ? '변경 전' : '변경 후'} 모델에 없습니다.` }));
    box.innerHTML = main;
    if (mode === 'both' && plan.before && plan.after) {
      const holder = make('div');
      holder.innerHTML = plan.before;
      holder.firstChild.classList.add('ghost');
      holder.firstChild.setAttribute('aria-hidden', 'true');
      box.append(holder.firstChild);
    }
    applyFrame();
    box.querySelectorAll('[data-guid]').forEach(g => {
      g.classList.toggle('picked', g.dataset.guid === picked && !g.closest('.ghost'));
      g.addEventListener('click', () => dragged || pick(g.dataset.guid, false));
    });
  }

  // 목록
  function fields(change) {
    const list = make('dl');
    for (const [name, before, after] of change.fields)
      list.append(make('dt', { textContent: name }), make('dd', {}, ...(before ? [make('s', { textContent: before })] : []), after));
    return list;
  }
  function row(className, guid, ...content) {
    const node = make('button', { type: 'button', className: `row ${className}` }, ...content);
    node.dataset.guid = guid || '';
    node.addEventListener('click', () => pick(guid === picked ? null : guid, true));
    return node;
  }
  function paintList() {
    const issues = $('issues'), changes = $('changes');
    issues.replaceChildren(make('h2', { textContent: '검사 결과' }));
    if (model.note) issues.append(make('p', { className: 'empty', textContent: model.note }));
    if (!model.issues.length) issues.append(make('p', { className: 'empty', textContent: model.objects.length ? '문제를 찾지 못했습니다.' : model.summary }));
    for (const issue of model.issues) {
      const target = issue.guids.find(g => model.objects.some(o => o.guid === g));
      const tag = { new: '', existing: '이미 있던 문제', resolved: '해결됨' }[issue.state];
      issues.append(row(issue.state === 'resolved' ? 'done' : issue.severity, target, issue.message, ...(tag ? [make('small', { textContent: tag })] : [])));
    }
    changes.replaceChildren(make('h2', { textContent: '바뀐 객체' }));
    if (!model.changes.length) changes.append(make('p', { className: 'empty', textContent: '바뀐 객체가 없습니다.' }));
    for (const change of model.changes)
      changes.append(row(change.status, change.guid, make('b', { textContent: change.name }),
        make('small', { textContent: `${change.kind}, ${STATUS[change.status]}` }), fields(change)));
  }

  function pick(guid, focus) {
    picked = guid || null;
    document.querySelectorAll('.row').forEach(r => r.setAttribute('aria-pressed', !!picked && r.dataset.guid === picked));
    const storey = model.changes.find(c => c.guid === picked)?.storey;
    const index = model.plans.findIndex(p => p.guid === storey);
    if (focus && index >= 0) $('storeys').selectedIndex = index;
    if (focus && picked && renderer) {
      const box = new THREE.Box3();
      parts.filter(p => p.object.guid === picked).forEach(p => box.expandByObject(p.group));
      if (!box.isEmpty()) look(box.expandByScalar(1.2), camera.position.clone().sub(controls.target));
    }
    paint();
    if (focus && picked) zoomPlan(picked);
  }
  function paint() {
    document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode));
    if (renderer) paint3d();
    paintPlan();
  }
  function open(index) {
    model = models[index];
    picked = frame = null;
    $('path').textContent = model.path;
    $('summary').textContent = model.summary;
    $('storeys').replaceChildren(...model.plans.map(p => make('option', { textContent: p.name })));
    const changed = model.plans.findIndex(p => model.changes.some(c => c.storey === p.guid));
    if (changed > 0) $('storeys').selectedIndex = changed;
    $('storeys').hidden = !model.plans.length;
    paintList();
    if (renderer) load3d();
    paint();
  }

  try { start3d(); } catch (error) {
    host.append(make('p', { className: 'message', textContent: '이 브라우저에서는 3D를 표시할 수 없습니다. 평면도와 목록은 그대로 볼 수 있습니다.' }));
    renderer = null;
  }
  document.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => { mode = b.dataset.mode; paint(); }));
  startPlan();
  $('storeys').addEventListener('change', () => { frame = null; paintPlan(); });
  $('roof').addEventListener('change', paint);
  $('home').addEventListener('click', () => { frame = null; applyFrame(); if (renderer) look(room); });
  $('models').replaceChildren(...models.map(m => make('option', { textContent: m.path })));
  $('models').hidden = models.length < 2;
  $('path').hidden = models.length > 1;
  $('models').addEventListener('change', e => open(e.target.selectedIndex));
  open(0);
})();
