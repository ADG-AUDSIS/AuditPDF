# AuditPDF — inventário do projeto (preencher por inspeção)

> O agente deve preencher este documento depois de inspecionar o repositório. Não inventar caminhos, nomes de classes ou comportamentos. Marcar o que não foi possível confirmar como `A VERIFICAR`.

## Ambiente

- Python: A VERIFICAR
- PyQt6: A VERIFICAR
- Versão Qt: A VERIFICAR
- Sistemas operacionais suportados: A VERIFICAR
- Comando para executar: A VERIFICAR
- Comando para testes: A VERIFICAR
- Empacotamento/distribuição: A VERIFICAR
- Diretório de assets/recursos: A VERIFICAR
- Como as fontes são empacotadas: A VERIFICAR

## Arquitetura visual

| Área | Arquivo(s) | Classe(s)/widget(s) | Dependências | Estado |
|---|---|---|---|---|
| Janela principal | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Navegação | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Processos | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Biblioteca | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Busca/filtros | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Upload/drag-and-drop | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| OCR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Transcrição IA | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Status offline/RAM | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Diálogos/notificações | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |

## Serviços que a UI aciona (não refatorar nesta Skill)

| Serviço | Arquivo(s)/classe(s) | Como a UI chama | Worker/thread | Sinais de progresso/erro | Persistência |
|---|---|---|---|---|---|
| OCR/Tesseract | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| NuExtract | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Transcrição IA | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| PDF engine | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Arquivos/biblioteca | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Estado offline/RAM | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |

## Funcionalidades e fluxos a verificar

Para cada linha, registrar o caminho real de execução, resultado esperado, erros possíveis e teste existente.

| Funcionalidade observada/descrita | Presente no código? | Fluxo/arquivos | Teste existente | Observações |
|---|---|---|---|---|
| Abrir/consultar biblioteca | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Pesquisar/filtrar PDF e ferramentas | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Alternar grade/lista | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Adicionar/remover processo | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Selecionar/importar arquivo | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Processar pasta | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Executar OCR | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Executar transcrição com IA | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Criar/abrir novo PDF | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |
| Exibir estado offline e RAM | A VERIFICAR | A VERIFICAR | A VERIFICAR | A VERIFICAR |

## Riscos e dependências

- Operações que bloqueiam a UI se chamadas incorretamente: A VERIFICAR
- Sinais/slots públicos que não podem mudar: A VERIFICAR
- Modelos/delegates compartilhados: A VERIFICAR
- Recursos com paths relativos/empacotamento: A VERIFICAR
- Atalhos de teclado: A VERIFICAR
- Regressões conhecidas: A VERIFICAR
- Telas não incluídas no screenshot inicial: A VERIFICAR

## Registro de baseline

- Commit/branch inicial: A VERIFICAR
- Estado de `git status`: A VERIFICAR
- Testes executados e resultados: A VERIFICAR
- Screenshots/caminhos: A VERIFICAR
- Dimensões da janela e escala DPI: A VERIFICAR
