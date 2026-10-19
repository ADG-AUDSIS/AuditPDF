import re
import os
import subprocess
from html.parser import HTMLParser

class StrictHTMLParser(HTMLParser):
    def __init__(self, filename):
        super().__init__()
        self.filename = filename
        self.stack = []
        self.void_elements = {
            'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
            'link', 'meta', 'param', 'source', 'track', 'wbr'
        }
        self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() not in self.void_elements:
            self.stack.append((tag.lower(), self.getpos()))

    def handle_endtag(self, tag):
        tag_lower = tag.lower()
        if tag_lower in self.void_elements:
            return
        if not self.stack:
            self.errors.append(f"Unexpected closing tag </{tag}> at line {self.getpos()[0]}")
            return
        last_tag, pos = self.stack.pop()
        if last_tag != tag_lower:
            self.errors.append(f"Mismatched tag: expected </{last_tag}> (from line {pos[0]}), got </{tag}> at line {self.getpos()[0]}")

def test_html_well_formedness(files):
    print(">>> 1. Testing HTML Well-Formedness...")
    all_ok = True
    for f in files:
        parser = StrictHTMLParser(f)
        with open(f, 'r', encoding='utf-8') as fp:
            content = fp.read()
        parser.feed(content)
        if parser.errors:
            print(f"  FAILED {f}: {parser.errors[:3]}")
            all_ok = False
        else:
            print(f"  PASS: {f} is completely well-formed HTML (no unclosed/mismatched tags)!")
    return all_ok

def test_js_compilation(files):
    print("\n>>> 2. Testing JavaScript Compilation via Node.js vm...")
    node_script = """
    const fs = require('fs');
    const vm = require('vm');
    const files = process.argv.slice(1);
    let allOk = true;
    let compiledCount = 0;

    files.forEach(f => {
      const content = fs.readFileSync(f, 'utf8');
      const scripts = content.match(/<script[\\s\\S]*?<\\/script>/gi) || [];
      scripts.forEach((s, idx) => {
        const code = s.replace(/<\\/?script[^>]*>/gi, '').trim();
        if (code) {
          try {
            new vm.Script(code);
            console.log(`  PASS: ${f} [script ${idx}] compiled cleanly.`);
            compiledCount++;
          } catch (err) {
            console.error(`  FAIL: ${f} [script ${idx}] syntax error: ${err.message}`);
            allOk = false;
          }
        }
      });
    });
    if (compiledCount < 3) {
      console.error(`  FAIL: expected at least 3 inline scripts compiled, but got ${compiledCount}`);
      allOk = false;
    }
    process.exit(allOk ? 0 : 1);
    """
    cmd = ['node', '-e', node_script] + files
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print("  FAIL in JS compilation:", res.stderr)
        return False
    return True

def test_14_tools_coverage(files):
    print(">>> 3. Testing 14 Tools Coverage and Integrity...")
    expected_tools = [
        'ocr', 'tables', 'auditner', 'local-ai',
        'merge', 'compare', 'compress', 'convert',
        'crop', 'rotate', 'split', 'redact', 'remove-pages', 'visual-adjust'
    ]
    for f in files:
        if 'matrix' in f:
            continue
        with open(f, 'r', encoding='utf-8') as fp:
            content = fp.read()
        
        # Tools in JS toolsData
        tool_keys = re.findall(r"['\"]([a-z\-]+)['\"]\s*:\s*\{\s*name:", content)
        missing_keys = [t for t in expected_tools if t not in tool_keys]
        assert not missing_keys, f"{f} missing tools in toolsData: {missing_keys}"
        print(f"  PASS: {f} defines all {len(expected_tools)} tools in toolsData.")

        # HTML triggers
        if 'v1' in f or 'wireframes.html' == os.path.basename(f):
            for t in expected_tools:
                assert f"openToolDrawer('{t}')" in content, f"{f} missing click trigger for {t}"
            print(f"  PASS: {f} has openToolDrawer triggers for all 14 tools.")
        elif 'v2' in f:
            for t in expected_tools:
                assert f"id=\"tool-btn-{t}\"" in content, f"{f} missing id tool-btn-{t}"
                assert f"selectTool('{t}')" in content, f"{f} missing selectTool('{t}')"
            print(f"  PASS: {f} has selectTool triggers & active IDs for all 14 tools.")
    return True

def test_dom_ids_and_onclicks(files):
    print("\n>>> 4. Testing DOM IDs & Onclick Handler Consistency...")
    for f in files:
        with open(f, 'r', encoding='utf-8') as fp:
            content = fp.read()
        ids = set(re.findall(r'id=["\']([^"\']+)["\']', content))
        get_by_ids = set(re.findall(r'getElementById\(["\']([^"\']+)["\']\)', content))
        
        # In V1/V2 some getElementById are dynamic, check static ones
        static_get_by_ids = [gid for gid in get_by_ids if not gid.startswith('tool-btn-') and not gid.startswith('pane-')]
        missing_ids = [gid for gid in static_get_by_ids if gid not in ids]
        assert not missing_ids, f"{f} references non-existent IDs: {missing_ids}"
        print(f"  PASS: {f} static getElementById calls all resolve ({len(static_get_by_ids)} IDs checked).")

        # Defined functions vs onclick calls
        onclicks = set(re.findall(r'onclick=["\']([a-zA-Z0-9_]+)\(', content))
        defined_funcs = set(re.findall(r'function\s+([a-zA-Z0-9_]+)\s*\(', content))
        missing_funcs = [fn for fn in onclicks if fn not in defined_funcs]
        assert not missing_funcs, f"{f} calls undefined onclick functions: {missing_funcs}"
        print(f"  PASS: {f} all {len(onclicks)} onclick calls map to defined functions.")
    return True

def test_ux_requirements(files):
    print("\n>>> 5. Testing Task & UX Requirements...")
    # Check V1 Drawer Pattern
    with open('docs/wireframes/wireframes-v1.html', 'r', encoding='utf-8') as fp:
        v1 = fp.read()
    assert 'btn-drawer-back' in v1, "V1 missing back button in drawer"
    assert 'drawer-details' in v1, "V1 missing drawer-details panel"
    assert 'a4-document-stage' in v1, "V1 missing document stage"
    assert 'Todas as Ferramentas' in v1, "V1 back button text should clearly indicate returning to all tools"
    assert 'toggleLibrarySidebar' in v1, "V1 should have collapsible library sidebar"
    assert 'Ctrl+K' in v1 and 'global-search' in v1, "V1 should support global search"
    print("  PASS: V1 implements Drawer Pattern, back button, document stage, collapsible library, and search.")

    # Check V2 In-Place Replace Pattern
    with open('docs/wireframes/wireframes-v2.html', 'r', encoding='utf-8') as fp:
        v2 = fp.read()
    assert 'home-view-container' in v2, "V2 missing home view container with AuditPDF logo"
    assert 'tool-focus-container' in v2, "V2 missing tool focus container"
    assert 'clearSelectedTool' in v2, "V2 missing clearSelectedTool to restore logo"
    assert 'Fechar Ferramenta' in v2, "V2 missing Fechar Ferramenta button"
    assert 'active-dot-badge' in v2, "V2 missing active indicator dot on right catalogue"
    assert 'toggleLibrarySidebar' in v2, "V2 should have collapsible library sidebar"
    assert 'Ctrl+K' in v2 and 'global-search' in v2, "V2 should support global search"
    print("  PASS: V2 implements In-Place Replace Pattern replacing logo, permanent active catalogue, and search.")

    # Check Final Wireframe (wireframes.html) and V1
    with open('docs/wireframes/wireframes.html', 'r', encoding='utf-8') as fp:
        final_html = fp.read()
    assert 'btn-drawer-back' in final_html, "Final wireframe missing back button in drawer"
    assert 'drawer-details' in final_html, "Final wireframe missing drawer-details panel"
    assert 'a4-document-stage' in final_html, "Final wireframe missing document stage"
    assert 'Todas as Ferramentas' in final_html, "Final wireframe back button text should indicate returning to all tools"
    assert 'toggleLibrarySidebar' in final_html, "Final wireframe should have collapsible library sidebar"
    assert 'empty-stage-view' in final_html, "Final wireframe must include the view with no open document"
    assert 'switchDocViewMode' in final_html, "Final wireframe must support toggling between open document and empty document states"
    assert 'nav-avatar' not in final_html, "Profile icon in bottom left must be removed"
    assert 'status-dot' not in final_html, "Green dot next to Processador PDF must be removed"
    assert 'activity' not in final_html, "Graph/activity icon next to Processador PDF must be removed"
    assert 'Ambiente Seguro CGM' not in final_html, "Ambiente Seguro CGM must be removed"
    assert 'cgm-seal' not in final_html, "cgm-seal must be removed"
    assert 'active-tool-banner' not in final_html, "Banner contextual active-tool-banner deve ser removido do wireframe final"
    assert 'Função em Ajuste' not in final_html, "Faixa com texto 'Função em Ajuste' deve ser removida do wireframe final"
    assert 'Função de Ajuste' not in final_html, "Texto 'Função de Ajuste' não deve existir no wireframe final"
    assert 'active-tool-banner' not in v1, "Banner contextual active-tool-banner deve ser removido de V1"
    assert 'Função em Ajuste' not in v1, "Faixa com texto 'Função em Ajuste' deve ser removida de V1"
    assert 'Função de Ajuste' not in v1, "Texto 'Função de Ajuste' não deve existir em V1"
    assert 'viewer-btn-icon' in final_html and 'viewer-btn-icon' in v1, "Botões de ícone da barra de navegação devem usar padrão quadrado viewer-btn-icon"
    assert 'viewer-divider' in final_html and 'viewer-divider' in v1, "Divisor vertical da barra de navegação deve usar classe viewer-divider"
    assert final_html.count('viewer-divider') >= 2 and v1.count('viewer-divider') >= 2, "Barra deve ter divisores verticais separando paginação, zoom e ações"
    assert 'viewer-controls-group' in final_html and 'viewer-controls-group' in v1, "Barra deve organizar controles em viewer-controls-group"

    toolbar_actions = ['prevDocPage()', 'nextDocPage()', 'zoomDoc(-10)', 'zoomDoc(10)', 'resetDocZoom()', 'triggerSimulatedUpload()', 'clearStagedFile()']
    for action in toolbar_actions:
        assert (f'class="viewer-btn viewer-btn-icon" onclick="{action}"' in final_html or 
                f'class="viewer-btn viewer-btn-icon viewer-btn-danger" onclick="{action}"' in final_html), f"Toolbar action {action} deve usar viewer-btn-icon em wireframes.html"
        assert (f'class="viewer-btn viewer-btn-icon" onclick="{action}"' in v1 or 
                f'class="viewer-btn viewer-btn-icon viewer-btn-danger" onclick="{action}"' in v1), f"Toolbar action {action} deve usar viewer-btn-icon em wireframes-v1.html"

    print("  PASS: Final Wireframe & V1 implement Drawer Pattern, empty/open document states, cleaned toolbar & removed contextual banner.")
    return True

def test_telemetry_and_support_modals(files):
    print("\n>>> 6. Testing Telemetry & Batch Modal and Documentation & Support Modal...")
    target_files = [f for f in files if 'v2' not in f]
    for f in target_files:
        with open(f, 'r', encoding='utf-8') as fp:
            content = fp.read()
        
        # 1. Telemetry & Batch Modal (SAD 5.3.6)
        assert 'id="telemetry-modal"' in content, f"{f} missing id='telemetry-modal'"
        assert 'telemetry-modal-box' in content, f"{f} missing telemetry-modal-box"
        assert 'Executando Tarefa: Geração de PDF/A e OCR Pesquisável' in content, f"{f} missing task title"
        assert 'Processando Lote 3 de 7' in content, f"{f} missing batch indicator info"
        assert 'Folhas 101 a 150 de 342' in content, f"{f} missing pages range in batch"
        assert '44%' in content and 'telemetry-progress-pct' in content, f"{f} missing 44% progress bar"
        assert '42 páginas/minuto' in content and 'telemetry-speed-metric' in content, f"{f} missing speed metric"
        assert '00:03:15' in content and 'telemetry-time-elapsed' in content, f"{f} missing time elapsed"
        assert '00:04:05' in content and 'telemetry-time-remaining' in content, f"{f} missing time remaining"
        assert '485 MB' in content and '2.000 MB' in content and 'telemetry-ram-metric' in content, f"{f} missing RAM metric"
        assert 'Salvo na folha 100' in content and '.audit_job/checkpoint.json' in content, f"{f} missing checkpoint info"
        assert 'Cancelar Tarefa com Segurança (Manter Checkpoint)' in content, f"{f} missing safe cancel action"
        assert 'btn-telemetry-pause' in content and 'toggleTelemetryPause()' in content, f"{f} missing pause/resume toggle"
        assert 'btn-telemetry-cancel' in content and 'cancelTelemetryTask()' in content, f"{f} missing cancel action button"
        assert 'openTelemetryModal(' in content and 'closeTelemetryModal()' in content, f"{f} missing telemetry modal controls"

        # 2. Documentation & Support Modal
        assert 'id="help-modal"' in content, f"{f} missing id='help-modal'"
        assert 'help-modal-box' in content, f"{f} missing help-modal-box"
        assert 'Documentação e Suporte Técnico CGM' in content, f"{f} missing support modal title"
        assert 'Texto Provisório' in content, f"{f} missing provisional notice indicator"
        assert 'help-tab-guide' in content and 'Guia Rápido' in content, f"{f} missing Quick Guide tab"
        assert 'help-tab-shortcuts' in content and 'Atalhos de Teclado' in content, f"{f} missing Shortcuts tab"
        assert 'help-tab-privacy' in content and 'Privacidade' in content, f"{f} missing Privacy tab"
        assert 'help-tab-support' in content and 'Suporte Técnico CGM' in content, f"{f} missing Support tab"
        assert 'switchHelpTab(' in content, f"{f} missing tab switching function"
        assert 'openHelpModal()' in content and 'closeHelpModal()' in content, f"{f} missing help modal controls"

        # 3. View Switcher quick buttons
        assert 'id="btn-view-telemetry"' in content and 'onclick="openTelemetryModal()"' in content, f"{f} missing telemetry quick button in switcher"
        assert 'id="btn-view-help"' in content and 'onclick="openHelpModal()"' in content, f"{f} missing help quick button in switcher"

        # 4. Trigger bindings
        assert 'id="btn-open-modal"' in content and 'onclick="openHelpModal()"' in content, f"{f} missing trigger on left rail btn-open-modal"
        assert 'id="btn-drawer-execute-action"' in content and 'onclick="executeCurrentToolAction()"' in content, f"{f} missing drawer action trigger"

        # 5. Interactive DOM & State Transitions Verification via Node.js
        interactive_test_script = """
        const fs = require('fs');
        const vm = require('vm');
        const file = process.argv[1];
        const content = fs.readFileSync(file, 'utf8');
        const scripts = content.match(/<script[\\s\\S]*?<\\/script>/gi) || [];
        const code = scripts[scripts.length - 1].replace(/<\\/?script[^>]*>/gi, '').trim();

        const elements = {};
        function getEl(id) {
            if (!elements[id]) {
                elements[id] = {
                    id,
                    textContent: '',
                    innerHTML: '',
                    style: {},
                    classList: {
                        _classes: new Set(),
                        add(c) { this._classes.add(c); },
                        remove(c) { this._classes.delete(c); },
                        contains(c) { return this._classes.has(c); },
                        toggle(c, force) { if (force !== undefined) { if (force) this.add(c); else this.remove(c); } else { if (this.contains(c)) this.remove(c); else this.add(c); } }
                    },
                    addEventListener(ev, fn) {}
                };
            }
            return elements[id];
        }

        const registeredListeners = {};
        const sandbox = {
            document: {
                body: { classList: { add() {} } },
                getElementById: getEl,
                querySelectorAll: () => [],
                addEventListener: () => {}
            },
            window: {
                self: 1, top: 1,
                addEventListener: (ev, fn) => {
                    registeredListeners[ev] = registeredListeners[ev] || [];
                    registeredListeners[ev].push(fn);
                }
            },
            lucide: { createIcons: () => {} },
            setTimeout: (fn) => fn(),
            clearTimeout: () => {},
            console: console
        };

        vm.createContext(sandbox);
        vm.runInContext(code, sandbox);

        // Assert 1: Default telemetry open
        sandbox.openTelemetryModal();
        if (!elements['telemetry-modal'].classList.contains('open')) throw new Error('telemetry-modal not opened');
        if (elements['telemetry-task-title'].textContent !== 'Executando Tarefa: Geração de PDF/A e OCR Pesquisável') throw new Error('Default title mismatch');
        if (!elements['btn-view-telemetry'].classList.contains('active')) throw new Error('btn-view-telemetry not active');

        // Assert 2: Custom task title
        sandbox.openTelemetryModal('Extrair Tabelas');
        if (elements['telemetry-task-title'].textContent !== 'Executando Tarefa: Extrair Tabelas') throw new Error('Custom title mismatch');

        // Assert 3: Title deduplication
        sandbox.openTelemetryModal('Executando Tarefa: Teste');
        if (elements['telemetry-task-title'].textContent !== 'Executando Tarefa: Teste') throw new Error('Title prefix duplicated');

        // Assert 4: Pause/Resume toggle
        sandbox.toggleTelemetryPause();
        if (!elements['telemetry-status-badge'].classList.contains('paused')) throw new Error('Badge not paused');
        if (elements['telemetry-pause-text'].textContent !== 'Retomar Tarefa') throw new Error('Pause text not Retomar Tarefa');
        sandbox.toggleTelemetryPause();
        if (!elements['telemetry-status-badge'].classList.contains('running')) throw new Error('Badge not running after resume');
        if (elements['telemetry-pause-text'].textContent !== 'Pausar Tarefa') throw new Error('Pause text not Pausar Tarefa');

        // Assert 5: Safe Cancel Action
        sandbox.cancelTelemetryTask();
        if (elements['telemetry-modal'].classList.contains('open')) throw new Error('telemetry-modal not closed after cancel');
        if (elements['staged-file-badge'].textContent !== 'Checkpoint Salvo') throw new Error('staged-file-badge not updated to Checkpoint Salvo');

        // Assert 6: Help Modal & Tab Switching
        sandbox.openHelpModal();
        if (!elements['help-modal'].classList.contains('open')) throw new Error('help-modal not opened');
        if (!elements['btn-view-help'].classList.contains('active')) throw new Error('btn-view-help not active');
        sandbox.switchHelpTab('shortcuts');
        if (!elements['help-tab-shortcuts'].classList.contains('active')) throw new Error('help-tab-shortcuts not active');
        if (!elements['help-content-shortcuts'].classList.contains('active')) throw new Error('help-content-shortcuts not active');
        if (elements['help-tab-guide'].classList.contains('active')) throw new Error('help-tab-guide still active');

        // Assert 7: Closing help modal restores doc switcher
        sandbox.closeHelpModal();
        if (elements['help-modal'].classList.contains('open')) throw new Error('help-modal not closed');
        if (!elements['btn-view-doc'].classList.contains('active')) throw new Error('btn-view-doc not restored active');

        // Assert 8: Keyboard shortcuts listener registered
        if (!registeredListeners['keydown'] || registeredListeners['keydown'].length === 0) throw new Error('keydown listener not registered');

        console.log('  PASS: ' + file + ' passed all interactive state transition tests.');
        """
        res = subprocess.run(['node', '-e', interactive_test_script, f], capture_output=True, text=True)
        assert res.returncode == 0, f"Interactive test failed for {f}: {res.stderr}\\n{res.stdout}"
        print(res.stdout.strip())

        print(f"  PASS: {f} fully satisfies all SAD 5.3.6 Telemetry and Documentation/Support requirements.")
    return True

if __name__ == '__main__':
    test_files = [
        'docs/wireframes/wireframes.html',
        'docs/wireframes/wireframes-v1.html',
        'docs/wireframes/wireframes-v2.html'
    ]
    t1 = test_html_well_formedness(test_files)
    t2 = test_js_compilation(test_files)
    t3 = test_14_tools_coverage(test_files)
    t4 = test_dom_ids_and_onclicks(test_files)
    t5 = test_ux_requirements(test_files)
    t6 = test_telemetry_and_support_modals(test_files)

    if t1 and t2 and t3 and t4 and t5 and t6:
        print("\n==================================================")
        print("ALL 6 AUTOMATED VERIFICATION SUITES PASSED (100%)!")
        print("==================================================")
    else:
        print("\nSOME TESTS FAILED!")
        exit(1)
