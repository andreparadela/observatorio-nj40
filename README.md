# Observatório dos Núcleos de Justiça 4.0

Plataforma pública do projeto de pesquisa "Observatório dos Núcleos de Justiça 4.0", vinculado ao grupo de pesquisa "Sistema brasileiro de justiça multiportas: estrutura, características e tendências" (Faculdade Baiana de Direito e Gestão).

O objetivo é mapear os Núcleos de Justiça 4.0 de todos os tribunais brasileiros e acompanhar seus atos e seu funcionamento, com atualização recorrente.

## Como está organizado

| Pasta | Conteúdo |
| --- | --- |
| `site/` | Site público. HTML, CSS e JavaScript sem etapa de compilação. Lê os dados do banco. |
| `banco/` | Esquema do banco (PostgreSQL / Supabase) e carga gerada pelo importador. |
| `scripts/` | Rotinas de importação e, futuramente, de coleta e verificação. |
| `dados/` | Relatório de conciliação entre as bases de origem. |

## Como os dados chegam ao site

1. A equipe mantém o mapeamento (hoje, em planilha).
2. `scripts/importar.py` concilia a planilha com as fichas já publicadas e gera `banco/002_carga_inicial.sql`, `site/dados/base.json` e `dados/relatorio_conciliacao.md`.
3. A carga é executada no banco. O site lê o banco pela API pública, somente leitura.

```
python scripts/importar.py --site dados/origem/nucleos_site_v6.json --planilha "dados/origem/Mapeamento V.3.xlsx" --saida banco/002_carga_inicial.sql --relatorio dados/relatorio_conciliacao.md --json site/dados/base.json
```

Os arquivos de origem (`dados/origem/`) não são versionados.

## Regras editoriais

- Nenhum registro é marcado como validado pela importação. A validação é sempre humana.
- Criação normativa não comprova funcionamento. As fichas distinguem criação, vigência, instalação e extinção.
- A chave em `site/config.js` é a chave pública do banco e só permite leitura. Senhas e chaves de serviço nunca entram neste repositório.

## Situação

Cobertura atual: TJPR e TRF1 a TRF6. Os registros estão em validação pela equipe. Coleta automática de atos e verificação de links ainda não foram implementadas.
