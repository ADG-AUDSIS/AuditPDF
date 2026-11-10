# AuditPDF — checklist de aceite da refatoração visual

## Preservação funcional

- [ ] Nome AuditPDF e logo original permanecem inalterados.
- [ ] Biblioteca continua acessível e mantém as operações anteriores.
- [ ] Pesquisa e filtros continuam retornando os mesmos resultados.
- [ ] Alternância de grade/lista continua funcional, se existente.
- [ ] Adicionar e remover processos mantém o comportamento anterior.
- [ ] Seleção/importação de arquivo continua aceitando os mesmos formatos.
- [ ] Processamento de pasta mantém o comportamento anterior.
- [ ] OCR mantém motor, parâmetros, resultado e tratamento de erros.
- [ ] Transcrição IA mantém modelos, parâmetros e saídas.
- [ ] Criação/abertura de PDF mantém o comportamento anterior.
- [ ] Status offline e uso de memória continuam refletindo valores reais.
- [ ] Atalhos, menus de contexto, drag-and-drop e diálogos continuam funcionando.
- [ ] Nenhuma operação longa passou a bloquear a thread da UI.
- [ ] Nenhum recurso remoto ou serviço de rede foi introduzido.

## Identidade visual

- [ ] Barlow Semi Condensed aplicada à tipografia principal.
- [ ] Hepta Slab reservada a destaques/boxes especiais.
- [ ] Paleta oficial usada sem substituições de marca.
- [ ] Contraste e legibilidade validados; estados não dependem apenas de cor.
- [ ] Logo não foi alterada e mantém proporções.
- [ ] Não foram introduzidos gradientes/efeitos incompatíveis com a proposta sóbria.

## Qualidade de interface

- [ ] Layouts Qt, size policies e stretch factors usados em vez de coordenadas absolutas.
- [ ] Não há texto cortado, widgets sobrepostos ou scroll inesperado.
- [ ] Janela mínima e redimensionamento testados.
- [ ] DPI/escala do sistema testados nos ambientes suportados.
- [ ] Nomes de arquivos longos e listas extensas testados.
- [ ] Estados vazio, carregando, processando, concluído, desabilitado e erro verificados.
- [ ] Foco por teclado, tab order e atalhos preservados.
- [ ] Interface permanece utilizável com conteúdo real e mensagens longas.

## Validação técnica

- [ ] Testes existentes executados.
- [ ] Testes relevantes para a UI executados/adicionados.
- [ ] Aplicativo inicia pelo comando documentado.
- [ ] Empacotamento/recursos locais continuam corretos, se aplicável.
- [ ] Funcionamento offline verificado.
- [ ] Screenshots antes/depois comparados em dimensões equivalentes.
- [ ] Limitações e testes não executados explicitamente relatados.
