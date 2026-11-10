# AuditPDF — orientações de Design System

Este documento traduz a identidade visual oficial para uma proposta de interface. Quando houver conflito, prevalecem o guia oficial de identidade e as restrições de preservação funcional do `SKILL.md`.

## Direção visual

- Desktop SaaS profissional, claro, sóbrio e orientado à produtividade documental.
- Combinar a clareza de um workspace profissional com a simplicidade de um painel SaaS.
- Priorizar hierarquia, alinhamento, legibilidade, densidade equilibrada e estados operacionais claros.
- Evitar excesso de cards, bordas, sombras, cores, ícones decorativos e grandes áreas vazias sem função.
- Manter a identidade institucional reconhecível; modernizar organização e acabamento, não a marca.

## Hierarquia de layout proposta

A tela enviada sugere quatro regiões funcionais. Confirmar no código antes de reorganizar:

1. **Navegação primária:** ícones/atalhos globais e identidade do AuditPDF.
2. **Painel de processos:** processos em análise e ações associadas.
3. **Área de trabalho:** biblioteca, busca, alternância de visualização, importação e conteúdo do documento.
4. **Painel de ferramentas:** OCR, transcrição com IA e estado do sistema.

Regras:

- Não remover regiões nem transferir funções para menus ocultos sem comprovar que o acesso e os fluxos continuam equivalentes.
- Permitir recolher/redimensionar painéis somente se isso melhorar o uso sem perder funções; manter affordance clara para reabrir.
- Usar layouts Qt e políticas de tamanho; evitar posições absolutas/fixas.
- Definir tamanhos mínimos e comportamento quando a janela fica estreita.
- A região central deve receber a prioridade de espaço, sem tornar controles laterais ilegíveis.

## Tokens de interface sugeridos

Centralizar estes valores no mecanismo de tema já existente. Os números abaixo são ponto de partida, não exigência do guia; validar com screenshots e escala/DPI:

| Token | Ponto de partida |
|---|---:|
| `space-1` | 4 px |
| `space-2` | 8 px |
| `space-3` | 12 px |
| `space-4` | 16 px |
| `space-5` | 20 px |
| `space-6` | 24 px |
| `radius-sm` | 6 px |
| `radius-md` | 8 px |
| `radius-lg` | 12 px |
| `border-width` | 1 px |

Tipografia: definir tokens distintos para título de janela/seção, título de card, corpo, legenda, botão e texto compacto. Não fixar tamanho antes de testar DPI, acessibilidade e densidade real de conteúdo.

## Componentes que devem ser inventariados e padronizados

- Janela principal e cabeçalho.
- Sidebar de navegação.
- Painel/lista de processos.
- Campo de pesquisa global e filtros.
- Controles da biblioteca e grade/lista.
- Área de arrastar/soltar e botões de seleção de arquivo/pasta.
- Cards/atalhos de OCR e transcrição.
- Status offline e indicador de memória.
- Barras de progresso, mensagens de sucesso/erro/aviso.
- Diálogos, menus de contexto, tooltips e notificações.
- Estados vazios, carregando, processando, concluído, falha e desabilitado.

Não criar componentes fictícios para funções que não existam. O inventário deve refletir a aplicação real.

## Estados e interação

Todo controle interativo deve ter, quando aplicável:

- normal;
- hover;
- pressed;
- keyboard focus visível;
- selected/checked;
- disabled;
- loading/busy;
- success, warning e error.

As mudanças de estado devem acompanhar o estado real do backend/worker. Não simular progresso nem conclusão.

## Boas práticas Qt/QSS

- Preferir layouts (`QVBoxLayout`, `QHBoxLayout`, `QGridLayout`, `QFormLayout`), size policies e stretch factors.
- Usar `QSplitter` apenas quando redimensionamento pelo usuário fizer sentido para o fluxo.
- Centralizar QSS e tokens; evitar estilos inline ou `setStyleSheet` dispersos sem justificativa.
- Usar seletores específicos e object names estáveis, sem criar dependência frágil de hierarquia interna de widgets.
- Verificar limitações de estilização de cada widget Qt; se QSS não atender a um comportamento, usar subclass/custom painting de forma localizada e testada.
- Preservar modelos e delegates para listas/tabelas grandes; não substituir model/view por centenas de widgets sem medir custo.
- Manter eventos longos em workers/threads existentes e atualizar UI por sinais/slots de forma segura.
- Preservar tab order, shortcuts, acessibilidade textual e foco por teclado.

## Critérios de qualidade visual

- Hierarquia de leitura clara em até poucos segundos.
- Títulos, descrições e ações não competem entre si.
- Espaçamentos consistentes e alinhamentos coerentes.
- Texto não corta, não sobrepõe e não fica ilegível com fontes/escala do sistema.
- Contraste adequado em textos, ícones, bordas e estados.
- Ícones coerentes entre si, com significado reconhecível.
- Interface funcional em estados vazios e com conteúdo real (nomes longos, muitos itens, mensagens extensas).
- Sem dependência de recursos remotos; tudo deve funcionar offline.
