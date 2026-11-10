# AuditPDF — identidade visual oficial

## Fonte de verdade

A referência visual é o arquivo **Guia de uso da identidade visual** fornecido pelo usuário, produzido para a Controladoria Geral do Município (CGM). A página 3 apresenta a paleta e as famílias tipográficas. As páginas 6 e 13 descrevem configurações de texto para documentos; esses tamanhos de documento **não devem ser copiados literalmente para a interface desktop**.

## Paleta oficial

| Cor | HEX | RGB | Aplicação sugerida na UI* |
|---|---|---|---|
| Amarelo | `#D6C841` | `214, 200, 65` | Acento pontual, atenção não crítica e realces selecionados |
| Verde | `#7DCD85` | `125, 205, 133` | Sucesso e estado concluído |
| Pêssego | `#FFAC81` | `255, 172, 129` | Destaques quentes e superfícies suaves |
| Laranja | `#FC814A` | `252, 129, 74` | Ação secundária de destaque ou atenção |
| Azul acinzentado | `#AAB9CF` | `170, 185, 207` | Bordas, divisórias e superfícies de apoio |
| Azul | `#3D5A80` | `61, 90, 128` | Cor institucional de ação, navegação e ícones |
| Azul-marinho escuro | `#293241` | `41, 50, 65` | Texto principal e superfícies de maior contraste |

*As aplicações na última coluna são uma proposta de mapeamento semântico para a interface; o guia define os valores cromáticos, mas não especifica todos esses papéis de UI. Validar contraste e legibilidade em cada uso. Não usar cores claras como texto pequeno sobre branco sem verificar contraste.

### Regras de cor

- Usar somente as sete cores oficiais como cores de identidade. Tons neutros adicionais (por exemplo, branco e cinzas funcionais) podem ser usados para superfícies e legibilidade, desde que não criem uma nova identidade cromática.
- Não aplicar todas as cores com o mesmo peso. A interface deve permanecer sóbria; cores de destaque são exceção, não decoração constante.
- Preferir superfícies claras, texto de alto contraste e bordas discretas.
- Usar verde para comunicar sucesso somente quando o estado real da operação for sucesso.
- Diferenciar atenção, erro e sucesso por texto/ícone além da cor.
- Não aplicar gradientes, brilhos, sombras coloridas fortes ou cores fora da paleta sem autorização.

## Tipografia oficial

| Uso definido pelo guia | Família |
|---|---|
| Títulos e texto corrido | **Barlow Semi Condensed** |
| Destaques e boxes especiais | **Hepta Slab** |

### Regras tipográficas para a aplicação

- Barlow Semi Condensed é a família padrão para a interface: navegação, títulos, labels, botões, campos, listas e texto de apoio.
- Hepta Slab deve ser reservada a destaques/boxes especiais e usada com parcimônia; não substituir a família principal.
- Verificar se os arquivos de fonte estão disponíveis no projeto e se são carregados corretamente no ambiente empacotado. O guia menciona uma pasta “Fontes”, mas os arquivos de fonte não foram incluídos neste pacote de Skill.
- Não substituir silenciosamente por Inter, Hanken Grotesk, Arial ou outra família. Se as fontes estiverem ausentes, registrar a pendência e propor como fornecê-las/licenciá-las.
- O guia define tamanhos para documentos e slides (por exemplo, texto corrido 11 pt e títulos de capa 54/60 pt); esses tamanhos são específicos daqueles templates, não especificações de fonte da UI. Definir tamanhos de interface por hierarquia visual, escala lógica Qt e testes de legibilidade.

## Logo e nome

- Manter o nome **AuditPDF** exatamente como está.
- Reutilizar a logo existente do projeto, sem redesenhar, recolorir, recortar, distorcer ou substituir.
- Preservar proporção, área de respiro e legibilidade.
- Não criar um novo símbolo ou uma versão alternativa da marca.

## Referência visual disponível

O screenshot fornecido pelo usuário mostra a janela desktop atual do AuditPDF. Usá-lo como referência de estado inicial, não como especificação completa de todas as telas ou fluxos.
