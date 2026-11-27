# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Testes de conformidade de licença GNU AGPL v3+ (FSF/SPDX) em todo o repositório."""

import ast
import tomllib
from pathlib import Path

from PySide6.QtWidgets import QTextBrowser

from src.ui.components.help_modal import HelpModal

ROOT = Path(__file__).resolve().parent.parent

NON_PY_CODE_FILES = [
    ROOT / "packaging" / "auditpdf.spec",
    ROOT / "packaging" / "auditpdf.iss",
    ROOT / "packaging" / "build_release.ps1",
    ROOT / "packaging" / "linux" / "build_linux.sh",
    ROOT / "packaging" / "linux" / "instalar-atalho.sh",
    ROOT / "packaging" / "linux" / "baixar-modelos-ia.sh",
    ROOT / "packaging" / "linux" / "Dockerfile.build",
    ROOT / "iniciar_auditpdf.bat",
    ROOT / "resources" / "styles" / "theme.qss",
]


def _collect_repo_python_files() -> list[Path]:
    py_files = [ROOT / "main.py"]
    for folder in ("src", "tests", "packaging", "scripts"):
        base = ROOT / folder
        if base.is_dir():
            py_files.extend(sorted(base.rglob("*.py")))
    return sorted(set(py_files))


def test_license_file_is_intact_agplv3():
    license_path = ROOT / "LICENSE"
    assert license_path.is_file()
    content = license_path.read_text(encoding="utf-8")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in content
    assert "Version 3, 19 November 2007" in content


def test_third_party_notices_is_consistent():
    notices_path = ROOT / "THIRD_PARTY_NOTICES.md"
    assert notices_path.is_file()
    content = notices_path.read_text(encoding="utf-8")
    assert "AGPL-3.0-or-later" in content
    assert "NumPy" in content
    assert "python-docx" not in content
    assert "generate_icons.py" not in content


def test_pyproject_uses_pep639_spdx_license():
    pyproject_path = ROOT / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = data["project"]
    assert project["license"] == "AGPL-3.0-or-later"
    assert set(project["license-files"]) >= {"LICENSE", "THIRD_PARTY_NOTICES.md"}


def test_all_python_files_have_spdx_and_fsf_header_and_valid_syntax():
    py_files = _collect_repo_python_files()
    assert len(py_files) > 0
    for path in py_files:
        text = path.read_text(encoding="utf-8")
        head = "\n".join(text.splitlines()[:20])
        assert "SPDX-License-Identifier: AGPL-3.0-or-later" in head, f"Cabeçalho SPDX ausente em {path}"
        assert "Copyright (C) 2026" in head, f"Copyright ausente em {path}"
        assert "GNU Affero General Public License" in head, f"Aviso AGPL ausente em {path}"
        ast.parse(text, filename=str(path))


def test_all_non_python_scripts_and_styles_have_spdx_and_copyright():
    for path in NON_PY_CODE_FILES:
        assert path.is_file(), f"Arquivo esperado não encontrado: {path}"
        text = path.read_text(encoding="utf-8")
        head = "\n".join(text.splitlines()[:20])
        assert "SPDX-License-Identifier: AGPL-3.0-or-later" in head, f"Cabeçalho SPDX ausente em {path}"
        assert "Copyright (C) 2026" in head, f"Copyright ausente em {path}"
        assert "GNU Affero General Public License" in head, f"Aviso AGPL ausente em {path}"


def test_help_modal_displays_appropriate_legal_notices(qapp):
    dlg = HelpModal()
    try:
        tab_titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
        assert any("Licença" in title or "Avisos" in title for title in tab_titles)

        browsers = dlg.findChildren(QTextBrowser)
        all_html = "\n".join(b.toHtml() for b in browsers)
        assert "Copyright (C) 2026" in all_html
        assert "GNU Affero General Public License" in all_html
        assert "AGPL-3.0-or-later" in all_html
        assert "SEM NENHUMA GARANTIA" in all_html
        assert "LICENSE" in all_html
    finally:
        dlg.close()
