'use strict';
const byId = id => document.getElementById(id);
const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const normalize = value => String(value ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
const dataBR = iso => iso ? iso.slice(0, 10).split('-').reverse().join('/') : '';
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const form = byId('filters');
const dialog = byId('nucleus-dialog');
const TITULO = 'Observatório dos Núcleos de Justiça 4.0';
let data = null;
let visibleLimit = 12;

/* ------------------------------------------------------------------ dados */
async function carregarDoBanco(url, key) {
  const base = url.replace(/\/+$/, '') + '/rest/v1/';
  const get = async caminho => {
    const resposta = await fetch(base + caminho, { headers: { apikey: key, Authorization: `Bearer ${key}` } });
    if (!resposta.ok) throw new Error(`Banco respondeu ${resposta.status} em ${caminho.split('?')[0]}`);
    return resposta.json();
  };
  const [tribunais, nucleos, atos, vinculos, unidades, marcos, criterios] = await Promise.all([
    get('tribunais?select=*&order=sigla'),
    get('nucleos?select=*&order=tribunal_sigla,id&limit=5000'),
    get('atos?select=*&limit=20000'),
    get('nucleo_ato?select=nucleo_id,ato_id,ordem&order=ordem&limit=50000'),
    get('nucleo_unidade_cnj?select=nucleo_id,codigo&limit=20000'),
    get('marcos?select=*&order=data'),
    get('criterios?select=*&order=ordem')
  ]);
  const porNucleo = (lista, campo) => lista.reduce((mapa, item) => {
    (mapa[item.nucleo_id] ||= []).push(item[campo]);
    return mapa;
  }, {});
  const atosDe = porNucleo(vinculos, 'ato_id');
  const unidadesDe = porNucleo(unidades, 'codigo');
  nucleos.forEach(n => { n.atos = atosDe[n.id] || []; n.unidades_cnj = unidadesDe[n.id] || []; });
  return { tribunais, nucleos, atos, marcos, criterios };
}

async function carregarDados() {
  const cfg = window.OBSERVATORIO_CONFIG || {};
  if (cfg.supabaseUrl && cfg.supabaseKey) return carregarDoBanco(cfg.supabaseUrl, cfg.supabaseKey);
  const resposta = await fetch('dados/base.json');
  if (!resposta.ok) throw new Error('Não foi possível ler dados/base.json');
  return resposta.json();
}

/* ---------------------------------------------------------------- filtros */
const badge = n => `<span class="status-badge ${n.situacao === 'Ativo' ? '' : 'inactive'}">${escapeHTML(n.situacao)}</span>`;
const externalLink = a => `<a href="${escapeHTML(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHTML(a.rotulo)}<span class="sr-only"> (abre em nova aba)</span></a>`;
const resumoDe = n => {
  const texto = n.resumo || n.notas_documentais || '';
  return texto.length > 190 ? texto.slice(0, 187).replace(/\s+\S*$/, '') + '…' : texto;
};
const anoDe = n => n.criacao_data ? n.criacao_data.slice(0, 4) : 'criação não identificada';

function filterNuclei() {
  const query = normalize(byId('search').value);
  const sel = { tribunal: byId('tribunal').value, status: byId('status').value, purpose: byId('purpose').value, support: byId('model').value, degree: byId('degree').value };
  return data.nucleos.filter(n =>
    (!sel.tribunal || n.tribunal_sigla === sel.tribunal) &&
    (!sel.status || n.situacao === sel.status) &&
    (!sel.purpose || n.finalidade === sel.purpose) &&
    (!sel.support || n.apoio === sel.support) &&
    (!sel.degree || n.grau === sel.degree) &&
    (!query || normalize([n.nome, n.identificacao, n.finalidade, n.resumo, n.ramo_direito, n.tribunal_sigla, n.uf].join(' ')).includes(query)));
}

function opcoes(id, valores, rotuloTodos) {
  byId(id).innerHTML = `<option value="">${rotuloTodos}</option>` + valores.map(v => `<option value="${escapeHTML(v)}">${escapeHTML(v)}</option>`).join('');
}
const distintos = campo => [...new Set(data.nucleos.map(n => n[campo]).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR'));

/* --------------------------------------------------------------- panorama */
function renderPanorama() {
  const nuclei = filterNuclei();
  const total = nuclei.length;
  const active = nuclei.filter(n => n.situacao === 'Ativo').length;
  const inactive = nuclei.filter(n => n.situacao === 'Inativo').length;
  const pending = total - active - inactive;
  const revoked = nuclei.filter(n => n.criacao_revogada_sem_operacao).length;
  const hasFilters = ['search', 'tribunal', 'status', 'purpose', 'model', 'degree'].some(id => byId(id).value);
  byId('results').textContent = `${plural(total, 'registro encontrado', 'registros encontrados')} de ${data.nucleos.length}${hasFilters ? ' · gráficos e fichas refletem os filtros' : ''}.`;
  byId('chart-total').textContent = total;
  byId('active-count').textContent = active;
  byId('inactive-count').textContent = inactive;
  byId('pending-count').textContent = pending;
  byId('pending-row').hidden = pending === 0;
  const pA = total ? active / total * 100 : 0;
  const pI = total ? inactive / total * 100 : 0;
  byId('donut').style.background = total ? `conic-gradient(var(--red) 0 ${pA}%, #b8b8be ${pA}% ${pA + pI}%, #e3d9c6 ${pA + pI}% 100%)` : '#ededf0';
  byId('donut').setAttribute('aria-label', `${total} registros na seleção: ${active} ativos, ${inactive} inativos${pending ? ` e ${pending} com situação a confirmar` : ''}.`);
  byId('status-note').textContent = revoked ? `${plural(revoked, 'registro com criação revogada', 'registros com criação revogada')}, sem operação comprovada.` : inactive ? 'Os inativos integram o histórico normativo. Consulte as condições de encerramento nas fichas.' : total ? 'Situação conforme a documentação disponível.' : 'Nenhum núcleo corresponde à seleção.';

  const siglas = data.tribunais.map(t => t.sigla).filter(s => data.nucleos.some(n => n.tribunal_sigla === s));
  const counts = siglas.map(s => nuclei.filter(n => n.tribunal_sigla === s).length);
  const max = Math.max(1, ...counts);
  byId('bars').innerHTML = siglas.map((label, i) => `<div class="bar-row"><span>${escapeHTML(label)}</span><div class="bar-track" aria-hidden="true"><span class="bar-fill" style="width:${counts[i] / max * 100}%"></span></div><strong>${counts[i]}</strong></div>`).join('');

  byId('nuclei-grid').innerHTML = nuclei.slice(0, visibleLimit).map(n => `<article class="nucleus-card"><div class="card-top">${badge(n)}<span class="card-model">${escapeHTML(n.tribunal_sigla)} · ${escapeHTML(n.grau)}${n.apoio === 'Sim' ? ' · Apoio' : ''}</span></div><h3>${escapeHTML(n.nome)}</h3><p class="purpose">${escapeHTML(n.finalidade)}</p><p class="card-summary">${escapeHTML(resumoDe(n))}</p>${n.criacao_revogada_sem_operacao ? '<p class="historical-tag">Criação revogada</p>' : ''}<div class="card-bottom"><span>${escapeHTML(n.abrangencia)} · ${escapeHTML(anoDe(n))}</span><a href="#nucleo/${escapeHTML(n.slug)}" aria-label="Ver ficha de ${escapeHTML(n.nome)}">Ver ficha</a></div></article>`).join('');
  byId('empty').hidden = total > 0;
  byId('more-nuclei').hidden = visibleLimit >= total;
  byId('more-nuclei').textContent = `Mostrar mais ${Math.min(12, total - visibleLimit)} registros`;
  byId('visible-count').textContent = total ? `${Math.min(visibleLimit, total)} de ${total} fichas exibidas` : '';
}

/* ------------------------------------------------------- conteúdo estável */
function renderStaticContent() {
  const comNucleos = data.tribunais.filter(t => data.nucleos.some(n => n.tribunal_sigla === t.sigla));
  const siglas = comNucleos.map(t => t.sigla);
  const total = data.nucleos.length;
  byId('metric-total').textContent = total;
  byId('metric-active').textContent = data.nucleos.filter(n => n.situacao === 'Ativo').length;
  byId('metric-inactive').textContent = data.nucleos.filter(n => n.situacao === 'Inativo').length;
  byId('metric-courts').textContent = siglas.length;
  const cobertura = siglas.join(' · ');
  byId('hero-coverage').textContent = cobertura;
  byId('edition-coverage').textContent = `Tribunais mapeados: ${cobertura}`;
  byId('criteria-count').textContent = `Termos e classificações que ajudam a compreender os ${total} registros mapeados.`;
  byId('criteria-scope').textContent = `Cobertura atual: ${plural(siglas.length, 'tribunal', 'tribunais')}. O mapeamento segue em expansão.`;
  const pendentes = data.nucleos.filter(n => n.validacao !== 'validado').length;
  byId('validation-note').textContent = pendentes ? `${pendentes} de ${total} registros ainda aguardam validação pela equipe do Observatório. A situação de cada ficha é indicada no seu rodapé.` : 'Todos os registros foram validados pela equipe do Observatório.';
  const revogados = data.nucleos.filter(n => n.criacao_revogada_sem_operacao).length;
  byId('scope-update').textContent = `O panorama reúne núcleos ativos e registros históricos.${revogados ? ` ${revogados} registros tiveram a criação revogada; a documentação reunida não comprova que chegaram a funcionar.` : ''}`;

  opcoes('tribunal', siglas, 'Todos');
  opcoes('purpose', distintos('finalidade'), 'Todas');
  opcoes('degree', distintos('grau'), 'Todos');
  opcoes('status', distintos('situacao'), 'Todas');

  const marcosDe = [...new Set(data.marcos.map(m => m.tribunal_sigla).filter(Boolean))];
  byId('timeline-scope').innerHTML = `Criação, reorganização e encerramento.<br>Marcos registrados: ${escapeHTML(marcosDe.join(', ') || 'nenhum')}.`;
  byId('timeline').innerHTML = data.marcos.map(t => `<article class="timeline-item ${t.encerramento ? 'extinction' : ''}"><time datetime="${escapeHTML(t.data)}">${escapeHTML(t.data_texto)}</time><h3>${escapeHTML(t.titulo)}</h3><p>${escapeHTML(t.evento)}</p></article>`).join('');
  byId('criteria-list').innerHTML = data.criterios.map((c, i) => `<details ${i === 0 ? 'open' : ''}><summary>${escapeHTML(c.nome)}</summary><p>${escapeHTML(c.descricao)}</p></details>`).join('');
  const reference = a => `<article class="reference"><span class="doc-icon" aria-hidden="true">FONTE</span><div>${externalLink(a)}<p>${escapeHTML(a.descricao)}</p><small>${escapeHTML(a.instituicao)} · Fonte oficial</small></div></article>`;
  byId('references-list').innerHTML = data.atos.slice(0, 8).map(reference).join('');
  byId('references-extra').innerHTML = data.atos.slice(8).map(reference).join('');
  byId('more-references').hidden = data.atos.length <= 8;
  byId('more-references-label').textContent = `Ver as demais referências (${Math.max(0, data.atos.length - 8)})`;
}

/* ------------------------------------------------------------------ ficha */
function renderDetail(n) {
  const facts = [['Tribunal', n.uf ? `${n.tribunal_sigla} · ${n.uf}` : n.tribunal_sigla], ['Situação', n.situacao], ['Criação — vigência', n.criacao_texto], ['Grau de jurisdição', n.grau], ['Autonomia organizacional', n.autonomo], ['Função de apoio', n.apoio], ['Abrangência', n.abrangencia], ['Consensualidade', n.consensualidade], ['Ramo do Direito', n.ramo_direito]];
  if (n.situacao === 'Inativo') facts.push(['Extinção / revogação — efeitos', n.extincao_texto]);
  if (n.unidades_cnj.length) facts.push([n.unidades_cnj.length === 1 ? 'Código da unidade no CNJ' : 'Códigos das unidades no CNJ', n.unidades_cnj.join(', ')]);
  const cautions = n.ressalvas.length ? `<p class="detail-caution">Exigem leitura das ressalvas: ${escapeHTML(n.ressalvas.join(', '))}.</p>` : '';
  const atos = n.atos.map(id => data.atos.find(a => a.id === id)).filter(Boolean);
  const editorial = n.validacao === 'validado' ? 'Registro validado pela equipe' : 'Registro em validação pela equipe';
  const verificado = n.verificado_em ? ` · Última revisão documental em ${dataBR(n.verificado_em)}` : '';
  byId('dialog-label').textContent = `FICHA DO NÚCLEO · ${n.tribunal_sigla}`;
  byId('detail-content').innerHTML = `${badge(n)}<h2 id="detail-title">${escapeHTML(n.nome)}</h2><p class="detail-purpose">${escapeHTML(n.finalidade)}</p>${n.identificacao !== n.nome ? `<p class="full-identification">${escapeHTML(n.identificacao)}</p>` : ''}${n.criacao_revogada_sem_operacao ? '<p class="revocation-note">Registro histórico de criação normativa revogada. O início efetivo do funcionamento não foi comprovado na documentação reunida.</p>' : ''}<dl class="detail-facts">${facts.filter(f => f[1]).map(([label, value]) => `<div><dt>${label}</dt><dd>${escapeHTML(value)}</dd></div>`).join('')}</dl><div class="detail-text">${n.descricao.map(p => `<p>${escapeHTML(p)}</p>`).join('')}</div>${n.notas_documentais ? `<details class="documentary-notes" ${n.descricao.length ? '' : 'open'}><summary>Fundamentos e ressalvas documentais</summary><p>${escapeHTML(n.notas_documentais)}</p>${cautions}</details>` : ''}<section class="detail-references"><h3>Documentos oficiais relacionados</h3>${atos.length ? atos.map(externalLink).join('') : '<p>Os atos deste núcleo ainda não foram vinculados à ficha.</p>'}</section><p class="detail-footnote">${escapeHTML(editorial + verificado)}</p>`;
  if (!dialog.open) dialog.showModal();
  document.body.classList.add('dialog-open');
  dialog.scrollTop = 0;
  byId('close-dialog').focus();
  document.title = `${n.nome} · ${n.tribunal_sigla} · ${TITULO}`;
}

function route() {
  const slug = location.hash.startsWith('#nucleo/') ? decodeURIComponent(location.hash.slice(8)) : null;
  const nucleus = data.nucleos.find(n => n.slug === slug);
  if (nucleus) renderDetail(nucleus);
  else if (dialog.open) dialog.close();
}

/* ---------------------------------------------------------------- eventos */
function resetPage() { visibleLimit = 12; renderPanorama(); }
function ligarEventos() {
  form.addEventListener('input', resetPage);
  form.addEventListener('change', resetPage);
  form.addEventListener('submit', e => e.preventDefault());
  form.addEventListener('reset', () => setTimeout(resetPage, 0));
  byId('more-nuclei').addEventListener('click', () => { visibleLimit += 12; renderPanorama(); });
  byId('clear-empty').addEventListener('click', () => form.reset());
  byId('close-dialog').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) {
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.close();
    }
  });
  dialog.addEventListener('close', () => {
    document.body.classList.remove('dialog-open');
    if (location.hash.startsWith('#nucleo/')) history.replaceState(null, '', '#nucleos');
    document.title = TITULO;
  });
  window.addEventListener('hashchange', route);
}

const toggle = document.querySelector('.menu-toggle');
toggle.addEventListener('click', () => {
  const open = toggle.getAttribute('aria-expanded') !== 'true';
  toggle.setAttribute('aria-expanded', String(open));
  byId('navigation').classList.toggle('open', open);
});
byId('navigation').addEventListener('click', e => {
  if (e.target.closest('a')) { toggle.setAttribute('aria-expanded', 'false'); byId('navigation').classList.remove('open'); }
});

carregarDados().then(base => {
  data = base;
  renderStaticContent();
  ligarEventos();
  renderPanorama();
  route();
  byId('load-status').hidden = true;
}).catch(erro => {
  console.error(erro);
  byId('load-status').textContent = 'Não foi possível carregar os dados do Observatório. Tente novamente em alguns instantes.';
  byId('load-status').classList.add('load-error');
});
