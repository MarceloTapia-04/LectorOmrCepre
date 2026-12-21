const $ = (selector) => document.querySelector(selector);
const state = { 
  batch: null, 
  current: null, 
  image: null, 
  grid: true,
  students: [],
  filteredStudents: [],
  highlightedStudentIndex: -1,
  answerKey: {}
};
const canvas = $('#canvas');
const ctx = canvas.getContext('2d');
const optionLetters = 'ABCDE';

function center(question, option) {
  const block = Math.floor((question - 1) / 35);
  const row = (question - 1) % 35;
  const origins = [[636.6, 208.6], [788.6, 208.6], [946.6, 209.4], [1100.2, 210.2]];
  return { x: origins[block][0] + option * 19.5, y: origins[block][1] + row * 19.2 };
}

function calibratedPoint(question, option) {
  const point = center(question, option);
  if (!state.current?.grid_calibration) return point;
  const block = Math.floor((question - 1) / 35);
  const row = (question - 1) % 35;
  const [topLeft, topRight, bottomLeft, bottomRight] = state.current.grid_calibration.slice(block * 4, block * 4 + 4);
  const horizontal = option / 4;
  const vertical = row / 34;
  const top = { x: topLeft.x + horizontal * (topRight.x - topLeft.x), y: topLeft.y + horizontal * (topRight.y - topLeft.y) };
  const bottom = { x: bottomLeft.x + horizontal * (bottomRight.x - bottomLeft.x), y: bottomLeft.y + horizontal * (bottomRight.y - bottomLeft.y) };
  return { x: top.x + vertical * (bottom.x - top.x), y: top.y + vertical * (bottom.y - top.y) };
}

function message(target, text) { $(target).textContent = text; }
async function request(url, options = {}) {
  const response = await fetch(url, options);
  if (response.status === 401 && url !== '/api/login' && url !== '/api/session') {
    location.reload();
    throw new Error('La sesión ha caducado.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    if (Array.isArray(body.detail)) body.detail = 'Revise los campos indicados: ' +
      body.detail.map(field => field.loc.slice(1).join(' ')).join(', ');
    const error = new Error(body.detail || 'No se pudo completar la operación.');
    error.status = response.status;
    throw error;
  }
  return response.headers.get('content-type')?.includes('application/json') ? response.json() : response;
}

const UPLOAD_CHUNK_SIZE = 30;

async function uploadFilesPipeline(fileList) {
  const files = Array.from(fileList);
  if (!files.length) return;
  const initialCount = state.batch?.sheets.length || 0;
  let completed = 0;
  $('#upload').disabled = true;
  $('#files').disabled = true;
  $('#teacher-eval').disabled = true;
  $('#previous-batches').inert = true;
  teacherType.disabled = true;
  $('#btn-upload-more').disabled = true;
  try {
    while (completed < files.length) {
      const chunk = files.slice(completed, completed + UPLOAD_CHUNK_SIZE);
      const progress = state.batch ? '#workspace-progress' : '#start-progress';
      const percent = Math.round(completed * 100 / files.length);
      $(state.batch ? '#workspace-upload-progress' : '#start-progress').hidden = false;
      $(progress + '-fill').style.width = percent + '%';
      message(progress + '-pct', percent + '%');
      message(progress + '-subtext', 'Procesando archivos ' + (completed + 1) + ' a ' +
        (completed + chunk.length) + ' de ' + files.length);
      const form = new FormData();
      for (const file of chunk) form.append('files', file);
      const first = !state.batch;
      if (first) {
        form.append('exam_type', teacherType.value);
        form.append('evaluation', $('#teacher-eval').value);
      }
      const url = first ? '/api/batches' : '/api/batches/' + state.batch.id + '/sheets';
      const batch = await request(url, { method: 'POST', body: form });
      completed += chunk.length;
      await activateBatch(batch);
      $('#start').hidden = true;
      $('#workspace').hidden = false;
      renderBatch();
      if (first) await openSheet(batch.sheets[0].id);
    }
    const total = state.batch.sheets.length;
    message('#viewer-status', (total - initialCount) + ' hojas cargadas. Total del lote: ' + total + '.');
  } catch (error) {
    if (!state.batch) throw error;
    const count = state.batch.sheets.length;
    const detail = error.message + ' El lote conserva ' + count + (count === 1 ? ' hoja. ' : ' hojas. ') +
      (completed < files.length ? 'Corrija el archivo y vuelva a cargar desde «' + files[completed].name + '».' : '');
    message('#viewer-status', detail);
    alert(detail);
  } finally {
    $('#start-progress').hidden = true;
    $('#workspace-upload-progress').hidden = true;
    $('#btn-upload-more').disabled = false;
    $('#files').disabled = false;
    $('#teacher-eval').disabled = false;
    $('#previous-batches').inert = false;
    teacherType.disabled = false;
    updateStartKeyBanner();
  }
}

$('#files').addEventListener('change', () => {
  const count = $('#files').files.length;
  updateStartKeyBanner();
  message('#upload-status', count ? `${count} archivo(s) seleccionado(s) listos para procesar.` : '');
});

$('#upload').addEventListener('click', async () => {
  try {
    await uploadFilesPipeline($('#files').files);
  } catch (error) {
    message('#upload-status', error.message);
    alert('Error al procesar lote: ' + error.message);
    $('#exam-type').disabled = false;
    updateStartKeyBanner();
    const startProgress = $('#start-progress');
    if (startProgress) startProgress.hidden = true;
  }
});

function renderBatch() {
  const sheets = state.batch.sheets;
  const approved = sheets.filter((sheet) => sheet.status === 'approved').length;
  $('#batch-summary').textContent = `${approved}/${sheets.length} aprobadas`;
  $('#export').disabled = approved === 0;
  const exportDetailedBtn = $('#export-detailed');
  if (exportDetailedBtn) exportDetailedBtn.disabled = approved === 0;
  const resultsExportDetailedBtn = $('#btn-results-export-detailed');
  if (resultsExportDetailedBtn) resultsExportDetailedBtn.disabled = approved === 0;
  $('#sheet-list').replaceChildren(...sheets.map((sheet, index) => {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.className = `sheet ${state.current?.id === sheet.id ? 'active' : ''}`;
    const marked = (sheet.counts.ok || 0) + (sheet.counts.manual || 0);
    const blank = sheet.counts.blank || 0;
    const multiple = (sheet.counts.multiple || 0) + (sheet.counts.uncertain || 0);
    const studentInfo = sheet.student ? `<span class="sheet-student-sub" title="${escapeHtml(sheet.student)}">👤 ${escapeHtml(sheet.student)}</span>` : '';
    const scoreInfo = (sheet.score !== undefined && (sheet.status === 'approved' || sheet.score !== 0))
      ? `<span class="sheet-score-pill" title="Nota del examen: ${sheet.score.toFixed(2)} pts">🎯 Nota: ${sheet.score.toFixed(2)} pts</span>`
      : '';
    button.innerHTML = `
      <span class="sheet-name">${index + 1}. ${escapeHtml(sheet.source_name)}${sheet.page_number ? ` · p. ${sheet.page_number}` : ''}</span>
      ${studentInfo}
      ${scoreInfo}
      <span class="sheet-meta">
        <span>${marked} marcadas · ${blank} vacías · ${multiple} doble</span>
        <span class="tag ${sheet.status}">${sheet.status === 'approved' ? 'aprobada' : 'revisar'}</span>
      </span>
    `;
    button.onclick = () => openSheet(sheet.id);
    item.append(button); return item;
  }));
  renderResultsTable();
}

function escapeHtml(value) { const div = document.createElement('div'); div.textContent = value; return div.innerHTML; }

function updateExamStats() {
  if (!state.current?.answers) return;
  let marked = 0, blank = 0, multiple = 0;
  let correct = 0, incorrect = 0, calculatedScore = 0;
  const key = state.answerKey || {};
  const hasKey = Object.keys(key).length > 0;

  for (const a of state.current.answers) {
    const q = a.question;
    const ansVal = (a.answer || '').trim().toUpperCase();
    const correctAns = (key[q] || '').trim().toUpperCase();

    if (a.state === 'multiple') multiple++;
    else if (a.state === 'blank') blank++;
    else marked++;

    if (hasKey && correctAns) {
      if (!ansVal || a.state === 'blank') {
        // En blanco: 0 puntos
      } else if ((a.state === 'ok' || a.state === 'manual') && ansVal === correctAns) {
        correct++;
        calculatedScore += 1.0;
      } else {
        incorrect++;
        calculatedScore -= 0.01;
      }
    }
  }

  const finalScore = state.current.score !== undefined ? state.current.score : calculatedScore;
  const finalCorrect = state.current.correct_count !== undefined ? state.current.correct_count : correct;
  const finalIncorrect = state.current.incorrect_count !== undefined ? state.current.incorrect_count : incorrect;

  const elScore = $('#stat-score-count');
  const elCorrect = $('#stat-correct-count');
  const elIncorrect = $('#stat-incorrect-count');
  const elMarked = $('#stat-marked-count');
  const elBlank = $('#stat-blank-count');
  const elMultiple = $('#stat-multiple-count');

  if (elScore) elScore.textContent = finalScore.toFixed(2);
  if (elCorrect) elCorrect.textContent = finalCorrect;
  if (elIncorrect) elIncorrect.textContent = finalIncorrect;
  if (elMarked) elMarked.textContent = marked;
  if (elBlank) elBlank.textContent = blank;
  if (elMultiple) elMultiple.textContent = multiple;

  const multBox = document.querySelector('.stat-box.stat-multiple');
  if (multBox) multBox.classList.toggle('has-alert', multiple > 0);
}

function updateApproveButton() {
  const btn = $('#approve');
  if (!btn || !state.current) return;
  const isApproved = state.current.status === 'approved';
  const isAssigned = Boolean((state.current.student || state.current.student_name || state.current.student_code || '').trim());

  const locked = isApproved || !state.batch.active;
  for (const selector of ['#reread','#threshold','#btn-manual-correct','#student-combo-input','#student-combo-clear','#student-combo-toggle']) {
    $(selector).disabled = locked;
  }
  $('#student-combobox-wrap').inert = locked;
  if (!state.batch.active) {
    btn.textContent = 'Evaluación cerrada';
    btn.disabled = true;
  } else if (isApproved) {
    btn.textContent = 'Aprobada';
    btn.disabled = true;
    btn.title = 'Esta hoja ya está aprobada.';
  } else if (!isAssigned) {
    btn.textContent = 'Aprobar hoja';
    btn.disabled = true;
    btn.title = 'Debe asignar un estudiante antes de poder aprobar este examen.';
  } else {
    btn.textContent = 'Aprobar hoja';
    btn.disabled = false;
    btn.title = 'Aprobar hoja y registrar calificación.';
  }
}

async function openSheet(id) {
  message('#viewer-status', 'Cargando hoja...');
  const loaded = await request(`/api/sheets/${id}`);
  if (loaded.batch_id !== state.batch.id) {
    alert('La hoja se trasladó a un nuevo lote por cambio de clave. Actualice sus lotes.');
    location.reload();
    return;
  }
  state.current = loaded;
  Object.assign(state.batch.sheets.find(s => s.id === id), state.current);
  const position = state.batch.sheets.findIndex((sheet) => sheet.id === id) + 1;
  $('#sheet-index').textContent = `Hoja ${position} de ${state.batch.sheets.length}`;
  $('#sheet-title').textContent = state.current.source_name + (state.current.page_number ? ` · página ${state.current.page_number}` : '');
  $('#threshold').value = state.current.threshold;
  $('#threshold-value').textContent = state.current.threshold;
  updateApproveButton();
  updateExamStats();
  syncStudentCombobox();
  state.image = new Image();
  state.image.onload = () => { draw(); message('#viewer-status', 'Revise las marcas antes de aprobar.'); };
  state.image.src = `${state.current.image_url}?v=${Date.now()}`;
  renderBatch();
}

function draw() {
  if (!state.image) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(state.image, 0, 0, canvas.width, canvas.height);
  if (!state.grid || !state.current?.answers) return;
  for (const answer of state.current.answers) {
    if (answer.state === 'blank') continue;
    const isMultiple = answer.state === 'multiple';
    const color = answer.state === 'manual' ? '#147e54' : isMultiple ? '#c22b10' : answer.state === 'ok' ? '#1468c9' : '#c22b10';
    const letters = answer.answer || '';
    if (isMultiple && letters === 'DOBLE') {
      const scores = answer.scores || {};
      const sortedKeys = Object.keys(scores).sort((a, b) => scores[b] - scores[a]);
      for (const k of sortedKeys.slice(0, 2)) {
        const option = optionLetters.indexOf(k);
        if (option >= 0) {
          const point = calibratedPoint(answer.question, option);
          ctx.beginPath();
          ctx.arc(point.x, point.y, 6.5, 0, Math.PI * 2);
          ctx.lineWidth = 3;
          ctx.strokeStyle = color;
          ctx.stroke();
        }
      }
    } else {
      for (const ch of letters) {
        const option = optionLetters.indexOf(ch);
        if (option >= 0) {
          const point = calibratedPoint(answer.question, option);
          ctx.beginPath();
          ctx.arc(point.x, point.y, isMultiple ? 6.5 : 5.5, 0, Math.PI * 2);
          ctx.lineWidth = isMultiple ? 3 : 2.5;
          ctx.strokeStyle = color;
          ctx.stroke();
        }
      }
    }
  }
}

$('#threshold').addEventListener('input', () => { $('#threshold-value').textContent = $('#threshold').value; });
$('#reread').addEventListener('click', async () => {
  try {
    if (!confirm('La relectura sustituirá todas las correcciones manuales de esta hoja. ¿Continuar?')) return;
    message('#viewer-status', 'Leyendo la hoja con el umbral seleccionado...');
    const sheet = await request(`/api/sheets/${state.current.id}/read`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirmed:true, revision:state.current.revision, threshold: Number($('#threshold').value) }) });
    state.current = sheet;
    const target = state.batch.sheets.find((item) => item.id === sheet.id);
    Object.assign(target, sheet);
    updateExamStats();
    draw(); renderBatch();
    message('#viewer-status', 'Lectura actualizada. Revise las detecciones antes de aprobar.');
  } catch (error) { message('#viewer-status', error.message); }
});
$('#grid').addEventListener('click', () => { state.grid = !state.grid; $('#grid').textContent = state.grid ? 'Ocultar cuadrícula' : 'Mostrar cuadrícula'; draw(); });
$('#approve').addEventListener('click', async () => {
  const isAssigned = Boolean((state.current?.student || state.current?.student_name || state.current?.student_code || '').trim());
  if (!isAssigned) {
    alert('No se puede aprobar el examen: Debe asignar un estudiante a esta hoja primero.');
    message('#viewer-status', '⚠️ Debe asignar un estudiante antes de aprobar.');
    if (studentInput) {
      studentInput.focus();
      openStudentDropdown();
    }
    return;
  }
  try {
    const issues = state.current.answers.filter(a => ['multiple','uncertain'].includes(a.state));
    const warnings = [];
    if (!state.current.grid_calibration) warnings.push('No se detectó la cuadrícula. Compruebe la alineación.');
    if (issues.length) warnings.push('Preguntas con marcas múltiples o inciertas: ' + issues.map(a => a.question).join(', ') + '. Se califican como errores.');
    if (warnings.length && !confirm(warnings.join(' ') + ' ¿Revisó la imagen y confirma la calificación?')) return;
    state.current = await sendJSON('/api/sheets/' + state.current.id + '/approve', {revision: state.current.revision, confirmed: !!warnings.length});
    const target = state.batch.sheets.find((sheet) => sheet.id === state.current.id);
    Object.assign(target, state.current);
    renderBatch();
    renderResultsTable();
    updateApproveButton();
    message('#viewer-status', 'Hoja aprobada. Puede continuar con la siguiente.');
  } catch (error) { message('#viewer-status', error.message); }
});
$('#export').addEventListener('click', () => { window.location.href = `/api/batches/${state.batch.id}/export.xlsx`; });
const exportDetailedBtn = $('#export-detailed');
if (exportDetailedBtn) {
  exportDetailedBtn.addEventListener('click', () => {
    if (!state.batch) return;
    window.location.href = `/api/batches/${state.batch.id}/export-detailed.xlsx`;
  });
}
const btnResultsExportDetailed = $('#btn-results-export-detailed');
if (btnResultsExportDetailed) {
  btnResultsExportDetailed.addEventListener('click', () => {
    if (!state.batch) return;
    window.location.href = `/api/batches/${state.batch.id}/export-detailed.xlsx`;
  });
}

// Botón para subir más exámenes
const btnUploadMore = $('#btn-upload-more');
const moreFilesInput = $('#more-files');
if (btnUploadMore && moreFilesInput) {
  btnUploadMore.addEventListener('click', () => {
    moreFilesInput.click();
  });

  moreFilesInput.addEventListener('change', async () => {
    const files = moreFilesInput.files;
    if (!files || files.length === 0) return;
    try {
      await uploadFilesPipeline(files);
    } catch (err) {
      alert('Error al subir más exámenes: ' + err.message);
      message('#viewer-status', err.message);
      const wsProgress = $('#workspace-upload-progress');
      if (wsProgress) wsProgress.hidden = true;
    } finally {
      moreFilesInput.value = '';
    }
  });
}

/* ==================== MODAL DE CORRECCIÓN MANUAL ==================== */
const modal = $('#modal-correction');

function openCorrectionModal() {
  if (!state.current || !state.current.answers) return;
  $('#modal-subtitle').textContent = `${state.current.source_name}${state.current.page_number ? ` · Página ${state.current.page_number}` : ''}`;
  renderModalQuestions();
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
}

function closeCorrectionModal() {
  modal.hidden = true;
  document.body.style.overflow = '';
}

function updateSelectStyle(select, origAnswer) {
  select.classList.remove('val-empty', 'val-selected', 'val-manual', 'val-multiple');
  const val = select.value;
  const badge = select.closest('.modal-question-row')?.querySelector('.modal-badge');
  if (!val) {
    select.classList.add('val-empty');
    if (badge) { badge.className = 'modal-badge badge-blank'; badge.textContent = 'Vacía'; }
  } else if (val === 'MULTIPLE') {
    select.classList.add('val-multiple');
    if (badge) { badge.className = 'modal-badge badge-multiple'; badge.textContent = 'Doble marca'; }
  } else if (val !== origAnswer) {
    select.classList.add('val-manual');
    if (badge) { badge.className = 'modal-badge badge-manual'; badge.textContent = 'Manual'; }
  } else {
    select.classList.add('val-selected');
    if (badge) {
      if (select.dataset.state === 'multiple') {
        badge.className = 'modal-badge badge-multiple'; badge.textContent = 'Doble marca';
      } else if (select.dataset.state === 'uncertain') {
        badge.className = 'modal-badge badge-review'; badge.textContent = 'Revisar';
      } else if (select.dataset.state === 'manual') {
        badge.className = 'modal-badge badge-manual'; badge.textContent = 'Manual';
      } else {
        badge.className = 'modal-badge badge-ok'; badge.textContent = 'OK';
      }
    }
  }
}

function updateModalStats() {
  const selects = modal.querySelectorAll('.modal-choice-select');
  let marked = 0, blank = 0, multiple = 0, manual = 0;
  selects.forEach((sel) => {
    const val = sel.value;
    const orig = sel.dataset.original;
    if (!val) {
      blank++;
    } else if (val === 'MULTIPLE') {
      multiple++;
    } else {
      marked++;
    }
    if (val !== orig || sel.dataset.state === 'manual') manual++;
  });
  $('#modal-stats').textContent = `${marked} marcadas · ${blank} vacías · ${multiple} doble marca ${manual > 0 ? `· ${manual} modificadas` : ''}`;
}

function renderModalQuestions() {
  const container = $('#modal-blocks-container');
  container.innerHTML = '';
  const answers = state.current.answers;

  for (let blockIdx = 0; blockIdx < 4; blockIdx++) {
    const startQ = blockIdx * 35 + 1;
    const endQ = startQ + 34;

    const blockDiv = document.createElement('div');
    blockDiv.className = 'modal-block';
    blockDiv.id = `block-${blockIdx + 1}`;

    const blockHeader = document.createElement('div');
    blockHeader.className = 'modal-block-header';
    blockHeader.innerHTML = `<span>Bloque ${blockIdx + 1}</span><span>${String(startQ).padStart(3, '0')} - ${String(endQ).padStart(3, '0')}</span>`;
    blockDiv.appendChild(blockHeader);

    for (let i = 0; i < 35; i++) {
      const qNum = startQ + i;
      const ans = answers.find((a) => a.question === qNum) || { question: qNum, answer: '', state: 'blank' };

      const row = document.createElement('div');
      row.className = 'modal-question-row';

      const numSpan = document.createElement('span');
      numSpan.className = 'modal-q-num';
      numSpan.textContent = String(qNum).padStart(3, '0');

      const select = document.createElement('select');
      select.className = 'modal-choice-select';
      select.dataset.question = qNum;
      select.dataset.original = ans.answer || '';
      select.dataset.state = ans.state || 'blank';

      const emptyOption = document.createElement('option');
      emptyOption.value = '';
      emptyOption.textContent = '— (Vacía)';
      select.appendChild(emptyOption);

      for (const letter of optionLetters) {
        const opt = document.createElement('option');
        opt.value = letter;
        opt.textContent = `Alternativa ${letter}`;
        select.appendChild(opt);
      }

      const multOpt = document.createElement('option');
      multOpt.value = 'MULTIPLE';
      multOpt.textContent = '⚠️ Doble marca';
      select.appendChild(multOpt);

      if (ans.state === 'multiple') {
        select.value = 'MULTIPLE';
      } else {
        select.value = ans.answer || '';
      }

      const badge = document.createElement('span');
      badge.className = 'modal-badge';
      if (ans.state === 'multiple') {
        badge.classList.add('badge-multiple'); badge.textContent = 'Doble marca';
      } else if (ans.state === 'manual') {
        badge.classList.add('badge-manual'); badge.textContent = 'Manual';
      } else if (ans.state === 'uncertain') {
        badge.classList.add('badge-review'); badge.textContent = 'Revisar';
      } else if (ans.state === 'ok') {
        badge.classList.add('badge-ok'); badge.textContent = 'OK';
      } else {
        badge.classList.add('badge-blank'); badge.textContent = 'Vacía';
      }

      updateSelectStyle(select, ans.answer || '');

      select.addEventListener('change', () => {
        updateSelectStyle(select, select.dataset.original);
        updateModalStats();
      });

      row.appendChild(numSpan);
      row.appendChild(select);
      row.appendChild(badge);
      blockDiv.appendChild(row);
    }

    container.appendChild(blockDiv);
  }

  updateModalStats();
}

// Botón para abrir modal
$('#btn-manual-correct').addEventListener('click', openCorrectionModal);

// Botones para cerrar modal
$('#modal-close').addEventListener('click', closeCorrectionModal);
$('#modal-cancel').addEventListener('click', closeCorrectionModal);

// Cerrar con Escape o clic fuera
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !modal.hidden) closeCorrectionModal();
});
modal.addEventListener('click', (e) => {
  if (e.target === modal) closeCorrectionModal();
});

// Navegación rápida por bloques dentro del modal
modal.querySelectorAll('[data-jump]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const jump = btn.dataset.jump;
    const targetBlock = jump === 'b1' ? '#block-1' : jump === 'b2' ? '#block-2' : jump === 'b3' ? '#block-3' : '#block-4';
    const el = modal.querySelector(targetBlock);
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
});

// Guardar / Actualizar respuestas
$('#modal-submit').addEventListener('click', async () => {
  if (!state.current) return;
  const submitBtn = $('#modal-submit');
  const originalText = submitBtn.textContent;
  submitBtn.disabled = true;
  submitBtn.textContent = 'Actualizando...';

  try {
    const selects = modal.querySelectorAll('.modal-choice-select');
    const newAnswers = [];

    selects.forEach((sel) => {
      const q = parseInt(sel.dataset.question, 10);
      const val = sel.value.trim().toUpperCase();
      const orig = sel.dataset.original.trim().toUpperCase();
      const origState = sel.dataset.state;
      let stateVal;
      let ansVal = val;
      if (!val) {
        stateVal = 'blank';
      } else if (val === 'MULTIPLE') {
        stateVal = 'multiple';
        ansVal = origState === 'multiple' && orig ? orig : 'DOBLE';
      } else if (val !== orig || origState === 'manual') {
        stateVal = 'manual';
      } else {
        stateVal = origState;
      }
      newAnswers.push({
        question: q,
        answer: ansVal,
        state: stateVal,
        confidence: 1.0,
      });
    });

    const reason = prompt('Motivo de la corrección');
    if (!reason?.trim()) return;
    const updatedSheet = await request(`/api/sheets/${state.current.id}/answers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answers: newAnswers, reason, revision:state.current.revision }),
    });

    state.current = updatedSheet;
    const target = state.batch.sheets.find((item) => item.id === updatedSheet.id);
    if (target) Object.assign(target, updatedSheet);

    closeCorrectionModal();
    updateExamStats();
    draw();
    renderBatch();

    updateApproveButton();
    message('#viewer-status', 'Respuestas actualizadas correctamente. Ahora puede aprobar la hoja.');
  } catch (error) {
    alert('Error al actualizar las respuestas: ' + error.message);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = originalText;
  }
});

/* ==================== GESTIÓN Y COMBOBOX DE ESTUDIANTES ==================== */
const studentInput = $('#student-combo-input');
const studentClearBtn = $('#student-combo-clear');
const studentToggleBtn = $('#student-combo-toggle');
const studentDropdown = $('#student-dropdown');
const studentOptionsList = $('#student-options-list');
const studentCountBadge = $('#student-count-badge');
const studentStatusTag = $('#student-status-tag');

async function loadStudents() {
  try {
    const scope = state.batch ? '?' + new URLSearchParams({evaluation:state.batch.evaluation, kind:state.batch.exam_type}) : '';
    const res = await request('/api/students' + scope);
    state.students = res.students || [];
    state.rosterVersion = res.version;
    if (studentCountBadge) {
      studentCountBadge.textContent = `${state.students.length} alumnos`;
    }
    message('#roster-status', state.students.length + ' alumnos activos');
    return true;
  } catch (err) {
    message('#roster-status', err.message);
    message('#upload-status', err.message);
    return false;
  }
}

function syncStudentCombobox() {
  if (!studentInput) return;
  const currentStudent = state.current?.student || '';
  studentInput.value = currentStudent;
  
  if (currentStudent) {
    if (studentClearBtn) studentClearBtn.hidden = false;
    if (studentStatusTag) {
      studentStatusTag.textContent = '✓ Asignado';
      studentStatusTag.className = 'student-tag tag-assigned';
      studentStatusTag.title = currentStudent;
    }
  } else {
    if (studentClearBtn) studentClearBtn.hidden = true;
    if (studentStatusTag) {
      studentStatusTag.textContent = 'Sin asignar';
      studentStatusTag.className = 'student-tag tag-unassigned';
      studentStatusTag.title = 'Haga clic para asignar estudiante';
    }
  }
  updateApproveButton();
}

function normalizeSearch(str) {
  return (str || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim();
}

function filterStudents(query = '') {
  const q = normalizeSearch(query);
  if (!q) {
    state.filteredStudents = state.students.slice();
  } else {
    state.filteredStudents = state.students.filter((s) => {
      const codeMatch = normalizeSearch(s.code).includes(q);
      const nameMatch = normalizeSearch(s.name).includes(q);
      const labelMatch = normalizeSearch(s.label).includes(q);
      return codeMatch || nameMatch || labelMatch || s.dni.includes(q);
    });
  }
  renderStudentDropdownOptions();
}

function getAssignedToOtherInfo(student) {
  const sheets = state.batch?.sheets || [];
  const index = sheets.findIndex(sheet =>
    sheet.id !== state.current?.id && sheet.student_id === student.id
  );
  if (index < 0) return null;
  return { sheetIndex: index + 1, sourceName: sheets[index].source_name };
}

function renderStudentDropdownOptions() {
  if (!studentOptionsList) return;
  studentOptionsList.innerHTML = '';
  state.highlightedStudentIndex = -1;

  if (state.filteredStudents.length === 0) {
    const noMatch = document.createElement('div');
    noMatch.className = 'student-no-match';
    const query = studentInput ? studentInput.value.trim() : '';
    noMatch.innerHTML = query 
      ? `<span>No se encontró "<strong>${escapeHtml(query)}</strong>".</span>`
      : '<span>No hay alumnos en el padrón.</span>';
    studentOptionsList.appendChild(noMatch);
    return;
  }


  state.filteredStudents.forEach((student, index) => {
    const item = document.createElement('div');
    item.className = 'student-option-item';
    item.setAttribute('role', 'option');
    item.dataset.index = index;

    const isSelected = state.current?.student_id === student.id;
    if (isSelected) {
      item.classList.add('selected');
    }

    const assignedOther = getAssignedToOtherInfo(student);
    if (assignedOther) {
      item.classList.add('disabled-assigned');
      item.title = `Ya asignado a la Hoja ${assignedOther.sheetIndex} (${assignedOther.sourceName})`;
    }

    item.innerHTML = `
      ${student.code ? `<span class="student-code-badge">${escapeHtml(student.code)}</span>` : ''}
      ${student.dni ? `<span class="student-code-badge">DNI ${escapeHtml(student.dni)}</span>` : ''}
      <span class="student-name-text">${escapeHtml(student.name || student.label)}</span>
      ${assignedOther ? `<span class="student-assigned-badge" title="Ya asignado en Hoja ${assignedOther.sheetIndex}">🔒 Hoja ${assignedOther.sheetIndex}</span>` : ''}
    `;

    item.addEventListener('click', () => {
      if (assignedOther) {
        alert(`No se puede asignar: El estudiante "${student.label || student.name}" ya está asignado a la Hoja ${assignedOther.sheetIndex} (${assignedOther.sourceName}).\n\nNo se permite asignar el mismo estudiante a dos exámenes.`);
        return;
      }
      selectStudent(student);
    });

    item.addEventListener('mouseenter', () => {
      highlightStudentIndex(index);
    });

    studentOptionsList.appendChild(item);
  });
}

function highlightStudentIndex(index) {
  if (!studentOptionsList) return;
  const items = studentOptionsList.querySelectorAll('.student-option-item');
  items.forEach((it) => it.classList.remove('highlighted'));
  if (index >= 0 && index < items.length) {
    state.highlightedStudentIndex = index;
    items[index].classList.add('highlighted');
    items[index].scrollIntoView({ block: 'nearest' });
  } else {
    state.highlightedStudentIndex = -1;
  }
}

function openStudentDropdown() {
  if (!studentDropdown || !studentInput) return;
  filterStudents(studentInput.value);
  studentDropdown.hidden = false;
  studentInput.setAttribute('aria-expanded', 'true');
}

function closeStudentDropdown() {
  if (!studentDropdown || !studentInput) return;
  studentDropdown.hidden = true;
  studentInput.setAttribute('aria-expanded', 'false');
  state.highlightedStudentIndex = -1;
}

async function selectStudent(student) {
  if (studentInput) studentInput.value = student.label;
  await assignStudentToCurrentSheet(student.label, student.id);
  closeStudentDropdown();
}

async function assignStudentToCurrentSheet(label, studentId = null) {
  if (!state.current) return;
  try {
    message('#viewer-status', 'Asignando estudiante al examen...');
    const res = await request(`/api/sheets/${state.current.id}/student`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ revision:state.current.revision, student_id: studentId, student: label }),
    });

    state.current.revision = res.revision;
    state.current.student_id = res.student_id;
    state.current.student_code = res.student_code;
    state.current.student_name = res.student_name;
    state.current.student = res.student;
    if (res.status) state.current.status = res.status;

    const target = state.batch?.sheets?.find((s) => s.id === state.current.id);
    if (target) {
      target.student_id = res.student_id;
      target.student_code = res.student_code;
      target.student_name = res.student_name;
      target.student = res.student;
      if (res.status) target.status = res.status;
    }

    syncStudentCombobox();
    renderBatch();
    renderResultsTable();
    message('#viewer-status', res.student ? `Estudiante asignado: ${res.student}` : 'Asignación de estudiante quitada.');
  } catch (err) {
    alert(err.message);
    syncStudentCombobox();
    message('#viewer-status', err.message);
  }
}

if (studentInput) {
  studentInput.addEventListener('focus', () => {
    openStudentDropdown();
  });

  studentInput.addEventListener('input', () => {
    openStudentDropdown();
    filterStudents(studentInput.value);
  });

  studentInput.addEventListener('keydown', async (e) => {
    if (studentDropdown.hidden) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        openStudentDropdown();
        e.preventDefault();
        return;
      }
    }

    const items = studentOptionsList ? studentOptionsList.querySelectorAll('.student-option-item') : [];
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const nextIdx = state.highlightedStudentIndex < items.length - 1 ? state.highlightedStudentIndex + 1 : 0;
      highlightStudentIndex(nextIdx);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      const prevIdx = state.highlightedStudentIndex > 0 ? state.highlightedStudentIndex - 1 : items.length - 1;
      highlightStudentIndex(prevIdx);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (state.highlightedStudentIndex >= 0 && state.filteredStudents[state.highlightedStudentIndex]) {
        const student = state.filteredStudents[state.highlightedStudentIndex];
        const assignedOther = getAssignedToOtherInfo(student);
        if (assignedOther) {
          alert(`No se puede asignar: El estudiante "${student.label || student.name}" ya está asignado a la Hoja ${assignedOther.sheetIndex} (${assignedOther.sourceName}).\n\nNo se permite asignar el mismo estudiante a dos exámenes.`);
          return;
        }
        selectStudent(student);
      } else {
        const val = studentInput.value.trim();
        await assignStudentToCurrentSheet(val);
        closeStudentDropdown();
      }
    } else if (e.key === 'Escape') {
      closeStudentDropdown();
    }
  });

  studentInput.addEventListener('blur', (e) => {
    setTimeout(() => {
      if (!studentDropdown.contains(document.activeElement) && document.activeElement !== studentToggleBtn) {
        closeStudentDropdown();
        const typed = studentInput.value.trim();
        if (state.current && typed !== (state.current.student || '')) {
          assignStudentToCurrentSheet(typed);
        }
      }
    }, 200);
  });
}

if (studentToggleBtn) {
  studentToggleBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (studentDropdown.hidden) {
      studentInput.focus();
      openStudentDropdown();
    } else {
      closeStudentDropdown();
    }
  });
}

if (studentClearBtn) {
  studentClearBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    studentInput.value = '';
    await assignStudentToCurrentSheet('');
    closeStudentDropdown();
    studentInput.focus();
  });
}

// Cerrar dropdown al hacer clic fuera
document.addEventListener('click', (e) => {
  const container = $('#student-combobox-wrap');
  if (container && !container.contains(e.target) && studentDropdown && !studentDropdown.hidden) {
    closeStudentDropdown();
  }
});

/* Modal de Gestión de Padrón de Alumnos */
const modalStudents = $('#modal-students');
const btnManageStudents = $('#btn-manage-students');
const btnCloseStudents = $('#modal-students-close');
const btnCancelStudents = $('#modal-students-cancel');
const btnSaveStudents = $('#modal-students-save');
const studentsTextarea = $('#students-textarea');
const studentsSaveStatus = $('#students-save-status');

if (btnManageStudents) {
  btnManageStudents.addEventListener('click', async () => {
    let careers;
    try {
      const [loaded, catalog] = await Promise.all([loadStudents(), request('/api/admin/careers')]);
      if (!loaded) return;
      careers = catalog;
    } catch (error) {
      message('#roster-status', error.message);
      return;
    }
    if (studentsTextarea) {
      studentsTextarea.value = state.students.map(s => (s.dni
        ? [s.dni, s.name, s.career || '']
        : [s.code, '', s.name]).join(';')).join('\n');
    }
    $('#career-directory').replaceChildren(...careers.map(career => {
      const item = document.createElement('li');
      item.textContent = career.name + ' · ' + career.exam_type;
      return item;
    }));
    if (studentsSaveStatus) studentsSaveStatus.textContent = '';
    modalStudents.hidden = false;
    document.body.style.overflow = 'hidden';
  });
}

function closeStudentsModal() {
  if (modalStudents) modalStudents.hidden = true;
  document.body.style.overflow = '';
}

if (btnCloseStudents) btnCloseStudents.addEventListener('click', closeStudentsModal);
if (btnCancelStudents) btnCancelStudents.addEventListener('click', closeStudentsModal);

if (btnSaveStudents) {
  btnSaveStudents.addEventListener('click', async () => {
    btnSaveStudents.disabled = true;
    btnSaveStudents.textContent = 'Guardando...';
    try {
      const text = studentsTextarea.value;
      studentsSaveStatus.textContent = '';
      const res = await request('/api/students', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ students_text: text, version: state.rosterVersion }),
      });
      state.students = res.students || [];
      state.rosterVersion = res.version;
      if (studentCountBadge) {
        studentCountBadge.textContent = `${state.students.length} alumnos`;
      }
      closeStudentsModal();
      renderDashboard();
      message('#roster-status', `Padrón actualizado: ${state.students.length} alumnos registrados.`);
    } catch (err) {
      studentsSaveStatus.textContent = err.message;
    } finally {
      btnSaveStudents.disabled = false;
      btnSaveStudents.textContent = 'Guardar padrón';
    }
  });
}

/* ==================== CLAVE OFICIAL DE RESPUESTAS (140 PREGUNTAS) ==================== */
const modalAnswerKey = $('#modal-answer-key');
const btnOpenAnswerKey = $('#btn-open-answer-key');
const btnCloseAnswerKey = $('#modal-key-close');
const btnCancelAnswerKey = $('#modal-key-cancel');
const btnSaveAnswerKey = $('#modal-key-save');
const keySummaryBadge = $('#key-summary-badge');
const startKeyBanner = $('#start-key-banner');
const startKeyStatusText = $('#start-key-status-text');
const keyBlocksContainer = $('#key-blocks-container');

// Fast paste tools
const btnKeyTogglePaste = $('#btn-key-toggle-paste');
const btnKeyApplyPaste = $('#btn-key-apply-paste');
const btnKeyCancelPaste = $('#btn-key-cancel-paste');
const keyPasteBox = $('#key-paste-box');
const keyPasteInput = $('#key-paste-input');
const btnKeySample = $('#btn-key-sample');
const btnKeyClear = $('#btn-key-clear');

let modalKeyDraft = {};

const adminType = $('#admin-type');
const teacherType = $('#exam-type');
const examName = $('#exam-name');
let exams = [];

function selectedExam(select) {
  return exams.find(exam => exam.code === select.value);
}

function showAdminType() {
  const exam = selectedExam(adminType);
  examName.value = exam.name;
  const drafts = exam.drafts || [];
  const picker = $('#draft-select');
  $('#draft-choice').hidden = !drafts.length;
  picker.replaceChildren(...(exam.configured ? [new Option('Clave guardada', -2)] : []),
    ...drafts.map((d,i) => new Option(Object.keys(d.key).length + ' respuestas · ' + d.origin, i)),
    new Option('Empezar en blanco', -1));
  picker.onchange = () => {
    exam.draft = drafts[picker.value]?.key || {};
    message('#admin-status', picker.value === '-2'
      ? 'Clave guardada · ' + exam.count + ' respuestas'
      : 'Borrador · ' + Object.keys(exam.draft).length + ' respuestas');
  };
  picker.onchange();
}

async function loadExamTypes(isAdmin) {
  const select = isAdmin ? adminType : teacherType;
  try {
    exams = await request('/api/exam-types');
    const options = exams.map(exam => new Option(exam.code + ' · ' + exam.name, exam.code));
    select.replaceChildren(...options);
    select.disabled = false;
    if (isAdmin) {
      showAdminType();
      btnOpenAnswerKey.disabled = false;
      $('#save-name').disabled = false;
    } else {
      select.value = exams.find(exam => exam.count)?.code || exams[0].code;
      updateStartKeyBanner();
    }
  } catch (error) {
    message(isAdmin ? '#admin-status' : '#start-key-status-text', error.message);
  }
}

function updateStartKeyBanner() {
  const ready = !!teacherEvaluation()?.active && !!teacherEvaluation()?.keys[teacherType.value];
  startKeyBanner.classList.toggle('has-key', ready);
  startKeyStatusText.textContent = ready ? 'Clave publicada · versión ' + teacherEvaluation().keys[teacherType.value] : !teacherType.value ? 'Sin tipos disponibles. Consulte sus asignaciones con el administrador.' :
    'Clave pendiente de publicación.';
  $('#upload').disabled = !ready || !$('#files').files.length || teacherType.disabled;
}

async function saveExam(changes) {
  const code = adminType.value;
  const saved = await request('/api/answer-key', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code, ...changes })
  });
  const exam = selectedExam(adminType);
  const target = exams.find(item => item.code === code);
  Object.assign(target, saved);
  renderDashboard();
  adminType.options[exams.indexOf(target)].text = code + ' · ' + saved.name;
  if (exam === target) {
    showAdminType();
    message('#admin-status', code + (changes.key ? ` · Clave guardada con ${saved.count} respuestas.` : ' · Nombre guardado.'));
  }
}

adminType.addEventListener('change', showAdminType);
teacherType.addEventListener('change', updateStartKeyBanner);
$('#save-name').addEventListener('click', async () => {
  try {
    await saveExam({ name: examName.value });
  } catch (error) {
    message('#admin-status', error.message);
  }
});

function updateModalKeyCountBadge() {
  if (!keySummaryBadge) return;
  const count = Object.keys(modalKeyDraft).filter((k) => modalKeyDraft[k]).length;
  keySummaryBadge.textContent = `${count} / 140 configuradas`;
}

function renderKeyModalGrid() {
  if (!keyBlocksContainer) return;
  keyBlocksContainer.innerHTML = '';


  for (let blockIdx = 0; blockIdx < 4; blockIdx++) {
    const startQ = blockIdx * 35 + 1;
    const endQ = startQ + 34;

    const blockDiv = document.createElement('div');
    blockDiv.className = 'key-block';
    blockDiv.id = `kblock-${blockIdx + 1}`;

    const blockHeader = document.createElement('div');
    blockHeader.className = 'key-block-header';
    blockHeader.innerHTML = `<span>Bloque ${blockIdx + 1}</span><span>${String(startQ).padStart(3, '0')} - ${String(endQ).padStart(3, '0')}</span>`;
    blockDiv.appendChild(blockHeader);

    for (let i = 0; i < 35; i++) {
      const qNum = startQ + i;
      const currentAns = modalKeyDraft[qNum] || '';

      const row = document.createElement('div');
      row.className = 'key-question-row';

      const numSpan = document.createElement('span');
      numSpan.className = 'key-q-num';
      numSpan.textContent = String(qNum).padStart(3, '0');

      const optionsGroup = document.createElement('div');
      optionsGroup.className = 'key-options-group';

      for (const letter of optionLetters) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `key-opt-btn ${currentAns === letter ? 'active' : ''}`;
        btn.textContent = letter;
        btn.dataset.question = qNum;
        btn.dataset.option = letter;

        btn.addEventListener('click', () => {
          if (modalKeyDraft[qNum] === letter) {
            delete modalKeyDraft[qNum];
            btn.classList.remove('active');
          } else {
            modalKeyDraft[qNum] = letter;
            optionsGroup.querySelectorAll('.key-opt-btn').forEach((b) => b.classList.remove('active'));
            btn.classList.add('active');
          }
          updateModalKeyCountBadge();
        });

        optionsGroup.appendChild(btn);
      }

      const clearBtn = document.createElement('button');
      clearBtn.type = 'button';
      clearBtn.className = 'key-opt-clear';
      clearBtn.title = 'Limpiar esta pregunta';
      clearBtn.innerHTML = '&times;';
      clearBtn.addEventListener('click', () => {
        delete modalKeyDraft[qNum];
        optionsGroup.querySelectorAll('.key-opt-btn').forEach((b) => b.classList.remove('active'));
        updateModalKeyCountBadge();
      });
      optionsGroup.appendChild(clearBtn);

      row.appendChild(numSpan);
      row.appendChild(optionsGroup);
      blockDiv.appendChild(row);
    }

    keyBlocksContainer.appendChild(blockDiv);
  }

  updateModalKeyCountBadge();
}

function openAnswerKeyModal() {
  const exam = selectedExam(adminType);
  modalKeyDraft = { ...($('#draft-select').value === '-2' ? exam.key : exam.draft) };
  keyPasteInput.value = '';
  message('#modal-key-title', exam.code + ' · ' + examName.value);
  renderKeyModalGrid();
  if (keyPasteBox) keyPasteBox.hidden = true;
  if (modalAnswerKey) modalAnswerKey.hidden = false;
  document.body.style.overflow = 'hidden';
}

function closeAnswerKeyModal() {
  if (modalAnswerKey) modalAnswerKey.hidden = true;
  document.body.style.overflow = '';
}

if (btnOpenAnswerKey) btnOpenAnswerKey.addEventListener('click', openAnswerKeyModal);
if (btnCloseAnswerKey) btnCloseAnswerKey.addEventListener('click', closeAnswerKeyModal);
if (btnCancelAnswerKey) btnCancelAnswerKey.addEventListener('click', closeAnswerKeyModal);

window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && modalAnswerKey && !modalAnswerKey.hidden) closeAnswerKeyModal();
});
if (modalAnswerKey) {
  modalAnswerKey.addEventListener('click', (e) => {
    if (e.target === modalAnswerKey) closeAnswerKeyModal();
  });
}

if (modalAnswerKey) {
  modalAnswerKey.querySelectorAll('[data-key-jump]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const jump = btn.dataset.keyJump;
      const targetId = jump === 'kb1' ? '#kblock-1' : jump === 'kb2' ? '#kblock-2' : jump === 'kb3' ? '#kblock-3' : '#kblock-4';
      const el = modalAnswerKey.querySelector(targetId);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });
}

if (btnKeySample) {
  btnKeySample.addEventListener('click', () => {
    for (let q = 1; q <= 140; q++) {
      modalKeyDraft[q] = optionLetters[(q - 1) % 5];
    }
    keyBlocksContainer.querySelectorAll('.key-question-row').forEach((row) => {
      const qNum = parseInt(row.querySelector('.key-q-num').textContent, 10);
      const chosen = modalKeyDraft[qNum];
      row.querySelectorAll('.key-opt-btn').forEach((btn) => {
        btn.classList.toggle('active', btn.dataset.option === chosen);
      });
    });
    updateModalKeyCountBadge();
  });
}

if (btnKeyClear) {
  btnKeyClear.addEventListener('click', () => {
    if (!confirm('¿Desea borrar todas las respuestas de la clave?')) return;
    modalKeyDraft = {};
    keyBlocksContainer.querySelectorAll('.key-opt-btn').forEach((btn) => btn.classList.remove('active'));
    updateModalKeyCountBadge();
  });
}

if (btnKeyTogglePaste) {
  btnKeyTogglePaste.addEventListener('click', () => {
    if (keyPasteBox) {
      keyPasteBox.hidden = !keyPasteBox.hidden;
      if (!keyPasteBox.hidden && keyPasteInput) keyPasteInput.focus();
    }
  });
}
if (btnKeyCancelPaste) {
  btnKeyCancelPaste.addEventListener('click', () => {
    if (keyPasteBox) keyPasteBox.hidden = true;
  });
}
if (btnKeyApplyPaste) {
  btnKeyApplyPaste.addEventListener('click', () => {
    const answers = {};
    const tokens = keyPasteInput.value.trim().toUpperCase().split(/[,;\s]+/);
    let next = 1;
    for (const token of tokens) {
      const numbered = token.match(/^([0-9]{1,3})[:.-]([A-E])$/);
      if (numbered) {
        const question = Number(numbered[1]);
        if (question < 1 || question > 140 || answers[question]) {
          return alert('Revise los números de pregunta repetidos o fuera de rango.');
        }
        answers[question] = numbered[2];
      } else if (/^[A-E]+$/.test(token)) {
        for (const letter of token) {
          if (next > 140 || answers[next]) return alert('Revise la cantidad y el orden de las respuestas.');
          answers[next++] = letter;
        }
      } else {
        return alert('Use solo alternativas de A a E.');
      }
    }
    modalKeyDraft = answers;
    renderKeyModalGrid();
    if (keyPasteBox) keyPasteBox.hidden = true;
  });
}

if (btnSaveAnswerKey) {
  btnSaveAnswerKey.addEventListener('click', async () => {
    btnSaveAnswerKey.disabled = true;
    btnSaveAnswerKey.textContent = 'Guardando...';

    try {
      await saveExam({ name: examName.value, key: modalKeyDraft });
      closeAnswerKeyModal();
    } catch (err) {
      alert('Error al guardar la clave: ' + err.message);
    } finally {
      btnSaveAnswerKey.disabled = false;
      btnSaveAnswerKey.textContent = 'Guardar clave';
    }
  });
}

const loginForm = $('#login');

function showWorkspace(user) {
  loginForm.reset();
  loginForm.hidden = true;
  $('#account').hidden = false;
  $('#identity').textContent = user.name === user.role ? user.name : `${user.name} · ${user.role}`;
  $('#admin').hidden = user.role !== 'Administrador';
  $('#start').hidden = user.role !== 'Docente';
  if (user.role === 'Administrador') {
    refreshDashboard();
  } else {
    teacherHome();
  }
}

loginForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = loginForm.querySelector('button');
  button.disabled = true;
  message('#login-error', '');
  try {
    const user = await request('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.fromEntries(new FormData(loginForm)))
    });
    showWorkspace(user);
  } catch (error) {
    message('#login-error', error.message);
    loginForm.elements.password.select();
  } finally {
    button.disabled = false;
  }
});

$('#logout').addEventListener('click', async () => {
  try {
    await request('/api/logout', { method: 'POST' });
    location.reload();
  } catch (error) {
    alert(error.message);
  }
});

window.addEventListener('DOMContentLoaded', () => {
  request('/api/session').then(showWorkspace).catch((error) => {
    loginForm.hidden = false;
    if (error.status !== 401) message('#login-error', error.message);
  });
});

/* ==================== TABLA DE RESULTADOS ==================== */
const resultsPanel = $('#results-panel');
const resultsTbody = $('#results-tbody');
const resultsCount = $('#results-count');

async function renderResultsTable() {
  if (!state.batch || !resultsPanel || !resultsTbody) return;

  const approved = state.batch.sheets.filter((s) => s.status === 'approved');
  if (approved.length === 0) {
    resultsPanel.hidden = true;
    return;
  }

  resultsPanel.hidden = false;
  if (resultsCount) {
    resultsCount.textContent = `${approved.length} aprobado${approved.length !== 1 ? 's' : ''}`;
  }
  const resultsExportDetailedBtn = $('#btn-results-export-detailed');
  if (resultsExportDetailedBtn) {
    resultsExportDetailedBtn.disabled = approved.length === 0;
  }

  resultsTbody.innerHTML = '';
  approved.forEach((sheet, idx) => {
    const tr = document.createElement('tr');
    const studentDisplay = sheet.student || '';
    const score = (sheet.score !== undefined ? sheet.score : 0).toFixed(2);

    tr.innerHTML = `
      <td class="cell-num">${idx + 1}</td>
      <td class="cell-code">${escapeHtml(sheet.student_code || '—')}</td>
      <td class="cell-name">${escapeHtml(sheet.student_name || studentDisplay || '—')}</td>
      <td class="cell-correct">${sheet.correct_count || 0}</td>
      <td class="cell-incorrect">${sheet.incorrect_count || 0}</td>
      <td class="cell-blank">${sheet.blank_count || 0}</td>
      <td class="cell-score">
        <span class="score-pill">${score} pts</span>
      </td>
    `;
    resultsTbody.appendChild(tr);
  });
}
