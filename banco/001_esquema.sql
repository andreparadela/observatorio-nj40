-- Observatório dos Núcleos de Justiça 4.0
-- Esquema do banco de dados (PostgreSQL 15+ / Supabase)
-- Execução única, em banco vazio. Os dados entram pelo arquivo banco/002_carga_inicial.sql,
-- gerado por scripts/importar.py.

begin;

-- ---------------------------------------------------------------------------
-- Tribunais
-- ---------------------------------------------------------------------------
create table tribunais (
  sigla        text primary key,
  nome         text,
  ramo         text check (ramo in ('Estadual','Federal','Trabalho','Eleitoral','Militar','Superior','Conselho')),
  uf           text,
  regiao       text,
  porte        text,
  criado_em    timestamptz not null default now()
);

-- ---------------------------------------------------------------------------
-- Núcleos (a ficha)
-- Datas: o texto original é sempre preservado; a data estruturada só é
-- preenchida quando o texto é uma data inequívoca.
-- ---------------------------------------------------------------------------
create table nucleos (
  id                 text primary key,
  slug               text not null unique check (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  tribunal_sigla     text not null references tribunais(sigla),
  uf                 text,
  nome               text not null,
  identificacao      text not null,
  situacao           text not null check (situacao in ('Ativo','Inativo','A confirmar')),
  grau               text not null check (grau in ('1º grau','2º grau','1º e 2º graus','Não se aplica','Não identificado')),
  finalidade         text,
  ramo_direito       text,
  apoio              text,
  autonomo           text,
  abrangencia        text,
  consensualidade    text,
  criacao_texto      text,
  criacao_data       date,
  extincao_texto     text,
  extincao_data      date,
  resumo             text,
  descricao          text[] not null default '{}',
  notas_documentais  text,
  ressalvas          text[] not null default '{}',
  criacao_revogada_sem_operacao boolean not null default false,
  -- controle editorial
  validacao          text not null default 'pendente' check (validacao in ('pendente','validado')),
  validado_por       text,
  verificado_em      date,
  origem             text,
  criado_em          timestamptz not null default now(),
  atualizado_em      timestamptz not null default now()
);
create index nucleos_tribunal_idx on nucleos (tribunal_sigla);
create index nucleos_situacao_idx on nucleos (situacao);

-- Códigos de unidade no CNJ. Um núcleo do Observatório pode reunir várias
-- unidades cadastradas no CNJ (caso das turmas recursais do TRF1); o vínculo
-- fica explícito aqui, e não escondido na contagem.
create table nucleo_unidade_cnj (
  nucleo_id   text not null references nucleos(id) on delete cascade,
  codigo      text not null,
  denominacao text,
  observacao  text,
  primary key (nucleo_id, codigo)
);

-- ---------------------------------------------------------------------------
-- Atos e documentos oficiais
-- ---------------------------------------------------------------------------
create table atos (
  id              text primary key,
  tribunal_sigla  text references tribunais(sigla),
  instituicao     text not null,
  rotulo          text not null,
  tipo            text,
  numero          text,
  data_ato        date,
  url             text not null check (url ~ '^https?://'),
  descricao       text,
  -- cópia arquivada (preenchida pela coleta)
  arquivo_caminho text,
  arquivo_sha256  text,
  arquivado_em    timestamptz,
  -- verificação automática do link
  link_status     integer,
  link_verificado_em timestamptz,
  validacao       text not null default 'pendente' check (validacao in ('pendente','validado')),
  origem          text,
  criado_em       timestamptz not null default now(),
  atualizado_em   timestamptz not null default now()
);
create index atos_tribunal_idx on atos (tribunal_sigla);
create index atos_data_idx on atos (data_ato);

-- Vínculo entre ato e núcleo, com o efeito do ato sobre o núcleo.
create table nucleo_ato (
  nucleo_id  text not null references nucleos(id) on delete cascade,
  ato_id     text not null references atos(id) on delete cascade,
  efeito     text not null default 'referencia'
             check (efeito in ('referencia','cria','instala','altera','designa','suspende','extingue','revoga')),
  ordem      integer not null default 0,
  observacao text,
  primary key (nucleo_id, ato_id, efeito)
);
create index nucleo_ato_ato_idx on nucleo_ato (ato_id);

-- ---------------------------------------------------------------------------
-- Conteúdo editorial do site
-- ---------------------------------------------------------------------------
create table marcos (
  id             bigint generated always as identity primary key,
  tribunal_sigla text references tribunais(sigla),
  data           date not null,
  data_texto     text not null,
  titulo         text not null,
  evento         text not null,
  encerramento   boolean not null default false
);

create table criterios (
  id        bigint generated always as identity primary key,
  ordem     integer not null,
  nome      text not null,
  descricao text not null
);

-- ---------------------------------------------------------------------------
-- Monitoramento
-- ---------------------------------------------------------------------------
create table fontes (
  id             bigint generated always as identity primary key,
  tribunal_sigla text references tribunais(sigla),
  nome           text not null,
  url            text not null,
  tipo           text not null check (tipo in ('portal_atos','diario','pagina','api')),
  ativo          boolean not null default true,
  ultima_coleta_em timestamptz,
  ultimo_hash    text
);

create table coletas (
  id           bigint generated always as identity primary key,
  fonte_id     bigint references fontes(id),
  rotina       text not null,
  iniciada_em  timestamptz not null default now(),
  concluida_em timestamptz,
  resultado    text check (resultado in ('ok','sem_novidade','erro')),
  achados      integer not null default 0,
  detalhe      text
);

-- Tudo o que os robôs encontram entra aqui e só chega às tabelas públicas
-- depois de decisão humana.
create table fila_revisao (
  id            bigint generated always as identity primary key,
  coleta_id     bigint references coletas(id),
  tribunal_sigla text references tribunais(sigla),
  tipo          text not null check (tipo in ('ato_novo','nucleo_novo','alteracao','link_quebrado','divergencia')),
  titulo        text not null,
  url           text,
  proposta      jsonb not null default '{}',
  situacao      text not null default 'pendente' check (situacao in ('pendente','aprovado','rejeitado')),
  decidido_por  text,
  decidido_em   timestamptz,
  motivo        text,
  criado_em     timestamptz not null default now()
);
create index fila_revisao_situacao_idx on fila_revisao (situacao);

-- Indicadores de funcionamento (ex.: DataJud), por núcleo e mês.
create table estatisticas (
  nucleo_id   text not null references nucleos(id) on delete cascade,
  mes         date not null check (extract(day from mes) = 1),
  indicador   text not null,
  valor       numeric not null,
  fonte       text not null,
  coletado_em timestamptz not null default now(),
  primary key (nucleo_id, mes, indicador)
);

-- ---------------------------------------------------------------------------
-- Histórico: toda alteração em núcleos e atos fica registrada.
-- ---------------------------------------------------------------------------
create table historico (
  id          bigint generated always as identity primary key,
  tabela      text not null,
  registro_id text not null,
  operacao    text not null,
  antes       jsonb,
  depois      jsonb,
  autor       text not null default current_user,
  feito_em    timestamptz not null default now()
);
create index historico_registro_idx on historico (tabela, registro_id);

create function registrar_historico() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  if tg_op = 'UPDATE' then
    new.atualizado_em := now();
    insert into historico (tabela, registro_id, operacao, antes, depois)
    values (tg_table_name, old.id, tg_op, to_jsonb(old), to_jsonb(new));
    return new;
  elsif tg_op = 'DELETE' then
    insert into historico (tabela, registro_id, operacao, antes)
    values (tg_table_name, old.id, tg_op, to_jsonb(old));
    return old;
  end if;
  return new;
end $$;

create trigger nucleos_historico before update or delete on nucleos
  for each row execute function registrar_historico();
create trigger atos_historico before update or delete on atos
  for each row execute function registrar_historico();

-- ---------------------------------------------------------------------------
-- Acesso público: somente leitura, somente tabelas de consulta.
-- A escrita é feita pelas rotinas e pelos revisores com credencial própria
-- (no Supabase, a chave de serviço ignora estas regras).
-- ---------------------------------------------------------------------------
alter table tribunais    enable row level security;
alter table nucleos      enable row level security;
alter table atos         enable row level security;
alter table nucleo_ato   enable row level security;
alter table nucleo_unidade_cnj enable row level security;
alter table marcos       enable row level security;
alter table criterios    enable row level security;
alter table estatisticas enable row level security;
alter table fontes       enable row level security;
alter table coletas      enable row level security;
alter table fila_revisao enable row level security;
alter table historico    enable row level security;

create policy leitura_publica on tribunais    for select using (true);
create policy leitura_publica on nucleos      for select using (true);
create policy leitura_publica on atos         for select using (true);
create policy leitura_publica on nucleo_ato   for select using (true);
create policy leitura_publica on nucleo_unidade_cnj for select using (true);
create policy leitura_publica on marcos      for select using (true);
create policy leitura_publica on criterios    for select using (true);
create policy leitura_publica on estatisticas for select using (true);
-- fontes, coletas, fila_revisao e historico: sem política = sem acesso público.

-- Permissão de leitura para a API pública do Supabase (papéis anon e authenticated).
-- Só SELECT, e só nas tabelas de consulta. Fora do Supabase, o bloco é ignorado.
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    grant usage on schema public to anon, authenticated;
    grant select on tribunais, nucleos, nucleo_unidade_cnj, atos, nucleo_ato,
                    marcos, criterios, estatisticas to anon, authenticated;
  end if;
end $$;

commit;
