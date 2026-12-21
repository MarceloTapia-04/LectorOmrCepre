let evaluations = [];
let records = [];
const adminPicker = $('#eval-select');
const teacherPicker = $('#teacher-eval');

function sendJSON(url, data, method = 'POST') {
  return request(url, {method, headers:{'Content-Type':'application/json'}, body: JSON.stringify(data)});
}

function choices(select, items, emptyLabel) {
  const prior = select.value;
  select.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
  if (!items.length && emptyLabel) select.add(new Option(emptyLabel, ''));
  if (prior && [...select.options].some(o => o.value === prior)) select.value = prior;
}

function pickAssessment(select) {
  choices(select, evaluations.map(e => [e.id, e.title + ' · ' + e.exam_date + (e.active ? '' : ' (cerrada)')]), 'Sin evaluaciones');
}

function teacherEvaluation() {
  return evaluations.find(e => e.id === teacherPicker.value);
}

function button(label, task, disabled = false) {
  const el = document.createElement('button');
  el.type = 'button';
  el.textContent = label;
  el.className = 'secondary';
  el.disabled = disabled;
  el.onclick = async () => {
    el.disabled = true;
    try { await task(); } catch (error) { alert(error.message); }
    finally { el.disabled = false; }
  };
  return el;
}

async function teacherHome() {
  try {
    const [catalog, types, batches] = await Promise.all([
      request('/api/evaluations'), request('/api/exam-types'), request('/api/batches')
    ]);
    evaluations = catalog;
    exams = types;
    pickAssessment(teacherPicker);
    teacherPicker.onchange = () => {
      const e = teacherEvaluation();
      const allowed = new Set(e?.assignments.map(a => a.kind));
      choices(teacherType, exams.filter(t => allowed.has(t.code)).map(t => [t.code,t.code + ' · ' + t.name]),'Sin tipos asignados');
      teacherType.disabled = !e?.active;
      updateStartKeyBanner();
      const previous = batches.filter(b => b.evaluation === e?.id);
      const list = $('#previous-batches');
      list.replaceChildren();
      if (previous.length) {
        const h = document.createElement('h3');
        h.textContent = 'Mis lotes guardados';
        list.append(h);
      }
      for (const b of previous) {
        const time = new Date(b.created + 'Z').toLocaleString('es-PE');
        list.append(button(b.kind + ' · v' + b.version + ' · ' + time + ' · ' + b.approved + '/' + b.total + ' aprobadas', async () => {
          const batch = await request('/api/batches/' + b.id);
          await activateBatch(batch);
          $('#start').hidden = true;
          $('#workspace').hidden = false;
          await openSheet((batch.sheets.find(s => s.status !== 'approved') || batch.sheets[0]).id);
        }));
      }
    };
    teacherPicker.onchange();
  } catch (err) { message('#upload-status', err.message); }
}

async function activateBatch(batch) {
  state.batch = batch;
  state.answerKey = batch.key;
  state.students = [];
  if (!await loadStudents()) message("#viewer-status", "No se pudo cargar la asignación. Vuelva a abrir el lote.");
  message('#active-type', batch.title + ' · ' + batch.exam_type + ' · clave v' + batch.version);
  $('#btn-upload-more').disabled = !batch.active;
}

$('#back-batches').onclick = () => location.reload();
$('#sheet-history').onclick = () => showHistory(state.current.id).catch(err => alert(err.message));

async function showHistory(id) {
  const rows = await request('/api/history/' + id);
  renderTable('#history-list', ['Fecha','Responsable','Acción','Estudiante','Nota','Motivo y cambios'], rows.map(r => [
    new Date(r.logged + 'Z').toLocaleString('es-PE'), r.actor_name, r.operation + " · v" + r.version, r.student, r.score,
    [r.reason,...r.changes.map(([n,a,b]) => n + ': ' + (a || 'blanco') + ' → ' + (b || 'blanco'))].filter(Boolean).join(' · ')
  ]));
  $('#history-dialog').showModal();
}

async function refreshEvaluations(selected) {
  evaluations = await request('/api/evaluations');
  pickAssessment(adminPicker);
  if (selected) adminPicker.value = selected;
  $('#eval-form').hidden = !!evaluations.length;
  await showEvaluation();
}

const evaluationUrl = () => '/api/admin/evaluations/' + adminPicker.value;
const teacherName = id => dashboard.teachers.find(t => t.id === id)?.name || 'Docente ' + id;
const kindOptions = () => exams.map(t => [t.code, t.code + ' · ' + t.name]);
const assignmentForm = $('#assign-form');
const assignmentSelection = new Set();
let assignmentEvaluation = '';
let assigning = false;

function updateAssignmentSelection() {
  const all = $('#assign-all');
  const visible = [...document.querySelectorAll('#assign-candidates input[data-student]')];
  const checked = visible.filter(input => input.checked).length;
  if (all) {
    all.checked = visible.length > 0 && checked === visible.length;
    all.indeterminate = checked > 0 && checked < visible.length;
    all.disabled = !visible.length;
  }
  const count = assignmentSelection.size;
  const offscreen = count - checked;
  const summary = count === 1 ? '1 estudiante seleccionado' : count + ' estudiantes seleccionados';
  message('#assign-selection', count > 2000 ? summary + ' · máximo 2 000 por asignación'
    : summary + (offscreen ? ' · ' + offscreen + ' fuera del filtro' : ''));
  $('#assign-clear').hidden = !count;
  $('#assign-submit').disabled = assigning || !count || count > 2000 || !$('#assign-teacher').value;
}

function renderAssignmentCandidates() {
  const evaluation = evaluations.find(row => row.id === adminPicker.value);
  if (!evaluation?.active) return;
  const assigned = new Set(evaluation.assignments.map(a => a.student));
  const pending = state.students.filter(s => !assigned.has(s.id));
  const eligible = new Set(pending.filter(s => s.kind).map(s => s.id));
  for (const id of assignmentSelection) {
    if (!eligible.has(id)) assignmentSelection.delete(id);
  }
  choices($('#assign-area'), [['', 'Todas las áreas'], ...exams.map(t => [t.code,t.name])]);
  const area = $('#assign-area').value;
  const inArea = pending.filter(s => !area || s.kind === area);
  const careers = [...new Set(inArea.map(s => s.career).filter(Boolean))].sort((a,b) => a.localeCompare(b, 'es'));
  const careerOptions = [['', 'Todas las carreras'], ...careers.map(c => [c,c])];
  if (inArea.some(s => !s.career)) careerOptions.push(['pending', 'Carrera pendiente']);
  choices($('#assign-career'), careerOptions);
  const career = $('#assign-career').value;
  const query = normalizeSearch($('#assign-search').value);
  const students = inArea.filter(s =>
    (!career || (s.career || 'pending') === career) && normalizeSearch(s.name + ' ' + s.dni).includes(query));
  const checkbox = label => {
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.setAttribute('aria-label', label);
    return input;
  };
  const selectAll = checkbox('Seleccionar estudiantes visibles con carrera');
  selectAll.id = 'assign-all';
  selectAll.onchange = () => {
    for (const input of document.querySelectorAll('#assign-candidates input[data-student]')) {
      const id = Number(input.dataset.student);
      input.checked = selectAll.checked;
      if (input.checked) assignmentSelection.add(id);
      else assignmentSelection.delete(id);
    }
    updateAssignmentSelection();
  };
  renderTable('#assign-candidates', [selectAll,'Estudiante','Carrera profesional','Área de examen'], students.map(s => {
    const identity = document.createElement('span');
    const dni = document.createElement('small');
    dni.className = 'student-dni';
    dni.textContent = s.dni ? 'DNI ' + s.dni : 'DNI pendiente';
    identity.append(s.name, dni);
    if (!s.kind) {
      const recordCareer = careerButton(s, () => {
        renderAssignmentCandidates();
        const updated = state.students.find(student => student.id === s.id);
        if (updated && adminPicker.value === evaluation.id) {
          message('#assign-status', updated.name + ' · ' + updated.exam_type);
        }
      });
      return ['', identity, recordCareer, 'Pendiente'];
    }
    const pick = checkbox('Seleccionar a ' + s.name);
    pick.dataset.student = s.id;
    pick.checked = assignmentSelection.has(s.id);
    pick.onchange = () => {
      if (pick.checked) assignmentSelection.add(s.id);
      else assignmentSelection.delete(s.id);
      updateAssignmentSelection();
    };
    return [pick, identity, s.career, s.exam_type];
  }), pending.length ? 'Ningún estudiante coincide con los filtros.' : 'No hay estudiantes activos por asignar.');
  const missing = pending.length - eligible.size;
  $('#assign-pending').hidden = !missing;
  message('#assign-pending', missing === 1
    ? 'Un estudiante tiene la carrera pendiente. Regístrala para conocer su área y poder asignarlo.'
    : missing + ' estudiantes tienen la carrera pendiente. Regístrala para conocer su área y poder asignarlos.');
  updateAssignmentSelection();
}

function topicsInput(e,t) {
  const input = document.createElement('input');
  input.id = 'topics-' + t.code;
  input.placeholder = 'Opcional';
  input.setAttribute('aria-label', 'Distribución de preguntas para ' + t.code);
  input.value = Object.entries(e.topics[t.code] || {}).map(([name,n]) => name + ':' + n).join('; ');
  input.disabled = !e.active;
  return input;
}

async function showEvaluation() {
  const e = evaluations.find(row => row.id === adminPicker.value);
  $('#eval-close').disabled = !e;
  $('#assignment-panel').hidden = $('#eval-config').hidden = $('#eval-results').hidden = !e;
  message('#eval-status', e ? '' : 'Cree la primera evaluación para asignar estudiantes y publicar claves.');
  if (!e) return;
  $('#eval-close').textContent = e.active ? 'Cerrar evaluación' : 'Reactivar evaluación';
  const staff = dashboard.teachers.filter(t => t.active).map(t => [t.id,t.name + ' · ' + t.dni]);
  choices($('#assign-teacher'), staff, 'Registre un docente activo');
  choices($('#filter-owner'), [['','Todos'], ...dashboard.teachers.map(t => [t.id,t.name])]);
  choices($('#filter-kind'), [['','Todos'], ...kindOptions()]);
  const students = new Map(state.students.map(s => [s.id,s.label]));
  if (assignmentEvaluation !== e.id) {
    assignmentEvaluation = e.id;
    assignmentSelection.clear();
    for (const id of ['#assign-search','#assign-area','#assign-career']) $(id).value = '';
    message('#assign-status', '');
  }
  assignmentForm.hidden = !e.active;
  renderAssignmentCandidates();
  renderTable('#publications',['Tipo','Versión publicada','Temas y preguntas','Clave del catálogo'], exams.map(t => [
    t.code + ' · ' + t.name, e.keys[t.code] ? 'v' + e.keys[t.code] : 'Pendiente',
    topicsInput(e,t),
    button(t.count ? 'Publicar clave (' + t.count + ')' : 'Sin respuestas', async () => {
      if (!confirm('¿Publicar la clave de ' + t.name + ' en ' + e.title + '?')) return;
      const last = Math.max(...Object.keys(t.key));
      const answers = Array.from({length:last},(_,i) => t.key[i+1] || '-').join('');
      const topics = Object.create(null);
      const raw = $('#topics-' + t.code).value.trim();
      for (const part of raw ? raw.split(';') : []) {
        const match = part.trim().match(/^([^:]+):\s*([1-9][0-9]*)$/);
        if (!match || match[1].trim() in topics) throw new Error('Use temas únicos. Ejemplo: Matemática:80; Letras:60');
        topics[match[1].trim()] = Number(match[2]);
      }
      const data = await sendJSON('/api/admin/evaluations/' + e.id + '/keys',{kind:t.code,answers,topics});
      await refreshEvaluations(e.id);
      message('#eval-status', t.code + ' · Versión vigente ' + data.version);
    }, !e.active || !t.count)
  ]));
  message('#assignment-heading', 'Estudiantes asignados (' + e.assignments.length + ')');
  renderTable('#assignment-table',['Estudiante','Docente','Carrera profesional','Área de examen','Acción'],e.assignments.map(a => [
    students.get(a.student) || 'Inactivo #' + a.student, teacherName(a.teacher),a.career,
    exams.find(t => t.code === a.kind)?.name || a.kind,
    button('Quitar', async () => {
      if (!confirm('¿Quitar esta asignación?')) return;
      await request('/api/admin/evaluations/' + e.id + '/assignments/' + a.student,{method:'DELETE'});
      await refreshEvaluations(e.id);
    }, !e.active)
  ]), 'Aún no hay estudiantes asignados a este simulacro.');
  records = [];
  showRecords();
  const result = await request(evaluationUrl() + '/sheets');
  if (adminPicker.value === e.id) { records = result; showRecords(); }
}

function filters() {
  return {teacher:$('#filter-owner').value, kind:$('#filter-kind').value, approved:$('#filter-state').value};
}

function showRecords() {
  const e = evaluations.find(row => row.id === adminPicker.value);
  const entries = Object.entries(filters());
  const rows = records.filter(row => entries.every(([k,v]) => !v || String(row[k]) === v));
  const approved = rows.filter(r => r.approved).length;
  message('#eval-total',approved + ' aprobadas de ' + rows.length + ' hojas');
  $('#result-export').disabled = !approved;
  renderTable('#review-table',['Estudiante','Docente','Tipo','Estado','Nota','Registro',''], rows.map(r => [
    r.student_name || 'Sin vincular',teacherName(r.teacher),r.kind + ' v' + r.version,
    r.approved ? 'Aprobada' : 'En revisión',r.approved ? Number(r.score).toFixed(2) : '',
    button('Historial', () => showHistory(r.id)),
    r.approved && e.active ? button('Reabrir',async () => {
      const reason = prompt('Motivo de la reapertura de ' + r.student_name);
      if (!reason?.trim()) return;
      const latest = e.keys[r.kind];
      const change = latest > r.version && confirm('¿Recalcular con la clave v' + latest + '? La hoja pasará a un lote separado. Cancelar conserva la clave v' + r.version + '.');
      await sendJSON('/api/admin/sheets/' + r.id + '/reopen',{reason,revision:r.revision,target_version: change ? latest : r.version});
      await refreshDashboard();
    }) : ''
  ]));
}

$('#result-export').onclick = () => {
  const {teacher,kind} = filters();
  location.href = evaluationUrl() + '/results.xlsx?' + new URLSearchParams({teacher,kind});
};
for (const id of ['#filter-owner','#filter-kind','#filter-state']) $(id).onchange = showRecords;
adminPicker.onchange = () => showEvaluation().catch(error => message('#eval-status',error.message));
$('#new-eval').onclick = () => { $('#eval-form').hidden = false; $('#eval-form input').focus(); };
$('#eval-close').onclick = async () => {
  const e = evaluations.find(row => row.id === adminPicker.value);
  if (!e || !confirm($('#eval-close').textContent + ' · ' + e.title + '?')) return;
  try {
    await request(evaluationUrl() + '/status?active=' + !e.active,{method:'PUT'});
    await refreshEvaluations(e.id);
  } catch (err) { alert(err.message); }
};
$('#eval-form').onsubmit = async event => {
  event.preventDefault();
  try {
    const data = Object.fromEntries(new FormData(event.target));
    const created = await sendJSON('/api/admin/evaluations',data);
    event.target.reset();
    await refreshEvaluations(created.id);
  } catch (err) { alert(err.message); }
};
$('#assign-search').oninput = renderAssignmentCandidates;
$('#assign-area').onchange = renderAssignmentCandidates;
$('#assign-career').onchange = renderAssignmentCandidates;
$('#assign-teacher').onchange = updateAssignmentSelection;
$('#assign-clear').onclick = () => {
  assignmentSelection.clear();
  renderAssignmentCandidates();
};
assignmentForm.onsubmit = async event => {
  event.preventDefault();
  if ($('#assign-submit').disabled) return;
  const evaluation = adminPicker.value;
  const students = [...assignmentSelection];
  assigning = true;
  updateAssignmentSelection();
  message('#assign-status', 'Asignando estudiantes…');
  try {
    const {assigned} = await sendJSON(evaluationUrl() + '/assignments', {students, teacher:Number($('#assign-teacher').value)});
    await refreshEvaluations(adminPicker.value);
    if (adminPicker.value === evaluation) {
      message('#assign-status', assigned === 1 ? 'Se asignó 1 estudiante.' : 'Se asignaron ' + assigned + ' estudiantes.');
    }
  } catch (err) {
    message('#assign-status', err.message);
  } finally {
    assigning = false;
    updateAssignmentSelection();
  }
};
