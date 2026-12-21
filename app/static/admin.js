let dashboard = { teachers: [], batches: [] };
const staffForm = $('#teacher-form');
const staffDialog = $('#teacher-dialog');

function showPage(id) {
  document.querySelectorAll('.admin-page').forEach(page => { page.hidden = page.id !== id; });
  for (const button of document.querySelectorAll('#admin nav button')) {
    if (button.dataset.page === id) {
      button.setAttribute('aria-current', 'page');
      message('#admin-title', button.textContent);
    } else {
      button.removeAttribute('aria-current');
    }
  }
}

function renderTable(selector, headers, rows, empty = 'Sin registros para mostrar.') {
  const table = document.createElement('table');
  const heading = table.createTHead().insertRow();
  for (const label of headers) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.append(label);
    heading.append(th);
  }
  const body = table.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      row.insertCell().append(value === '' || value == null ? '—' : value);
    }
  }
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = headers.length;
    cell.textContent = empty;
  }
  $(selector).replaceChildren(table);
}

function renderDirectories() {
  const staffQuery = normalizeSearch($('#staff-search').value);
  const studentQuery = normalizeSearch($('#roster-search').value);
  const staff = dashboard.teachers.filter(t => normalizeSearch(t.name + ' ' + t.dni).includes(staffQuery));
  const students = state.students.filter(s => normalizeSearch([s.dni, s.name, s.exam_type, s.career].join(' ')).includes(studentQuery));
  renderTable('#teacher-table', ['Docente', 'DNI', 'Estado', 'Cuenta'], staff.map(t => {
    const status = document.createElement('span');
    status.textContent = t.active ? 'Activo' : 'Inactivo';
    status.className = t.active ? 'enabled' : 'disabled';
    const edit = document.createElement('button');
    edit.className = 'secondary';
    edit.textContent = 'Editar';
    edit.onclick = () => editTeacher(t);
    return [t.name, t.dni, status, edit];
  }));
  renderTable('#roster-table', ['Nombre', 'Código (DNI)', 'Tipo de examen', 'Carrera', 'Acción'], students.map(s =>
    [s.name, s.dni, s.exam_type || 'Pendiente', s.career, careerButton(s)]));
}

const careerDialog = $('#career-dialog');
const careerForm = $('#career-form');
$('#cancel-career').onclick = () => careerDialog.close();

function careerButton(student, onSaved) {
  return button(student.career ? 'Editar carrera' : 'Registrar carrera', async () => {
    const catalog = await request('/api/admin/careers');
    const select = careerForm.elements.career;
    select.replaceChildren(new Option('Seleccione una carrera', ''), ...catalog.map(c => new Option(c.name, c.name)));
    select.value = student.career || '';
    message('#career-student', student.name + (student.dni ? ' · DNI ' + student.dni : ''));
    message('#career-error', '');
    const showArea = () => {
      const area = catalog.find(c => c.name === select.value)?.exam_type;
      message('#career-area', area ? 'Tipo de examen · ' + area : 'El tipo de examen se completa al elegir la carrera.');
    };
    select.onchange = showArea;
    showArea();
    careerForm.onsubmit = async event => {
      event.preventDefault();
      const submit = careerForm.querySelector('[type="submit"]');
      submit.disabled = true;
      message('#career-error', '');
      try {
        await sendJSON('/api/admin/students/' + student.id + '/career', {career: select.value}, 'PATCH');
        careerDialog.close();
        if (await loadStudents()) {
          renderDirectories();
          onSaved?.();
        }
      } catch (error) {
        message('#career-error', error.message);
      } finally {
        submit.disabled = false;
      }
    };
    careerDialog.showModal();
    select.focus();
  });
}

function totals(batches) {
  const sum = key => batches.reduce((total, batch) => total + batch[key], 0);
  const approved = sum('approved');
  return [sum('total'), approved, sum('total') - approved, approved ? (sum('points') / approved).toFixed(2) : '—'];
}

function renderDashboard() {
  const { teachers, batches } = dashboard;
  const [total, approved, pending] = totals(batches);
  const metrics = [
    ['teachers', 'Docentes activos', teachers.filter(t => t.active).length],
    ['students', 'Estudiantes', state.students.length],
    ['exams', 'Claves configuradas', exams.filter(e => e.count > 0).length + ' / ' + exams.length],
    ['reports', 'Lotes actuales', batches.length]
  ];
  $('#metrics').replaceChildren(...metrics.map(([page, label, value]) => {
    const button = document.createElement('button');
    const count = document.createElement('strong');
    count.textContent = value;
    button.append(count, label);
    button.dataset.page = page;
    return button;
  }));
  for (const container of ['#key-bars', '#exam-list']) {
    $(container).replaceChildren(...exams.map(exam => {
      const button = document.createElement('button');
      const count = exam.configured ? exam.count : Object.keys(exam.drafts?.[0]?.key || {}).length;
      const label = exam.count ? 'Guardada' : count ? 'Borrador' : 'Pendiente';
      button.className = 'exam-row';
      button.innerHTML = `<span><b>${exam.code} · ${escapeHtml(exam.name)}</b>
        <small>${label} · ${count}/140</small></span><progress max="140" value="${count}"></progress>`;
      button.onclick = () => {
        showPage('exams');
        adminType.value = exam.code;
        showAdminType();
      };
      return button;
    }));
  }
  const percent = total ? 100 * approved / total : 0;
  $('#review-chart').innerHTML = `
    <div class="review-ring" style="background:conic-gradient(var(--green) ${percent}%, ${total ? '#a4b9cf' : '#e7eef6'} 0)">
      <div><strong>${total}</strong> hojas</div>
    </div>
    <div class="review-legend"><span>${approved} aprobadas</span><span>${pending} por revisar</span></div>`;
  const columns = ['Hojas', 'Aprobadas', 'Por revisar', 'Nota media'];
  renderTable('#activity-table', ['Docente', ...columns], teachers.map(t =>
    [t.name, ...totals(batches.filter(b => b.teacher === t.id))]));
  renderTable('#report-table', ['Tipo', ...columns], exams.map(e =>
    [e.code + ' · ' + e.name, ...totals(batches.filter(b => b.type === e.code))]));
  renderDirectories();
}

async function refreshDashboard() {
  $('#refresh-admin').disabled = true;
  message('#admin-notice', '');
  try {
    const [summary, rosterLoaded] = await Promise.all([
      request('/api/admin/summary'), loadStudents(), loadAdminExamTypes()
    ]);
    dashboard = summary;
    if (!rosterLoaded || !exams.length) throw new Error('No se pudieron cargar todos los datos.');
    renderDashboard();
    await refreshEvaluations();
  } catch (error) {
    message('#admin-notice', error.message);
  } finally {
    $('#refresh-admin').disabled = false;
  }
}

function editTeacher(teacher) {
  staffForm.reset();
  staffForm.dataset.id = teacher?.id || '';
  const inputs = staffForm.elements;
  inputs.name.value = teacher?.name || '';
  inputs.dni.value = teacher?.dni || '';
  inputs.active.checked = teacher ? Boolean(teacher.active) : true;
  inputs.password.required = !teacher;
  inputs.password.placeholder = teacher ? 'Dejar en blanco para conservarla' : 'Mínimo 6 caracteres';
  message('#teacher-heading', teacher ? 'Editar docente' : 'Nuevo docente');
  message('#teacher-error', '');
  staffDialog.showModal();
}

staffForm.onsubmit = async event => {
  event.preventDefault();
  const id = staffForm.dataset.id;
  const data = Object.fromEntries(new FormData(staffForm));
  data.active = staffForm.elements.active.checked;
  if (!data.password) delete data.password;
  const submit = staffForm.querySelector('[type=submit]');
  submit.disabled = true;
  try {
    await request('/api/admin/teachers' + (id ? '/' + id : ''), {
      method: id ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
    staffDialog.close();
    $('#staff-search').value = '';
    await refreshDashboard();
  } catch (error) {
    message('#teacher-error', error.message);
  } finally {
    submit.disabled = false;
  }
};
staffDialog.onclose = () => staffForm.reset();
$('#admin').addEventListener('click', event => {
  const target = event.target.closest('[data-page]');
  if (target) { showPage(target.dataset.page); if (target.dataset.page === 'evaluations') refreshDashboard(); }
});
$('#new-teacher').onclick = () => editTeacher();
$('#cancel-teacher').onclick = () => staffDialog.close();
$('#staff-search').oninput = renderDirectories;
$('#roster-search').oninput = renderDirectories;
$('#refresh-admin').onclick = refreshDashboard;
